"""
PRE-APERTURA -- el informe de las 08:00 de cada dia habil (9-dic-2026).

QUIEN LO ESCRIBE: NO este servidor. Lo redacta una tarea programada de
Claude (cuenta de Cristian en claude.ai) que corre lunes a viernes antes de
las 08:00 de Chile: lee noticias (Reuters, AP, Saxo, U.S. Bank, CNBC...),
foros (Reddit WallStreetBets / r/stocks, agregadores de sentimiento) y
prensa chilena (DF, La Tercera Pulso, Emol), y manda el informe aca con un
POST. Este modulo solo:

  1. valida y guarda el informe (memoria + archivo `pre-apertura.json` en el
     MISMO repo privado de la sincronizacion, porque el disco de Render es
     efimero y el servicio se duerme),
  2. lo manda por correo con Resend (el mismo EMAIL_TO de las alertas),
  3. se lo entrega a la app (pestana "Hoy") con GET /pre-apertura,
  4. le da a la tarea la lista de posiciones de Mi Cartera
     (GET /pre-apertura/mis-tickets) para la seccion "Mis tickets".
     Si el servidor se reinicio y la app todavia no reenvia los objetivos,
     entrega la ULTIMA lista conocida (10-dic-2026, a pedido de Cristian),
     marcada "fuente": "respaldo" con su fecha -- ver _recordar_posiciones().

REGLA DEL PROYECTO: nada inventado. El servidor no agrega ni un dato de
mercado; publica lo que llego, con las fuentes que trajo. Si un dia no llega
informe, la app dice "todavia no llega el de hoy" -- nunca muestra el de ayer
como si fuera de hoy.

TOKEN: el POST y la lista de tickers piden PRE_APERTURA_TOKEN (variable de
entorno en Render). Es un token aparte de CHECK_SECRET a proposito: va
escrito en la tarea programada, y si algun dia se filtra solo permite
publicar un informe y leer la lista de posiciones, no disparar /run-check ni
ver el diagnostico. Si no esta definido, se acepta CHECK_SECRET.

GET /pre-apertura es PUBLICO (la PWA no tiene token: cualquiera puede leer su
HTML). Lo que expone es el texto del informe, que incluye los tickers de la
seccion 5 -- sin cantidades, montos, costos ni stops.
"""
import base64
import html
import json
import os
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from flask import Blueprint, jsonify, request

import notify

TZ_CHILE = ZoneInfo("America/Santiago")
ARCHIVO_GITHUB = "pre-apertura.json"
HISTORIAL_MAX = 15            # dias guardados (unas tres semanas habiles)
MAX_SECCIONES = 8
MAX_PUNTOS = 12
MAX_TEXTO = 900               # caracteres por punto
MAX_TICKERS = 40
MAX_FUENTES = 30

TITULOS_SECCIONES = [
    "Qué está pasando hoy",
    "Noticias que moverán el mercado",
    "Qué dicen los foros de inversionistas",
    "Mi proyección para hoy",
    "Mis tickets",
    "Conclusión y estrategia",
]

bp = Blueprint("pre_apertura", __name__)

_estado = {"datos": {"ultimo": None, "historial": []}, "cargado": False,
           "sha": None, "ultimo_error": None, "ultimo_guardado": None}
_lock = threading.Lock()
_leer_objetivos = lambda: {}   # lo reemplaza registrar()


# --------------------------------------------------------------------------
# Persistencia en GitHub (mismo repo privado que estado.json)
# --------------------------------------------------------------------------
def _gh():
    owner = os.environ.get("SYNC_GITHUB_OWNER", "")
    repo = os.environ.get("SYNC_GITHUB_REPO", "")
    token = os.environ.get("SYNC_GITHUB_TOKEN", "")
    if not (owner and repo and token):
        return None
    return (f"https://api.github.com/repos/{owner}/{repo}/contents/{ARCHIVO_GITHUB}",
            {"Accept": "application/vnd.github.v3+json", "User-Agent": "ipsa-pre-apertura",
             "Authorization": f"token {token}"})


def _cargar_de_github():
    gh = _gh()
    if not gh:
        _estado["ultimo_error"] = "sin credenciales de GitHub (SYNC_GITHUB_*): el informe vive solo en memoria"
        _estado["cargado"] = True
        return
    url, headers = gh
    try:
        r = requests.get(url, headers=headers, timeout=20)
        if r.status_code == 200:
            j = r.json()
            datos = json.loads(base64.b64decode(j["content"]).decode("utf-8"))
            with _lock:
                # Si mientras bajaba llego un informe nuevo por POST, gana el nuevo.
                if not _estado["datos"]["ultimo"]:
                    _estado["datos"] = datos
                _estado["sha"] = j.get("sha")
        elif r.status_code != 404:
            _estado["ultimo_error"] = f"GitHub {r.status_code} al leer"
    except Exception as e:
        _estado["ultimo_error"] = f"no se pudo leer de GitHub: {e}"
    _estado["cargado"] = True


_carga_lock = threading.Lock()


def _asegurar_carga():
    """
    Carga el historial desde GitHub si todavia no se hizo EN ESTE PROCESO.
    No basta con lanzarla al importar: si gunicorn importa la app y despues
    crea el worker (preload), el hilo lanzado al importar no existe en el
    worker y la carga nunca termina (visto el 9-dic-2026: "cargado": false
    para siempre). Se llama desde cada endpoint; la primera vez baja el
    archivo (maximo ~20 s) y las demas no hacen nada.
    """
    if _estado["cargado"]:
        return
    with _carga_lock:
        if not _estado["cargado"]:
            _cargar_de_github()


def _guardar_en_github():
    gh = _gh()
    if not gh:
        return False
    url, headers = gh
    with _lock:
        contenido = json.dumps(_estado["datos"], ensure_ascii=False).encode("utf-8")
    for _ in range(2):  # un reintento si el sha quedo viejo (409/422)
        sha = _estado.get("sha")
        if sha is None:
            r = requests.get(url, headers=headers, timeout=20)
            if r.status_code == 200:
                sha = r.json().get("sha")
        payload = {"message": f"Pre-apertura {datetime.now(TZ_CHILE):%Y-%m-%d %H:%M}",
                   "content": base64.b64encode(contenido).decode("ascii")}
        if sha:
            payload["sha"] = sha
        r = requests.put(url, headers=headers, json=payload, timeout=30)
        if r.status_code in (200, 201):
            _estado["sha"] = r.json().get("content", {}).get("sha")
            _estado["ultimo_guardado"] = datetime.now(timezone.utc).isoformat()
            return True
        _estado["sha"] = None
        _estado["ultimo_error"] = f"GitHub {r.status_code} al guardar: {r.text[:200]}"
    return False


# --------------------------------------------------------------------------
# Validacion: solo texto plano, tamanos acotados
# --------------------------------------------------------------------------
def _txt(v, maximo=MAX_TEXTO):
    if v is None:
        return ""
    return " ".join(str(v).split())[:maximo]


def _limpiar_informe(body):
    if not isinstance(body, dict):
        raise ValueError("el cuerpo debe ser un objeto JSON")
    fecha = _txt(body.get("fecha"), 10)
    try:
        datetime.strptime(fecha, "%Y-%m-%d")
    except ValueError:
        raise ValueError("falta 'fecha' (AAAA-MM-DD)")

    secciones = []
    for s in (body.get("secciones") or [])[:MAX_SECCIONES]:
        if not isinstance(s, dict):
            continue
        puntos = [_txt(p) for p in (s.get("puntos") or [])[:MAX_PUNTOS] if _txt(p)]
        titulo = _txt(s.get("titulo"), 80)
        if titulo and puntos:
            secciones.append({"titulo": titulo, "puntos": puntos})
    if len(secciones) < 3:
        raise ValueError("el informe trae menos de 3 secciones con contenido")

    tickers = []
    for t in (body.get("mis_tickers") or [])[:MAX_TICKERS]:
        if isinstance(t, dict) and _txt(t.get("ticker"), 20):
            sesgo = _txt(t.get("sesgo"), 10).lower()
            tickers.append({"ticker": _txt(t.get("ticker"), 20).upper(),
                            "sesgo": sesgo if sesgo in ("alza", "baja", "neutral", "mixto") else "neutral",
                            "nota": _txt(t.get("nota"), 500)})

    fuentes = []
    for f in (body.get("fuentes") or [])[:MAX_FUENTES]:
        if isinstance(f, dict):
            url = _txt(f.get("url"), 400)
            if url.startswith(("https://", "http://")):
                fuentes.append({"titulo": _txt(f.get("titulo"), 160) or url, "url": url})

    sesgo = _txt(body.get("sesgo"), 10).lower()
    mercado = body.get("mercado") if isinstance(body.get("mercado"), dict) else {}
    return {
        "fecha": fecha,
        "titular": _txt(body.get("titular"), 240),
        "sesgo": sesgo if sesgo in ("alcista", "neutral", "bajista", "mixto") else "neutral",
        "revisado": _txt(body.get("revisado"), 160),
        "mercado": {k: _txt(v, 60) for k, v in list(mercado.items())[:12]},
        "secciones": secciones,
        "mis_tickers": tickers,
        "fuentes": fuentes,
        "aviso": _txt(body.get("aviso"), 400) or
                 "Resumen informativo generado con IA a partir de fuentes públicas. No es una recomendación de inversión.",
        "recibido": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------------------------------
# Correo
# --------------------------------------------------------------------------
_COLOR_SESGO = {"alcista": "#1a7f37", "bajista": "#c62828", "mixto": "#b26a00", "neutral": "#555"}
_FLECHA = {"alza": "▲", "baja": "▼", "mixto": "◆", "neutral": "●"}


def _html_correo(inf):
    e = html.escape
    partes = [
        '<div style="font-family:Arial,Helvetica,sans-serif;max-width:680px;color:#222;line-height:1.45">',
        f'<h2 style="margin:0 0 4px">Pre-apertura Wall Street · {e(_fecha_larga(inf["fecha"]))}</h2>',
        f'<div style="color:#666;font-size:13px">{e(inf["revisado"])}</div>',
    ]
    if inf["titular"]:
        partes.append(f'<p style="font-size:16px;margin:12px 0"><b style="color:{_COLOR_SESGO[inf["sesgo"]]}">'
                      f'Sesgo {e(inf["sesgo"])}</b> — {e(inf["titular"])}</p>')
    if inf["mercado"]:
        celdas = "".join(f'<td style="padding:4px 10px;border:1px solid #ddd"><b>{e(k)}</b><br>{e(v)}</td>'
                         for k, v in inf["mercado"].items())
        partes.append(f'<table style="border-collapse:collapse;font-size:13px;margin:8px 0"><tr>{celdas}</tr></table>')
    for i, s in enumerate(inf["secciones"], 1):
        partes.append(f'<h3 style="margin:16px 0 6px;font-size:15px">{i}. {e(s["titulo"])}</h3><ul style="margin:0;padding-left:20px">')
        partes += [f"<li>{e(p)}</li>" for p in s["puntos"]]
        partes.append("</ul>")
        if s["titulo"].lower().startswith("mis tick") and inf["mis_tickers"]:
            partes.append('<table style="border-collapse:collapse;font-size:13px;margin-top:6px">')
            for t in inf["mis_tickers"]:
                partes.append(f'<tr><td style="padding:3px 8px;border-bottom:1px solid #eee;white-space:nowrap">'
                              f'{_FLECHA[t["sesgo"]]} <b>{e(t["ticker"])}</b></td>'
                              f'<td style="padding:3px 8px;border-bottom:1px solid #eee">{e(t["nota"])}</td></tr>')
            partes.append("</table>")
    if inf["fuentes"]:
        partes.append('<h4 style="margin:16px 0 4px;font-size:13px">Fuentes</h4><ol style="font-size:12px;padding-left:20px">')
        partes += [f'<li><a href="{e(f["url"])}">{e(f["titulo"])}</a></li>' for f in inf["fuentes"]]
        partes.append("</ol>")
    partes.append(f'<p style="font-size:12px;color:#777">{e(inf["aviso"])}<br>'
                  f'<a href="{e(notify.FRONTEND_URL)}#hoy">Abrir en IPSA Monitor</a></p></div>')
    return "".join(partes)


def _texto_correo(inf):
    l = [f"PRE-APERTURA WALL STREET · {_fecha_larga(inf['fecha'])}", inf["revisado"], ""]
    if inf["titular"]:
        l += [f"Sesgo {inf['sesgo']}: {inf['titular']}", ""]
    for i, s in enumerate(inf["secciones"], 1):
        l.append(f"{i}. {s['titulo'].upper()}")
        l += [f"  - {p}" for p in s["puntos"]]
        if s["titulo"].lower().startswith("mis tick"):
            l += [f"  {t['ticker']} ({t['sesgo']}): {t['nota']}" for t in inf["mis_tickers"]]
        l.append("")
    if inf["fuentes"]:
        l.append("Fuentes:")
        l += [f"  {f['titulo']} — {f['url']}" for f in inf["fuentes"]]
    l += ["", inf["aviso"]]
    return "\n".join(l)


def _enviar_correo(inf):
    if not (notify.RESEND_API_KEY and notify.EMAIL_TO):
        return "no_configurado"
    try:
        r = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {notify.RESEND_API_KEY}", "Content-Type": "application/json"},
            json={"from": notify.RESEND_FROM, "to": [notify.EMAIL_TO],
                  "subject": f"Pre-apertura · {_fecha_larga(inf['fecha'])} · sesgo {inf['sesgo']}",
                  "html": _html_correo(inf), "text": _texto_correo(inf)},
            timeout=15)
        return "enviado" if r.status_code < 400 else f"rechazado {r.status_code}"
    except Exception as ex:
        return f"error: {ex}"


_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


def _fecha_larga(fecha):
    d = datetime.strptime(fecha, "%Y-%m-%d")
    return f"{_DIAS[d.weekday()]} {d.day} de {_MESES[d.month - 1]} de {d.year}"


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------
def _autorizado():
    esperado = os.environ.get("PRE_APERTURA_TOKEN") or os.environ.get("CHECK_SECRET")
    return bool(esperado) and request.args.get("token") == esperado


@bp.route("/pre-apertura", methods=["POST"])
def recibir():
    if not _autorizado():
        return jsonify({"error": "no autorizado"}), 401
    try:
        inf = _limpiar_informe(request.get_json(silent=True))
    except ValueError as ex:
        return jsonify({"ok": False, "error": str(ex)}), 400

    _asegurar_carga()
    with _lock:
        previo = next((h for h in _estado["datos"].get("historial", []) if h.get("fecha") == inf["fecha"]), None)
    # El correo sale una sola vez por fecha, aunque la tarea reintente el POST
    # o el servidor se haya reiniciado entremedio (la marca viaja a GitHub).
    if request.args.get("correo", "1") == "0":
        inf["correo"] = (previo or {}).get("correo", "omitido")
    elif previo and previo.get("correo") == "enviado":
        inf["correo"] = "enviado"
    else:
        inf["correo"] = _enviar_correo(inf)
    correo = inf["correo"]

    with _lock:
        hist = [h for h in _estado["datos"].get("historial", []) if h.get("fecha") != inf["fecha"]]
        hist.insert(0, inf)
        hist.sort(key=lambda h: h["fecha"], reverse=True)
        # Se conservan las demas llaves (ultimas_posiciones): reemplazar el
        # dict entero las borraria del archivo en GitHub.
        _estado["datos"]["ultimo"] = hist[0]
        _estado["datos"]["historial"] = hist[:HISTORIAL_MAX]

    guardado = _guardar_en_github()
    return jsonify({"ok": True, "fecha": inf["fecha"], "correo": correo,
                    "persistido_github": guardado, "error_github": None if guardado else _estado["ultimo_error"]})


@bp.route("/pre-apertura", methods=["GET"])
def entregar():
    """Publico: la pestana "Hoy" de la app lo pide al abrirse."""
    _asegurar_carga()
    hoy = datetime.now(TZ_CHILE).strftime("%Y-%m-%d")
    with _lock:
        hist = list(_estado["datos"].get("historial", []))
    fecha = request.args.get("fecha")
    elegido = next((h for h in hist if h["fecha"] == fecha), None) if fecha else (hist[0] if hist else None)
    return jsonify({
        "hoy": hoy,
        "es_de_hoy": bool(elegido and elegido["fecha"] == hoy),
        "informe": elegido,
        "fechas": [h["fecha"] for h in hist],
        "cargado": _estado["cargado"],
    })


def _posiciones_en_vivo():
    salida = []
    for ticker, o in sorted((_leer_objetivos() or {}).items()):
        if isinstance(o, dict) and o.get("pos"):
            salida.append({"ticker": ticker, "mercado": o.get("mercado"),
                           "compra": o["pos"].get("compra"), "desde": o["pos"].get("desde"),
                           "stop": o.get("baja"), "objetivo": o.get("sube")})
    return salida


def _recordar_posiciones(salida=None):
    """
    Guarda la ultima lista NO vacia de posiciones en pre-apertura.json
    (10-dic-2026). El disco de Render es efimero y el servicio se duerme cada
    noche: a las 07:35, cuando corre la tarea, alertas_precio.json casi
    siempre esta vacio porque la app aun no se abre. Con esto la tarea usa la
    ultima foto conocida en vez de quedarse sin "Mis tickets".

    Se llama cada vez que la app manda sus objetivos (POST /alertas-precio,
    enganchado con after_request en registrar()) y cuando la tarea pide la
    lista y la hay en vivo. Solo escribe en GitHub si la lista CAMBIO: la app
    reenvia objetivos a menudo y no tiene sentido un commit por cada uno.
    El archivo vive en el repo PRIVADO de la sincronizacion; GET /pre-apertura
    (publico) no expone esta llave.
    """
    try:
        salida = _posiciones_en_vivo() if salida is None else salida
        if not salida:
            return False
        _asegurar_carga()
        with _lock:
            previo = (_estado["datos"].get("ultimas_posiciones") or {}).get("posiciones")
            if previo == salida:
                return False
            _estado["datos"]["ultimas_posiciones"] = {
                "al": datetime.now(TZ_CHILE).isoformat(timespec="minutes"),
                "posiciones": salida}
        return _guardar_en_github()
    except Exception as e:
        _estado["ultimo_error"] = f"no se pudo recordar las posiciones: {e}"
        return False


@bp.route("/pre-apertura/mis-tickets", methods=["GET"])
def mis_tickets():
    """Posiciones abiertas de Mi Cartera; si no hay en vivo, la ultima foto guardada."""
    if not _autorizado():
        return jsonify({"error": "no autorizado"}), 401
    salida = _posiciones_en_vivo()
    if salida:
        _recordar_posiciones(salida)
        return jsonify({"posiciones": salida, "n": len(salida), "fuente": "en_vivo"})
    _asegurar_carga()
    with _lock:
        guardadas = dict(_estado["datos"].get("ultimas_posiciones") or {})
    pos = guardadas.get("posiciones") or []
    if pos:
        return jsonify({"posiciones": pos, "n": len(pos), "fuente": "respaldo", "al": guardadas.get("al"),
                        "nota": "El servidor se reinicio y la app aun no reenvia los objetivos: "
                                "esta es la ultima lista conocida, con la fecha de 'al'."})
    return jsonify({"posiciones": [], "n": 0, "fuente": "ninguna",
                    "nota": "Vacio = el servidor se reinicio, la app aun no reenvia los objetivos "
                            "y no hay ninguna lista guardada todavia (se repone al abrirla)."})


@bp.route("/pre-apertura/estado", methods=["GET"])
def estado():
    _asegurar_carga()
    hist = _estado["datos"].get("historial", [])
    up = _estado["datos"].get("ultimas_posiciones") or {}
    return jsonify({"cargado": _estado["cargado"], "ultima_fecha": hist[0]["fecha"] if hist else None,
                    "posiciones_guardadas": len(up.get("posiciones") or []), "posiciones_al": up.get("al"),
                    "dias_guardados": len(hist), "ultimo_guardado_github": _estado["ultimo_guardado"],
                    "ultimo_error": _estado["ultimo_error"],
                    "token_propio": bool(os.environ.get("PRE_APERTURA_TOKEN"))})


def registrar(app, leer_objetivos, en_segundo_plano=None):
    # en_segundo_plano se acepta por compatibilidad con server.py pero ya no
    # se usa: la carga es perezosa (ver _asegurar_carga).
    global _leer_objetivos
    _leer_objetivos = leer_objetivos
    app.register_blueprint(bp)

    @app.after_request
    def _tras_objetivos(resp):
        # Cada vez que la app manda sus objetivos con exito, se recuerda la
        # lista de posiciones -- en un hilo, para no demorar la respuesta con
        # el PUT a GitHub. No toca server.py.
        if request.method == "POST" and request.path == "/alertas-precio" and resp.status_code == 200:
            threading.Thread(target=_recordar_posiciones, daemon=True).start()
        return resp
