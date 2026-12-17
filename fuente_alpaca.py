# -*- coding: utf-8 -*-
"""
Precio, medias y volumen de Explorar desde Alpaca (17-dic-2026).

POR QUE EXISTE
==============
Cuando el screener de TradingView no responde (403 desde Render el
17-dic-2026), el precio, las medias de 50/200 dias, el volumen medio y el
maximo de 52 semanas se calculaban desde un historial de Yahoo POR ACCION,
con un tope de 6 minutos: no alcanzaba ni para el nucleo (S&P 500 +
Nasdaq-100 + la grilla). Alpaca tiene una API oficial y gratis (plan Basic:
200 llamadas por minuto, historia desde 2016, datos de todo el mercado con 15
minutos de retraso) que entrega las barras diarias de MUCHAS acciones en una
sola peticion. El universo entero sale en ~1-2 minutos.

Los numeros se calculan aca igual que en explorar._metricas_de_serie (que es
lo que hacia el camino de Yahoo), asi que el embudo no cambia de criterio:
  precio  = ultimo cierre (con la bolsa abierta, el de hace 15 minutos)
  sma50 / sma200 = promedio simple de los ultimos 50 / 200 cierres
  volM    = volumen promedio de las ultimas 90 sesiones, en millones
  max52   = el cierre mas alto de las ultimas 252 sesiones

CLAVES
======
Variables de entorno en Render: ALPACA_API_KEY_ID y ALPACA_API_SECRET_KEY
(cuenta gratis, basta la de simulacion "paper"). Sin ellas no se le pide nada
a Alpaca y Explorar sigue como antes (Yahoo).

MEMORIA (Render gratis: 512 MB)
===============================
Se pide de a 200 simbolos. Las barras de cada tanda se reducen a dos arreglos
compactos (cierres y volumenes) y se descartan apenas se calculan los cinco
numeros: nunca hay mas de una tanda en memoria.
"""
from array import array
from datetime import datetime, timedelta, timezone
import os
import time

import requests

KEY = (os.environ.get("ALPACA_API_KEY_ID") or "").strip()
SECRET = (os.environ.get("ALPACA_API_SECRET_KEY") or "").strip()
_URL = "https://data.alpaca.markets/v2/stocks/bars"
_TIMEOUT = 30
_POR_TANDA = 200          # simbolos por peticion (la URL no puede crecer sin limite)
_LIMITE = 10000           # barras por pagina (el maximo; es el total, no por simbolo)
_PAUSA = 0.35             # ~170 peticiones por minuto, bajo las 200 del plan gratis
_DIAS_CALENDARIO = 400    # ~275 sesiones: alcanza para la SMA 200 y el maximo de 52 semanas


class SinAlpaca(Exception):
    """Alpaca no se puede usar (sin claves, claves malas, bloqueo)."""


def configurado():
    return bool(KEY and SECRET)


def a_alpaca(t):
    """BRK-B (como vive en la app) -> BRK.B (como lo escribe Alpaca)."""
    return t.strip().upper().replace("-", ".")


def a_app(s):
    return s.strip().upper().replace(".", "-")


def _pedir(params, sesion):
    """Una pagina. Reintenta los 429 (con espera) y los errores de red; un
    401/403 corta todo: son las claves."""
    for intento in range(4):
        try:
            r = sesion.get(_URL, params=params, timeout=_TIMEOUT,
                           headers={"APCA-API-KEY-ID": KEY, "APCA-API-SECRET-KEY": SECRET})
        except requests.RequestException as e:
            if intento == 3:
                raise
            time.sleep(2 * (intento + 1))
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code in (401, 403):
            raise SinAlpaca(f"Alpaca respondió {r.status_code}: revisa ALPACA_API_KEY_ID / "
                            f"ALPACA_API_SECRET_KEY en Render ({(r.text or '')[:80]})")
        if r.status_code == 429:
            time.sleep(min(30, int(r.headers.get("Retry-After") or 0) or 5 * (intento + 1)))
            continue
        raise RuntimeError(f"HTTP {r.status_code}: {(r.text or '')[:120]}")
    raise RuntimeError("HTTP 429 cuatro veces seguidas")


def _cinco_numeros(cierres, vols):
    """Lo mismo que explorar._metricas_de_serie, sobre arreglos. None si no
    hay al menos 60 cierres."""
    n = len(cierres)
    if n < 60:
        return None
    sma = lambda k: (sum(cierres[-k:]) / k) if n >= k else None
    v = [x for x in vols[-90:] if x]
    return {
        "precio": cierres[-1],
        "sma50": sma(50),
        "sma200": sma(200),
        "volM": round((sum(v) / len(v)) / 1e6, 2) if v else None,
        "max52": max(cierres[-252:]),
        "fuente": "alpaca",
    }


def metricas(tickers, tope_seg=240, avance=None, sesion=None):
    """
    ({ticker_app: {precio, sma50, sma200, volM, max52, fuente}}, diagnostico).

    `tickers` en el orden en que conviene pedirlos (explorar manda el nucleo
    primero): si se acaba `tope_seg`, lo que queda sin pedir es lo del final,
    y explorar lo intenta por el camino de siempre. Lanza SinAlpaca si no hay
    claves o si Alpaca las rechaza.
    """
    if not configurado():
        raise SinAlpaca("faltan ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY en Render")
    t0 = time.time()
    sesion = sesion or requests.Session()
    desde = (datetime.now(timezone.utc) - timedelta(days=_DIAS_CALENDARIO)).strftime("%Y-%m-%d")
    unicos = list(dict.fromkeys(a_alpaca(t) for t in tickers if t and t.strip()))
    tandas = [unicos[i:i + _POR_TANDA] for i in range(0, len(unicos), _POR_TANDA)]
    out = {}
    d = {"ok": True, "motivo": "ok", "pedidos": len(unicos), "conDatos": 0, "peticiones": 0,
         "tandas": len(tandas), "tandasHechas": 0, "errores": 0, "sinPedir": 0, "cortesTiempo": False}
    seguidos = 0
    for i, tanda in enumerate(tandas):
        if time.time() - t0 > tope_seg:
            d["sinPedir"] = sum(len(x) for x in tandas[i:])
            d["cortesTiempo"] = True
            break
        series = {}           # simbolo -> (array cierres, array volumenes)
        token, ok_tanda = None, True
        while True:
            params = {"symbols": ",".join(tanda), "timeframe": "1Day", "start": desde,
                      "limit": _LIMITE, "adjustment": "split", "feed": "sip"}
            if token:
                params["page_token"] = token
            try:
                cuerpo = _pedir(params, sesion)
            except SinAlpaca:
                raise
            except Exception as e:
                d["errores"] += 1
                d["ultimoError"] = f"{type(e).__name__}: {str(e)[:120]}"
                ok_tanda = False
                break
            finally:
                d["peticiones"] += 1
                time.sleep(_PAUSA)
            for sim, barras in ((cuerpo or {}).get("bars") or {}).items():
                c, v = series.setdefault(sim, (array("d"), array("d")))
                for b in barras or []:
                    if isinstance(b.get("c"), (int, float)):
                        c.append(float(b["c"]))
                        v.append(float(b.get("v") or 0))
            token = (cuerpo or {}).get("next_page_token")
            cuerpo = None
            if not token:
                break
        for sim, (c, v) in series.items():
            m = _cinco_numeros(c, v)
            if m:
                out[a_app(sim)] = m
        series = None
        if ok_tanda:
            seguidos = 0
            d["tandasHechas"] += 1
        else:
            seguidos += 1
            if seguidos >= 3:
                d.update(ok=False, motivo=f"Alpaca no responde ({d.get('ultimoError')})",
                         sinPedir=sum(len(x) for x in tandas[i + 1:]))
                break
        if avance:
            try:
                avance(i + 1, len(tandas))
            except Exception:
                pass
    d["conDatos"] = len(out)
    d["segundos"] = round(time.time() - t0, 1)
    if d["ok"] and d["cortesTiempo"]:
        d["motivo"] = f"tope de {tope_seg} s: {d['sinPedir']} quedaron para Yahoo"
    print(f"[alpaca] {d['conDatos']} de {d['pedidos']} con precio y medias en "
          f"{d['peticiones']} peticiones, {d['segundos']} s · {d['motivo']}")
    return out, d
