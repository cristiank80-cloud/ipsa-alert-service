# -*- coding: utf-8 -*-
"""
Ficha fundamental de la clase "Acciones USA" (Inversapiens), punto 3.
30-oct-2026.

QUE CALCULA
===========
Las cinco preguntas de la clase, con los cortes que acepto Cristian:

  1. ¿Crece de verdad?  ventas y BPA de cada trimestre contra el mismo del
     año anterior.  Si: los dos >= 25 % y ninguno frena dos trimestres
     seguidos.  A medias: >= 25 % pero frenando, o uno >= 25 % y el otro
     entre 15 y 25 %.  No: lo demas.
  2. ¿Gana plata con lo que vende?  margen bruto y operacional del ultimo
     año fiscal contra 3 años antes.  Si: los dos estables (+-2 puntos) o
     subiendo.  A medias: uno si y el otro no.  No: los dos cayendo.
  3. ¿La utilidad se convierte en caja?  flujo libre (operacional - capex,
     ultimos 12 meses) / utilidad.  Si: >= 80 % con flujo operacional
     positivo.  A medias: 50-80 %.  No: < 50 % o flujo libre negativo.
  4. ¿Aguanta un mal año?  deuda total / flujo libre.  Si: < 3 años o sin
     deuda.  A medias: 3-5.  No: > 5, o deuda con flujo libre negativo.
  5. ¿Usa bien el capital?  ROIC = utilidad operacional despues de impuestos
     / (deuda + patrimonio - caja).  Si: > 15 %.  A medias: 10-15 %.  No: < 10 %.

Mas la FIRMA DE CAJA (signos de los flujos operacional, de inversion y de
financiamiento, ultimos 12 meses) y el PUNTAJE (Si = 1, A medias = 1/2,
No = 0): 4 o mas = calidad, 3 a 3,5 = vigilar, menos de 3 = fuera.

Decisiones de Cristian: la firma mala SOLO MARCA (no saca a nadie); el
puntaje bajo 3 manda la accion a "Fuera por la ficha" en Explorar, que se
sigue viendo (en una primera alerta lo peor es esconder un nombre).

DE DONDE SALEN LOS NUMEROS
==========================
1. La SEC (data.sec.gov), fuente principal. Endpoint "companyconcept": un
   JSON chico por concepto contable, en vez del "companyfacts" completo de
   la empresa (varios MB, y Render gratis tiene 512 MB de memoria). Pide
   identificarse: variable de entorno SEC_USER_AGENT = "Nombre correo".
   Sin ella NO se le pide nada a la SEC (contesta 403 y puede bloquear la
   IP) y todo sale de TradingView.
2. TradingView, respaldo para lo que la SEC no trae (extranjeras que
   reportan con 20-F sin trimestrales, bancos sin margen bruto, etc.). Solo
   tiene los numeros del momento, sin historia: con el respaldo, la
   pregunta 1 no puede ver si frena, y la 2 queda sin dato.
3. Yahoo (assetProfile), solo para la descripcion de la empresa cuando la
   app no la tiene escrita.

NUNCA SE INVENTA UN NUMERO. Una pregunta sin dato queda "sin dato" y no
suma. Una ficha incompleta no saca a nadie de la lista, salvo que ni con
"Si" en todo lo que falta llegaria a 3 (entonces ya esta fuera).

COMO CORRE
==========
Bajar una ficha son ~20-30 peticiones chicas a la SEC (unos 5 s). Eso no
puede pasar dentro de una peticion de la app: el servidor tiene UN worker.
Por eso hay una COLA con un solo hilo: la app pide, recibe lo que ya este
calculado y la lista de pendientes, y vuelve a preguntar. Cache de 7 dias
en memoria y en disco (los estados financieros cambian una vez por
trimestre); un fallo se recuerda 6 horas.

TAMBIEN ES EL RESPALDO DE EXPLORAR (17-dic-2026)
================================================
Cuando el screener de TradingView no responde, Explorar saca de aca la
capitalizacion, el crecimiento TTM y el sector de las acciones que pasaron
la tendencia. Ver basicos_lote(), al final del archivo.
"""
from collections import deque
from datetime import datetime, date, timedelta, timezone
import json
import os
import re
import threading
import time

import requests

SEC_USER_AGENT = (os.environ.get("SEC_USER_AGENT") or "").strip()
FICHAS_FILE = os.environ.get("FICHAS_FILE", "fichas.json")
TTL_OK = 7 * 86400
TTL_FALLO = 6 * 3600
_SEC_PAUSA = 0.2           # 5 peticiones por segundo; la SEC permite 10
_TIMEOUT = 20

SIN_PERFIL = set()        # server.py la llena con las acciones que sigue la app

_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_CONCEPTO_URL = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/{tax}/{tag}.json"
_EDGAR_URL = "https://www.sec.gov/edgar/browse/?CIK={cik}"

# Conceptos y etiquetas candidatas, en orden de prioridad. US GAAP primero,
# IFRS despues (Novo Nordisk, AstraZeneca, TSMC, UBS reportan en IFRS).
CONCEPTOS = {
    "ventas": ["us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", "us-gaap:Revenues",
               "us-gaap:SalesRevenueNet", "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax",
               "us-gaap:RevenuesNetOfInterestExpense", "ifrs-full:Revenue"],
    "bpa": ["us-gaap:EarningsPerShareDiluted", "us-gaap:EarningsPerShareBasicAndDiluted",
            "ifrs-full:DilutedEarningsLossPerShare"],
    "utilidad": ["us-gaap:NetIncomeLoss", "us-gaap:ProfitLoss", "ifrs-full:ProfitLossAttributableToOwnersOfParent",
                 "ifrs-full:ProfitLoss"],
    "bruta": ["us-gaap:GrossProfit", "ifrs-full:GrossProfit"],
    "costo": ["us-gaap:CostOfRevenue", "us-gaap:CostOfGoodsAndServicesSold", "us-gaap:CostOfGoodsSold",
              "ifrs-full:CostOfSales"],
    "operacional": ["us-gaap:OperatingIncomeLoss", "ifrs-full:ProfitLossFromOperatingActivities"],
    "cfo": ["us-gaap:NetCashProvidedByUsedInOperatingActivities",
            "us-gaap:NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
            "ifrs-full:CashFlowsFromUsedInOperatingActivities"],
    "cfi": ["us-gaap:NetCashProvidedByUsedInInvestingActivities",
            "us-gaap:NetCashProvidedByUsedInInvestingActivitiesContinuingOperations",
            "ifrs-full:CashFlowsFromUsedInInvestingActivities"],
    "cff": ["us-gaap:NetCashProvidedByUsedInFinancingActivities",
            "us-gaap:NetCashProvidedByUsedInFinancingActivitiesContinuingOperations",
            "ifrs-full:CashFlowsFromUsedInFinancingActivities"],
    "capex": ["us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", "us-gaap:PaymentsToAcquireProductiveAssets",
              "ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
              "ifrs-full:PurchaseOfPropertyPlantAndEquipment"],
    "impuesto": ["us-gaap:IncomeTaxExpenseBenefit", "ifrs-full:IncomeTaxExpenseContinuingOperations"],
    "antesImpuesto": ["us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                      "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
                      "ifrs-full:ProfitLossBeforeTax"],
    # Balance (instantes)
    "deudaLP": ["us-gaap:LongTermDebt", "us-gaap:LongTermDebtAndCapitalLeaseObligations",
                "us-gaap:SeniorNotes", "us-gaap:ConvertibleNotesPayable", "us-gaap:LongTermNotesPayable"],
    "deudaLPnc": ["us-gaap:LongTermDebtNoncurrent", "us-gaap:LongTermDebtAndCapitalLeaseObligationsNoncurrent",
                  "ifrs-full:NoncurrentPortionOfNoncurrentBorrowings", "ifrs-full:NoncurrentBorrowings"],
    "deudaLPc": ["us-gaap:LongTermDebtCurrent", "us-gaap:LongTermDebtAndCapitalLeaseObligationsCurrent",
                 "ifrs-full:CurrentPortionOfNoncurrentBorrowings", "ifrs-full:CurrentBorrowings"],
    "deudaCP": ["us-gaap:ShortTermBorrowings", "us-gaap:CommercialPaper"],
    "patrimonio": ["us-gaap:StockholdersEquity",
                   "us-gaap:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
                   "ifrs-full:EquityAttributableToOwnersOfParent", "ifrs-full:Equity"],
    "caja": ["us-gaap:CashAndCashEquivalentsAtCarryingValue",
             "us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
             "ifrs-full:CashAndCashEquivalents"],
}
INSTANTES = {"deudaLP", "deudaLPnc", "deudaLPc", "deudaCP", "patrimonio", "caja"}
FORMULARIOS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A", "10-KT"}

PREGUNTAS = [
    "¿Crece de verdad?",
    "¿Gana plata con lo que vende?",
    "¿La utilidad se convierte en caja?",
    "¿Aguanta un mal año?",
    "¿Usa bien el capital?",
]
REGLAS = [
    "Ventas y BPA sobre 25 % y sin frenar dos trimestres seguidos",
    "Margen bruto y operacional estables o subiendo en 3 años",
    "Flujo libre ≥ 80 % de la utilidad, generado por la operación",
    "Deuda total menor que 3 años de flujo libre",
    "ROIC sobre 15 %",
]
PUNTOS = {"si": 1.0, "medias": 0.5, "no": 0.0}


# ---------------------------------------------------------------------------
# Peticiones a la SEC
# ---------------------------------------------------------------------------
_sec_lock = threading.Lock()
_sec_ultima = [0.0]
_diag = {"secPeticiones": 0, "secErrores": 0, "ultimoErrorSec": None,
         "tvColumnas": None, "ultimoErrorTv": None, "cola": 0, "calculadas": 0}


class SinSec(Exception):
    """La SEC no se puede usar (sin identificacion, sin CIK, bloqueada)."""


def _sec_get(url):
    if not SEC_USER_AGENT:
        raise SinSec("falta la variable SEC_USER_AGENT en Render")
    with _sec_lock:
        espera = _SEC_PAUSA - (time.time() - _sec_ultima[0])
        if espera > 0:
            time.sleep(espera)
        _sec_ultima[0] = time.time()
    _diag["secPeticiones"] += 1
    r = requests.get(url, headers={"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"},
                     timeout=_TIMEOUT)
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        _diag["secErrores"] += 1
        _diag["ultimoErrorSec"] = f"HTTP {r.status_code} en {url[-80:]}"
        if r.status_code in (403, 429):
            raise SinSec(f"la SEC respondió {r.status_code}")
        return None
    return r.json()


_cik_cache = {"mapa": None, "ts": 0.0}


def cik_de(ticker):
    if _cik_cache["mapa"] is None or time.time() - _cik_cache["ts"] > 86400:
        datos = _sec_get(_TICKERS_URL) or {}
        mapa = {}
        for fila in datos.values() if isinstance(datos, dict) else []:
            t = str(fila.get("ticker") or "").upper()
            if t and fila.get("cik_str"):
                mapa.setdefault(t, int(fila["cik_str"]))
        if not mapa:
            raise SinSec("no se pudo bajar la tabla de tickers de la SEC")
        _cik_cache.update(mapa=mapa, ts=time.time())
    m = _cik_cache["mapa"]
    t = ticker.upper()
    return m.get(t) or m.get(t.replace("-", ".")) or m.get(t.replace("-", ""))


# ---------------------------------------------------------------------------
# Series a partir de los hechos XBRL
# ---------------------------------------------------------------------------
def _d(iso):
    return date.fromisoformat(iso[:10])


def _hechos(json_concepto):
    """Hechos de la UNIDAD con mas datos (USD, EUR, DKK, USD/shares...). Las
    razones de la ficha no dependen de la moneda, asi que una empresa que
    reporta en coronas danesas sirve igual."""
    unidades = (json_concepto or {}).get("units") or {}
    if not unidades:
        return []
    unidad = max(unidades, key=lambda u: (u.startswith("USD"), len(unidades[u])))
    return [h for h in unidades[unidad]
            if h.get("form") in FORMULARIOS and isinstance(h.get("val"), (int, float)) and h.get("end")]


def _dedup(hechos):
    """Un valor por periodo (inicio, fin): el de la presentacion mas nueva
    (las restataciones pisan a lo original)."""
    por = {}
    for h in hechos:
        k = (h.get("start"), h["end"])
        if k not in por or (h.get("filed") or "") >= (por[k].get("filed") or ""):
            por[k] = h
    return list(por.values())


def _dias(h):
    return (_d(h["end"]) - _d(h["start"])).days + 1 if h.get("start") else 0


def trimestres(hechos):
    """[(fin, valor)] de trimestres sueltos, de mas viejo a mas nuevo.
    Toma los de 3 meses directos y deriva el resto restando acumulados del
    mismo año (los 10-Q traen el flujo de caja acumulado: 6 y 9 meses; el
    cuarto trimestre es el año menos los 9 meses)."""
    hs = [h for h in _dedup(hechos) if h.get("start")]
    q = {}
    for h in hs:
        if 80 <= _dias(h) <= 100:
            q[h["end"]] = h["val"]
    por_inicio = {}
    for h in hs:
        if 80 <= _dias(h) <= 380:
            por_inicio.setdefault(h["start"], []).append(h)
    for grupo in por_inicio.values():
        grupo.sort(key=lambda h: h["end"])
        for a, b in zip(grupo, grupo[1:]):
            if b["end"] not in q and 80 <= (_d(b["end"]) - _d(a["end"])).days <= 100:
                q[b["end"]] = b["val"] - a["val"]
    # Cuarto trimestre cuando el 10-Q solo trae los 3 meses (sin acumulado):
    # el año menos los tres trimestres que caen dentro.
    for h in hs:
        if 350 <= _dias(h) <= 380 and h["end"] not in q:
            dentro = [v for f, v in q.items() if h["start"] < f < h["end"]]
            if len(dentro) == 3:
                q[h["end"]] = h["val"] - sum(dentro)
    return sorted(q.items())


def anuales(hechos):
    """[(fin, valor)] de años fiscales (350-380 dias)."""
    return sorted((h["end"], h["val"]) for h in _dedup(hechos) if h.get("start") and 350 <= _dias(h) <= 380)


def ultimos_4(serie):
    """Los ultimos 4 trimestres SI son consecutivos (80-100 dias entre si)."""
    if len(serie) < 4:
        return None
    u = serie[-4:]
    for (f1, _), (f2, _) in zip(u, u[1:]):
        if not 80 <= (_d(f2) - _d(f1)).days <= 100:
            return None
    return u


def ttm(hechos):
    """Suma de los ultimos 12 meses: 4 trimestres consecutivos, o si la
    empresa no reporta trimestres (20-F), el ultimo año fiscal. Devuelve
    (valor, hasta, "ttm"|"anual") o None."""
    u = ultimos_4(trimestres(hechos))
    if u and (_hoy() - _d(u[-1][0])).days <= 200:
        return sum(v for _, v in u), u[-1][0], "ttm"
    a = anuales(hechos)
    if a and (_hoy() - _d(a[-1][0])).days <= 550:
        return a[-1][1], a[-1][0], "anual"
    return None


def instante(hechos, desde=None):
    """(valor, fecha) del balance mas reciente. Con `desde` (fecha ISO), uno
    mas viejo no sirve: es una etiqueta que la empresa dejo de usar, y su
    ultimo valor es de hace años."""
    hs = [h for h in _dedup(hechos) if not h.get("start")]
    if not hs:
        return None
    h = max(hs, key=lambda x: (x["end"], x.get("filed") or ""))
    if desde and h["end"] < desde:
        return None
    return h["val"], h["end"]


def _hoy():
    return date.today()


def frescos(serie, dias):
    """La serie si su ultimo dato tiene menos de `dias`; si no, vacia."""
    return serie if serie and (_hoy() - _d(serie[-1][0])).days <= dias else []


def _reciente(hechos, dias=500):
    fines = [h["end"] for h in hechos]
    return bool(fines) and (_hoy() - _d(max(fines))).days <= dias


def concepto(cik, nombre, pedir=None, taxonomia=None):
    """Hechos del concepto, juntando hasta DOS etiquetas candidatas (las
    empresas cambian de etiqueta con los años: Revenues ->
    RevenueFromContract...). La primera con datos recientes manda en los
    periodos que se repiten. `taxonomia` ("us-gaap" o "ifrs-full") evita
    pedir etiquetas de la otra: cada una que no existe es una peticion
    perdida."""
    pedir = pedir or (lambda tax, tag: _sec_get(_CONCEPTO_URL.format(cik=cik, tax=tax, tag=tag)))
    juntos, usadas = [], []
    for cand in CONCEPTOS[nombre]:
        tax, tag = cand.split(":", 1)
        if taxonomia and tax != taxonomia:
            continue
        hs = _hechos(pedir(tax, tag))
        if not hs:
            continue
        ya = {(h.get("start"), h["end"]) for h in juntos}
        juntos += [h for h in hs if (h.get("start"), h["end"]) not in ya]
        usadas.append(cand)
        if len(usadas) == 2 or (_reciente(hs) and len(hs) >= 12):
            break
    return juntos, usadas


# ---------------------------------------------------------------------------
# Las cinco preguntas
# ---------------------------------------------------------------------------
def _pct(v):
    return None if v is None else round(v * 100, 1)


def _yoy(serie):
    """Crecimiento de cada uno de los ultimos 3 trimestres contra el mismo
    trimestre del año anterior. None donde la base es <= 0 (no se puede
    medir un % sobre una perdida)."""
    if len(serie) < 7:
        return None
    por_fecha = [(_d(f), v) for f, v in serie]
    out = []
    for fin, v in por_fecha[-3:]:
        base = next((b for f, b in por_fecha if 350 <= (fin - f).days <= 380), None)
        out.append((v / base - 1) if base and base > 0 else None)
    return out


def _frena(g):
    """Frena dos trimestres seguidos: el crecimiento baja en el ultimo y
    tambien en el anterior, cada vez en mas de 1 punto (30,2 % -> 30,0 % no
    es frenar, es ruido)."""
    return g is not None and None not in g and g[2] < g[1] - 0.01 and g[1] < g[0] - 0.01


def p1_crece(ventas_q, bpa_q, ventas_a=None, bpa_a=None):
    gv, gb = _yoy(ventas_q), _yoy(bpa_q)
    nota = None
    if gv is None and ventas_a and len(ventas_a) >= 2:
        # Sin trimestres (20-F): crecimiento anual, sin poder ver si frena.
        a, b = ventas_a[-2][1], ventas_a[-1][1]
        gv = [None, None, (b / a - 1) if a > 0 else None]
        if bpa_a and len(bpa_a) >= 2 and bpa_a[-2][1] > 0:
            gb = [None, None, bpa_a[-1][1] / bpa_a[-2][1] - 1]
        nota = "Con años fiscales (no reporta trimestres): no se puede ver si frena."
    v = gv[-1] if gv else None
    b = gb[-1] if gb else None
    det = {"ventas": _pct(v), "bpa": _pct(b),
           "ventasTrim": [_pct(x) for x in gv] if gv else None, "bpaTrim": [_pct(x) for x in gb] if gb else None}
    if v is None:
        return None, det, nota or "Sin ventas trimestrales comparables."
    if b is None:
        # BPA negativo un año atras, o sin dato: se juzga solo con ventas.
        return ("medias" if v >= 0.25 else "no"), det, (nota or "BPA sin base positiva para comparar: se mira solo ventas.")
    frena = _frena(gv) or _frena(gb)
    det["frena"] = frena
    if v >= 0.25 and b >= 0.25:
        return ("medias" if frena else "si"), det, ("Frena dos trimestres seguidos." if frena else nota)
    if (v >= 0.25 and b >= 0.15) or (b >= 0.25 and v >= 0.15):
        return "medias", det, nota
    return "no", det, nota


def p2_margenes(ventas_a, bruta_a, costo_a, oper_a):
    """Margen del ultimo año fiscal contra el de 3 años antes (o el mas
    viejo disponible, minimo 2 años atras)."""
    v = dict(ventas_a or [])
    if len(v) < 3:
        return None, {}, "Menos de 3 años fiscales para comparar."
    fines = sorted(v)
    ult = fines[-1]
    ant = fines[-4] if len(fines) >= 4 else fines[0]
    años = len(fines) - 1 - fines.index(ant)
    bru = dict(bruta_a or [])
    cos = dict(costo_a or [])

    def m_bruto(f):
        if f in bru and v.get(f):
            return bru[f] / v[f]
        if f in cos and v.get(f):
            return (v[f] - cos[f]) / v[f]
        return None
    ope = dict(oper_a or [])

    def m_oper(f):
        return ope[f] / v[f] if f in ope and v.get(f) else None
    mb1, mb0, mo1, mo0 = m_bruto(ult), m_bruto(ant), m_oper(ult), m_oper(ant)
    det = {"bruto": _pct(mb1), "brutoAntes": _pct(mb0), "operacional": _pct(mo1),
           "operacionalAntes": _pct(mo0), "años": años}
    ok = []
    if mb1 is not None and mb0 is not None:
        ok.append(mb1 - mb0 >= -0.02)
    if mo1 is not None and mo0 is not None:
        ok.append(mo1 - mo0 >= -0.02)
    if not ok:
        return None, det, "Sin margen bruto ni operacional comparables."
    nota = (f"Comparado con {años} años atrás." if años != 3 else None)
    if len(ok) == 1:
        nota = ((nota + " ") if nota else "") + "Solo hay uno de los dos márgenes."
        return ("si" if ok[0] else "no"), det, nota
    return ("si" if all(ok) else "medias" if any(ok) else "no"), det, nota


def p3_caja(cfo, capex, utilidad):
    if cfo is None or utilidad is None:
        return None, {}, "Falta el flujo operacional o la utilidad."
    fcf = cfo - (capex or 0)
    det = {"flujoLibre": fcf, "utilidad": utilidad, "flujoOperacional": cfo,
           "relacion": _pct(fcf / utilidad) if utilidad > 0 else None}
    nota = None if capex is not None else "Sin capex reportado: flujo libre = flujo operacional."
    if cfo <= 0 or fcf <= 0:
        return "no", det, "Flujo libre negativo."
    if utilidad <= 0:
        return "medias", det, "Genera caja pero la utilidad es negativa."
    r = fcf / utilidad
    return ("si" if r >= 0.8 else "medias" if r >= 0.5 else "no"), det, nota


def p4_deuda(deuda, fcf):
    if deuda is None:
        return None, {}, "Sin dato de deuda."
    det = {"deuda": deuda, "flujoLibre": fcf}
    if deuda <= 0:
        return "si", dict(det, años=0), "Sin deuda financiera reportada."
    if fcf is None:
        return None, det, "Sin flujo libre."
    if fcf <= 0:
        return "no", det, "Tiene deuda y el flujo libre es negativo."
    años = deuda / fcf
    det["años"] = round(años, 1)
    return ("si" if años < 3 else "medias" if años <= 5 else "no"), det, None


def p5_roic(oper, impuesto, antes, deuda, patrimonio, caja):
    if oper is None or patrimonio is None:
        return None, {}, "Falta la utilidad operacional o el patrimonio."
    tasa = 0.21
    if impuesto is not None and antes and antes > 0:
        tasa = min(max(impuesto / antes, 0.0), 0.35)
    capital = (deuda or 0) + patrimonio - (caja or 0)
    det = {"tasaImpuesto": _pct(tasa), "capitalInvertido": capital}
    if capital <= 0:
        return None, det, "Capital invertido negativo (mucha caja o patrimonio negativo): el ROIC no se puede leer."
    roic = oper * (1 - tasa) / capital
    det["roic"] = _pct(roic)
    return ("si" if roic > 0.15 else "medias" if roic >= 0.10 else "no"), det, None


FIRMAS = {
    "+--": "Genera, invierte y devuelve plata a accionistas o bancos. Es la que se busca.",
    "+-+": "Invierte más de lo que genera y se financia para crecer.",
    "++-": "Vende activos o inversiones para pagar deuda.",
    "+++": "Genera caja, vende activos y además se financia: acumula caja.",
    "--+": "El negocio no se paga solo: lo sostienen bancos y accionistas.",
    "-+-": "Quema caja y vende activos para sobrevivir.",
    "-++": "Quema caja y vende activos para sobrevivir.",
    "---": "Quema caja por todos lados: se está comiendo su caja.",
}


def firma_caja(cfo, cfi, cff):
    if None in (cfo, cfi, cff):
        return None
    s = "".join("+" if x >= 0 else "-" for x in (cfo, cfi, cff))
    return {"signos": s.replace("-", "−"), "texto": FIRMAS[s], "mala": cfo < 0,
            "operacional": cfo, "inversion": cfi, "financiamiento": cff}


def armar_ficha(ticker, res, firma, fuente, extra=None):
    preguntas, puntaje, resp = [], 0.0, 0
    for i, (r, det, nota, fte) in enumerate(res):
        if r is not None:
            puntaje += PUNTOS[r]
            resp += 1
        preguntas.append({"n": i + 1, "pregunta": PREGUNTAS[i], "regla": REGLAS[i],
                          "resultado": r, "puntos": PUNTOS.get(r), "datos": det, "nota": nota, "fuente": fte})
    maximo = puntaje + (5 - resp)
    if resp == 5:
        veredicto = "calidad" if puntaje >= 4 else ("vigilar" if puntaje >= 3 else "fuera")
    else:
        veredicto = "fuera" if maximo < 3 else "incompleta"
    return dict({"ticker": ticker, "disponible": resp > 0, "fuente": fuente, "preguntas": preguntas,
                 "firma": firma, "puntaje": puntaje, "respondidas": resp, "maximo": maximo,
                 "veredicto": veredicto, "calculado": datetime.now(timezone.utc).isoformat()}, **(extra or {}))


def ficha_desde_sec(ticker, cik, pedir=None):
    """La ficha con los datos de la SEC. Los None de cada pregunta los llena
    despues el respaldo de TradingView. ~20 peticiones chicas en el caso
    normal: las etiquetas alternativas se piden solo si falta la principal."""
    c = {}

    def traer(nombre, tax=None):
        c[nombre] = concepto(cik, nombre, pedir, tax)
        return c[nombre][0]

    # La utilidad decide la taxonomia (us-gaap o ifrs-full) para el resto.
    traer("utilidad")
    usadas = c["utilidad"][1]
    tax = usadas[0].split(":")[0] if usadas else None
    for k in ("ventas", "bpa", "operacional", "cfo", "cfi", "cff", "capex", "impuesto",
              "antesImpuesto", "patrimonio", "caja"):
        traer(k, tax)
    if not traer("bruta", tax):
        traer("costo", tax)
    h = {k: v[0] for k, v in c.items()}
    if not (h["ventas"] or h["utilidad"] or h["cfo"]):
        return None
    # 1: trimestres solo si estan al dia (si no, años fiscales)
    vq, bq = frescos(trimestres(h["ventas"]), 200), frescos(trimestres(h["bpa"]), 200)
    va, ba = frescos(anuales(h["ventas"]), 550), frescos(anuales(h["bpa"]), 550)
    r1 = p1_crece(vq, bq if vq else [], va, ba)
    # 2
    r2 = p2_margenes(va, anuales(h.get("bruta") or []), anuales(h.get("costo") or []),
                     anuales(h["operacional"]))
    # flujos de 12 meses
    t = {k: ttm(h[k]) for k in ("cfo", "cfi", "cff", "capex", "utilidad", "operacional", "impuesto", "antesImpuesto")}
    val = {k: (v[0] if v else None) for k, v in t.items()}
    capex = abs(val["capex"]) if val["capex"] is not None else None
    r3 = p3_caja(val["cfo"], capex, val["utilidad"])
    # balance: fecha del patrimonio como referencia de "al dia"
    pat = instante(h["patrimonio"])
    caja = instante(h["caja"])
    ref = (pat or caja or (None, None))[1]
    desde = ((_d(ref) if ref else _hoy()) - timedelta(days=100)).isoformat()
    deuda = None
    lp = instante(traer("deudaLP", tax), desde)
    if lp:
        deuda = lp[0]
    else:
        nc = instante(traer("deudaLPnc", tax), desde)
        cc = instante(traer("deudaLPc", tax), desde)
        if nc or cc:
            deuda = (nc[0] if nc else 0) + (cc[0] if cc else 0)
    cp = instante(traer("deudaCP", tax), desde)
    if deuda is None and pat:
        # Sin ninguna etiqueta de deuda al dia, pero con balance: no tiene.
        deuda = 0.0
    if deuda is not None and cp:
        deuda += cp[0]
    fcf = (val["cfo"] - (capex or 0)) if val["cfo"] is not None else None
    r4 = p4_deuda(deuda, fcf)
    r5 = p5_roic(val["operacional"], val["impuesto"], val["antesImpuesto"], deuda,
                 pat[0] if pat else None, caja[0] if caja else None)
    firma = firma_caja(val["cfo"], val["cfi"], val["cff"])
    hasta = max([v[1] for v in t.values() if v] + [""]) or None
    periodo = "anual" if any(v and v[2] == "anual" for v in t.values()) else "ttm"
    res = [(r[0], r[1], r[2], "sec" if r[0] is not None else None) for r in (r1, r2, r3, r4, r5)]
    return armar_ficha(ticker, res, firma, "sec", {
        "cik": cik, "edgar": _EDGAR_URL.format(cik=cik), "hasta": hasta, "periodo": periodo,
        "taxonomia": tax, "etiquetas": {k: v[1] for k, v in c.items() if v[1]}})


# ---------------------------------------------------------------------------
# Respaldo: TradingView
# ---------------------------------------------------------------------------
def completar_con_tv(ficha, ticker, tv):
    """Llena con TradingView las preguntas que quedaron sin dato. `tv` es la
    fila de fuente_tradingview.fundamentales(): numeros del momento, sin
    historia. Si no hay ficha de la SEC, arma una entera con esto."""
    if not tv:
        return ficha
    res = []
    base = ficha["preguntas"] if ficha else [None] * 5
    for i in range(5):
        p = base[i]
        if p and p["resultado"] is not None:
            res.append((p["resultado"], p["datos"], p["nota"], p["fuente"]))
            continue
        r = (None, {}, None)
        if i == 0 and tv.get("crecVentas") is not None:
            v, b = tv["crecVentas"] / 100, (tv.get("crecBpa") / 100 if tv.get("crecBpa") is not None else None)
            if b is None:
                r = (("medias" if v >= 0.25 else "no"), {"ventas": _pct(v)}, "Solo ventas (TradingView, 12 meses).")
            elif v >= 0.25 and b >= 0.25:
                r = ("si", {"ventas": _pct(v), "bpa": _pct(b)}, "TradingView, 12 meses: no se pudo ver si frena.")
            elif (v >= 0.25 and b >= 0.15) or (b >= 0.25 and v >= 0.15):
                r = ("medias", {"ventas": _pct(v), "bpa": _pct(b)}, "TradingView, 12 meses.")
            else:
                r = ("no", {"ventas": _pct(v), "bpa": _pct(b)}, "TradingView, 12 meses.")
        elif i == 2 and tv.get("fcf") is not None and tv.get("utilidad") is not None:
            cfo = tv.get("cfo") if tv.get("cfo") is not None else tv["fcf"]
            r = p3_caja(cfo, cfo - tv["fcf"], tv["utilidad"])
        elif i == 3 and tv.get("deuda") is not None:
            r = p4_deuda(tv["deuda"], tv.get("fcf"))
        elif i == 4 and tv.get("roic") is not None:
            roic = tv["roic"] / 100
            r = (("si" if roic > 0.15 else "medias" if roic >= 0.10 else "no"), {"roic": _pct(roic)}, "ROIC de TradingView.")
        res.append((r[0], r[1], r[2], "tradingview" if r[0] is not None else None))
    firma = (ficha or {}).get("firma") or firma_caja(tv.get("cfo"), tv.get("cfi"), tv.get("cff"))
    usadas_tv = any(x[3] == "tradingview" for x in res)
    fuente = ("sec+tradingview" if ficha and usadas_tv else (ficha or {}).get("fuente") or "tradingview")
    extra = {k: v for k, v in (ficha or {}).items()
             if k in ("cik", "edgar", "hasta", "periodo", "etiquetas")}
    if not ficha:
        extra["periodo"] = "ttm"
    return armar_ficha(ticker, res, firma, fuente, extra)


# ---------------------------------------------------------------------------
# Descripcion de la empresa (Yahoo), para las que la app no tiene escrita
# ---------------------------------------------------------------------------
_ABREV = r"(?<!\bInc)(?<!\bCorp)(?<!\bCo)(?<!\bLtd)(?<!\bU\.S)(?<!\bN\.V)(?<!\bS\.A)(?<!\bPLC)(?<!\bNo)"


def primera_oracion(texto, maximo=220):
    if not texto:
        return None
    t = " ".join(str(texto).split())
    m = re.search(_ABREV + r"\.\s+(?=[A-Z])", t)
    o = t[:m.start() + 1] if m else t
    return o if len(o) <= maximo else o[:maximo - 1].rsplit(" ", 1)[0] + "…"


def perfil_yahoo(ticker):
    try:
        import data_source
        res, _ = data_source.quote_summary(ticker, "assetProfile")
        ap = (res or {}).get("assetProfile") or {}
        resumen = primera_oracion(ap.get("longBusinessSummary"))
        if not (resumen or ap.get("industry")):
            return None
        return {"resumen": resumen, "industria": ap.get("industry"), "sector": ap.get("sector"),
                "fuente": "yahoo", "idioma": "en"}
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Cache, cola y el hilo que trabaja
# ---------------------------------------------------------------------------
_lock = threading.Lock()
_cache = {}          # ticker -> {"ficha": {...}, "ts": epoch}
_cola = deque()
_en_cola = set()
_hilo = [None]
_cargado = [False]


def _cargar_disco():
    if _cargado[0]:
        return
    _cargado[0] = True
    try:
        with open(FICHAS_FILE) as f:
            d = json.load(f)
        if isinstance(d, dict):
            _cache.update(d)
    except Exception:
        pass


def _guardar_disco():
    try:
        with _lock:
            copia = dict(_cache)
        with open(FICHAS_FILE, "w") as f:
            json.dump(copia, f)
    except Exception as e:
        print(f"[fichas] no se pudo guardar en disco: {e}")


def en_cache(ticker):
    _cargar_disco()
    c = _cache.get(ticker)
    if not c:
        return None
    ttl = TTL_OK if (c.get("ficha") or {}).get("disponible") else TTL_FALLO
    return c["ficha"] if time.time() - c["ts"] <= ttl else None


def calcular(ticker, tv_fn=None):
    """Una ficha completa (bloquea). La usa el hilo de la cola."""
    ficha, motivo_sec = None, None
    try:
        cik = cik_de(ticker)
        if cik:
            ficha = ficha_desde_sec(ticker, cik)
            if ficha is None:
                motivo_sec = "la SEC no tiene estados en XBRL de esta empresa"
        else:
            motivo_sec = "no está en la SEC"
    except SinSec as e:
        motivo_sec = str(e)
    except Exception as e:
        motivo_sec = f"{type(e).__name__}: {e}"
    if ficha is None or ficha["respondidas"] < 5 or ficha.get("firma") is None:
        try:
            import fuente_tradingview
            tv = (tv_fn or fuente_tradingview.fundamentales)([ticker]).get(ticker)
            ficha = completar_con_tv(ficha, ticker, tv)
        except Exception as e:
            _diag["ultimoErrorTv"] = f"{type(e).__name__}: {e}"
    if ficha is None:
        ficha = {"ticker": ticker, "disponible": False,
                 "motivo": motivo_sec or "ni la SEC ni TradingView entregaron datos",
                 "calculado": datetime.now(timezone.utc).isoformat()}
    elif motivo_sec:
        ficha["motivoSec"] = motivo_sec
    # La descripcion de Yahoo solo para las que la app no tiene escrita (las
    # que sigue Cristian vienen en español en la app): una consulta menos a
    # Yahoo por ficha, que ya nos ha negado el crumb mas de una vez.
    ficha["perfil"] = None if ticker in SIN_PERFIL else perfil_yahoo(ticker)
    return ficha


def _trabajar():
    while True:
        with _lock:
            if not _cola:
                _hilo[0] = None
                _diag["cola"] = 0
                return
            t = _cola.popleft()
            _diag["cola"] = len(_cola)
        try:
            f = calcular(t)
        except Exception as e:
            f = {"ticker": t, "disponible": False, "motivo": f"{type(e).__name__}: {e}"}
        with _lock:
            _cache[t] = {"ficha": f, "ts": time.time()}
            _en_cola.discard(t)
            _diag["calculadas"] += 1
        _guardar_disco()


def pedir(tickers, primero=False):
    """Devuelve (fichas_listas, pendientes). Lo que no esta en cache entra a
    la cola y el hilo lo calcula en segundo plano. `primero`: pasan adelante
    de la cola (lo que Cristian esta mirando: Explorar, su cartera, una
    ficha abierta), por sobre lo que pide la grilla al ir apareciendo."""
    listas, pend = {}, []
    with _lock:
        for t in tickers:
            f = en_cache(t)
            if f is not None:
                listas[t] = f
                continue
            pend.append(t)
            if t in _en_cola and primero:
                try:
                    _cola.remove(t)
                except ValueError:
                    pass
                _cola.appendleft(t)
            elif t not in _en_cola:
                _en_cola.add(t)
                (_cola.appendleft if primero else _cola.append)(t)
        _diag["cola"] = len(_cola)
        if _cola and _hilo[0] is None:
            _hilo[0] = threading.Thread(target=_trabajar, name="fichas-sec", daemon=True)
            _hilo[0].start()
    return listas, pend


def diagnostico():
    return dict(_diag, secIdentificado=bool(SEC_USER_AGENT), enCache=len(_cache),
                pendientes=sorted(_en_cola), basicosEnCache=len(_basicos_cache))


# ---------------------------------------------------------------------------
# RESPALDO DE TRADINGVIEW EN EXPLORAR (17-dic-2026)
# ---------------------------------------------------------------------------
# El 17-dic-2026 el screener de TradingView le respondio 403 a Render y Yahoo
# seguia negando el crumb (429): el embudo llego al filtro de capitalizacion
# con 47 acciones y ninguna traia el dato, asi que se corto ahi y dio "0
# candidatas" que no querian decir nada. Cristian pidio usar la SEC como
# respaldo de TradingView.
#
# QUE SALE DE LA SEC, POR ACCION (~4 peticiones chicas, ~1 s)
#   * Crecimiento del BPA diluido y de las ventas, TTM contra los 12 meses
#     anteriores: la MISMA medida que filtra TradingView. Ocho trimestres (el
#     que el 10-Q no trae suelto se deriva de los acumulados, igual que en la
#     ficha). La que solo reporta años fiscales (20-F) se compara año contra
#     año y queda marcada "anual".
#   * Capitalizacion = acciones en circulacion de la portada del ultimo
#     10-Q/10-K × el precio de la corrida. Las empresas con varias clases
#     (Alphabet A/B/C) informan una cifra por clase: se suman.
#   * Sector e industria desde el codigo SIC de la empresa en EDGAR.
#
# LO QUE NO SE INVENTA
#   * Base <= 0 (un año atras perdia plata): crecimiento en blanco, igual que
#     en TradingView.
#   * ADR (reporta con 20-F): la SEC no dice cuantas acciones representa cada
#     ADR (TSMC: 5), asi que la capitalizacion queda en blanco y la intenta
#     Nasdaq. Lo mismo si el BPA es de otra clase de accion que la que cotiza
#     (Berkshire: BPA por accion A, precio de la B): se nota porque el P/E da
#     menos de 1.
#   * Codigos SIC "cajon de sastre" (7389 servicios NEC, 6770 SPAC...): sin
#     industria, para que Explorar no junte como "misma industria" a empresas
#     que no se parecen en nada.
#
# PRECIO Y MEDIAS NO: la SEC no tiene cotizaciones. Sin TradingView siguen
# saliendo de Yahoo (un historial por accion, con tope de tiempo).
#
# CORRE SECUENCIAL, con la misma pausa de 0,2 s entre peticiones que la ficha
# (las dos comparten _sec_get: juntas nunca pasan de 5 por segundo; la SEC
# permite 10). Cache de 3 dias por accion: la segunda corrida del dia no le
# pide nada a la SEC, y la que se corto por tiempo sigue donde quedo.
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
TTL_BASICOS = 3 * 86400
TTL_PERFIL_SEC = 30 * 86400
_SIN_PEDIR = "sin pedir"
_basicos_lock = threading.Lock()
_basicos_cache = {}      # ticker -> {"d": {...} | None, "motivo": str, "ts": epoch}
_perfil_cache = {}       # cik -> {"p": {...}, "ts": epoch}

# Codigos SIC que son un cajon de sastre. Dos empresas con el mismo no se
# parecen en nada (Visa y una consultora comparten el 7389).
SIC_CAJON = {"3990", "5090", "5190", "6199", "6770", "7380", "7389", "8900", "9995", "9999"}

# Codigo SIC -> sector con los nombres de Yahoo, que son los que la app sabe
# cruzar con los ETF de sector (igual que hace fuente_tradingview con los de
# FactSet). Gana el PRIMER rango que calza, por eso los especificos van antes
# que los generales. Es una aproximacion: el SIC es de 1987 y no separa
# "Comunicaciones" como GICS (Alphabet y Meta caen en 7370, Technology, igual
# que en TradingView).
_SIC_SECTOR = [
    (1311, 1389, "Energy"), (1220, 1241, "Energy"),            # petroleo, gas, carbon
    (1000, 1499, "Basic Materials"),                            # mineria
    (1531, 1531, "Consumer Cyclical"),                          # constructoras de viviendas
    (1500, 1799, "Industrials"),
    (2833, 2836, "Healthcare"),                                 # farmaceuticas, biologicos
    (2840, 2844, "Consumer Defensive"),                         # jabones, cosmeticos
    (2911, 2999, "Energy"),                                     # refinacion
    (2000, 2199, "Consumer Defensive"),                         # alimentos, bebidas, tabaco
    (2200, 2399, "Consumer Cyclical"),                          # textiles, vestuario
    (2500, 2599, "Consumer Cyclical"),                          # muebles
    (2700, 2799, "Communication Services"),                     # editoriales
    (2400, 2899, "Basic Materials"),                            # madera, papel, quimicos
    (3000, 3199, "Consumer Cyclical"),                          # neumaticos, calzado
    (3200, 3399, "Basic Materials"),                            # cemento, vidrio, acero
    (3570, 3579, "Technology"),                                 # computadores
    (3630, 3639, "Consumer Cyclical"),                          # electrodomesticos
    (3651, 3652, "Technology"), (3660, 3679, "Technology"),     # telecom, semiconductores
    (3695, 3695, "Technology"),
    (3711, 3711, "Consumer Cyclical"), (3714, 3714, "Consumer Cyclical"),
    (3716, 3716, "Consumer Cyclical"), (3751, 3751, "Consumer Cyclical"),
    (3812, 3812, "Industrials"),                                # defensa, navegacion
    (3840, 3851, "Healthcare"),                                 # instrumental medico
    (3800, 3899, "Technology"),                                 # instrumentos de medicion
    (3400, 3799, "Industrials"),
    (3900, 3989, "Consumer Cyclical"), (3991, 3999, "Consumer Cyclical"),
    (4610, 4619, "Energy"), (4922, 4923, "Energy"),             # oleoductos, gasoductos
    (4700, 4729, "Consumer Cyclical"),                          # viajes (Booking, Expedia)
    (4000, 4799, "Industrials"),                                # transporte
    (4800, 4899, "Communication Services"),
    (4950, 4959, "Industrials"),                                # residuos
    (4900, 4999, "Utilities"),
    (5045, 5045, "Technology"), (5065, 5065, "Technology"),
    (5047, 5047, "Healthcare"), (5122, 5122, "Healthcare"),
    (5013, 5013, "Consumer Cyclical"),
    (5140, 5149, "Consumer Defensive"), (5180, 5182, "Consumer Defensive"),
    (5171, 5172, "Energy"),
    (5050, 5052, "Basic Materials"),
    (5000, 5089, "Industrials"), (5091, 5189, "Industrials"), (5191, 5199, "Industrials"),
    (5331, 5331, "Consumer Defensive"), (5399, 5399, "Consumer Defensive"),
    (5400, 5499, "Consumer Defensive"),                         # supermercados
    (5912, 5912, "Healthcare"),                                 # farmacias
    (5200, 5999, "Consumer Cyclical"),
    (6500, 6599, "Real Estate"), (6798, 6798, "Real Estate"),   # inmobiliarias, REIT
    (6792, 6792, "Energy"),
    (6199, 6199, "Financial Services"), (6770, 6770, "Financial Services"),
    (6000, 6799, "Financial Services"),
    (7370, 7379, "Technology"),
    (7310, 7319, "Communication Services"),                     # publicidad
    (7800, 7899, "Communication Services"),                     # cine, streaming
    (7300, 7379, "Industrials"), (7381, 7388, "Industrials"), (7390, 7399, "Industrials"),
    (7000, 7299, "Consumer Cyclical"),                          # hoteles, servicios personales
    (7500, 7599, "Consumer Cyclical"),
    (7900, 7999, "Consumer Cyclical"),                          # entretencion, casinos
    (8000, 8099, "Healthcare"), (8731, 8731, "Healthcare"),     # salud, investigacion clinica
    (8200, 8299, "Consumer Defensive"),                         # educacion
    (7600, 8899, "Industrials"), (8901, 8999, "Industrials"),
    (100, 999, "Consumer Defensive"),                           # agricultura
]


def sector_de_sic(sic):
    """Sector (nombres de Yahoo) para un codigo SIC. None si no se sabe o si
    el codigo es un cajon de sastre sin sector claro (7389, 3990...)."""
    try:
        n = int(str(sic).strip())
    except (TypeError, ValueError):
        return None
    for desde, hasta, sector in _SIC_SECTOR:
        if desde <= n <= hasta:
            return sector
    return None


def industria_de_sic(sic, descripcion):
    """La descripcion del SIC en EDGAR ("Semiconductors & Related Devices"),
    salvo los cajones de sastre."""
    s = str(sic or "").strip()
    if not s or s in SIC_CAJON:
        return None
    return (descripcion or "").strip() or None


def crec_12m(hechos):
    """Crecimiento de los ultimos 12 meses contra los 12 anteriores, en %.
    Devuelve (pct, como, hasta, motivo): como = "ttm" (8 trimestres seguidos,
    el ultimo de hace menos de 200 dias) o "anual" (ultimo año fiscal contra
    el anterior, cuando no hay trimestres: 20-F). pct = None si no se puede o
    si la base es <= 0 (no hay % sobre una perdida)."""
    if not hechos:
        return None, None, None, "sin datos"
    q = trimestres(hechos)
    if len(q) >= 8:
        u = q[-8:]
        seguidos = all(80 <= (_d(b[0]) - _d(a[0])).days <= 100 for a, b in zip(u, u[1:]))
        if seguidos and (_hoy() - _d(u[-1][0])).days <= 200:
            actual = sum(v for _, v in u[4:])
            antes = sum(v for _, v in u[:4])
            if antes <= 0:
                return None, "ttm", u[-1][0], "base ≤ 0"
            return round((actual / antes - 1) * 100, 1), "ttm", u[-1][0], "ok"
    a = anuales(hechos)
    if len(a) >= 2 and (_hoy() - _d(a[-1][0])).days <= 550 \
            and 350 <= (_d(a[-1][0]) - _d(a[-2][0])).days <= 380:
        actual, antes = a[-1][1], a[-2][1]
        if antes <= 0:
            return None, "anual", a[-1][0], "base ≤ 0"
        return round((actual / antes - 1) * 100, 1), "anual", a[-1][0], "ok"
    return None, None, None, "sin 8 trimestres seguidos ni 2 años al día"


def _acciones_de(js, instante=True):
    """(acciones, fecha, formulario) del dato mas nuevo de acciones en
    circulacion, o None. instante=True: portada (dei), con una cifra por
    clase si la empresa tiene varias -- se suman, salvo que una de ellas sea
    el total de las otras. instante=False: promedio diluido del ultimo
    periodo (trae duracion; se toma el mas corto)."""
    unidades = (js or {}).get("units") or {}
    hs = [h for h in (unidades.get("shares") or [])
          if h.get("form") in FORMULARIOS and isinstance(h.get("val"), (int, float))
          and h["val"] > 0 and h.get("end")]
    if not instante:
        hs = [h for h in hs if h.get("start")]
    if not hs:
        return None
    fin = max(h["end"] for h in hs)
    del_fin = [h for h in hs if h["end"] == fin]
    ultima = max(del_fin, key=lambda h: h.get("filed") or "")
    misma = [h for h in del_fin if h.get("accn") == ultima.get("accn")]
    if not instante:
        h = min(misma, key=_dias)
        return h["val"], fin, h.get("form")
    valores = sorted({h["val"] for h in misma}, reverse=True)
    if len(valores) == 1 or abs(valores[0] - sum(valores[1:])) <= 0.005 * valores[0]:
        total = valores[0]
    else:
        total = sum(valores)
    return total, fin, ultima.get("form")


def _acciones(pedir):
    """(acciones, fecha, fuente, motivo_si_no_hay)."""
    r, fuente = _acciones_de(pedir("dei", "EntityCommonStockSharesOutstanding")), "portada"
    if not r:
        r = _acciones_de(pedir("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"), instante=False)
        fuente = "promedio diluido"
    if not r:
        return None, None, None, "la SEC no trae acciones en circulación"
    val, fin, form = r
    if (_hoy() - _d(fin)).days > 400:
        return None, fin, fuente, f"acciones en circulación viejas (al {fin})"
    if str(form or "").startswith("20-F"):
        return None, fin, fuente, "ADR (20-F): la SEC no dice cuántas acciones representa cada ADR"
    return val, fin, fuente, None


def perfil_sec(cik, get=None):
    """{sic, sicDescripcion, nombre} de la empresa en EDGAR. Cache 30 dias."""
    c = _perfil_cache.get(cik)
    if c and time.time() - c["ts"] <= TTL_PERFIL_SEC:
        return c["p"]
    js = (get or _sec_get)(_SUBMISSIONS_URL.format(cik=cik)) or {}
    p = {"sic": str(js.get("sic") or "").strip() or None,
         "sicDescripcion": str(js.get("sicDescription") or "").strip() or None,
         "nombre": str(js.get("name") or "").strip() or None}
    if js:
        # Una respuesta vacia (un 500 pasajero) no se recuerda 30 dias.
        _perfil_cache[cik] = {"p": p, "ts": time.time()}
    return p


def _basicos_crudos(ticker, cuenta):
    """Lo que no depende del precio, desde la SEC. (crudo|None, motivo).
    Lanza SinSec si la SEC no se puede usar (sin identificacion, 403, 429)."""
    cik = cik_de(ticker)
    if not cik:
        return None, "no está en la SEC"

    def get(url):
        cuenta[0] += 1
        return _sec_get(url)

    def pedir(tax, tag):
        return get(_CONCEPTO_URL.format(cik=cik, tax=tax, tag=tag))

    # El BPA decide la taxonomia (us-gaap o ifrs-full) de las ventas: cada
    # etiqueta de la otra que se pide es una peticion perdida.
    bpa, usadas = concepto(cik, "bpa", pedir)
    tax = usadas[0].split(":")[0] if usadas else None
    ventas, _ = concepto(cik, "ventas", pedir, tax)
    gb, gv = crec_12m(bpa), crec_12m(ventas)
    ultimo = max(bpa + ventas, key=lambda h: (h["end"], h.get("filed") or ""), default=None)
    formulario = (ultimo or {}).get("form") or None
    if str(formulario or "").startswith("20-F"):
        # Ni se piden las acciones: la capitalizacion de un ADR no sale de aca.
        acc = (None, None, None, "ADR (20-F): la SEC no dice cuántas acciones representa cada ADR")
    else:
        acc = _acciones(pedir)
    perfil = perfil_sec(cik, get)
    if not bpa and not ventas and acc[0] is None and not perfil.get("sic"):
        return None, "la SEC no tiene estados en XBRL de esta empresa"
    eps = ttm(bpa) if bpa else None
    return {
        "cik": cik, "formulario": formulario, "taxonomia": tax,
        "crecBpa": gb[0], "crecBpaComo": gb[1], "crecBpaHasta": gb[2], "crecBpaMotivo": gb[3],
        "crecVentas": gv[0], "crecVentasComo": gv[1], "crecVentasHasta": gv[2], "crecVentasMotivo": gv[3],
        "bpaTTM": eps[0] if eps else None,
        "acciones": acc[0], "accionesFecha": acc[1], "accionesFuente": acc[2], "accionesMotivo": acc[3],
        "sic": perfil.get("sic"), "sicDescripcion": perfil.get("sicDescripcion"),
        "nombre": perfil.get("nombre"),
    }, "ok"


def _codigo_cap(motivo):
    """Motivo corto de una capitalizacion en blanco, para el recuento."""
    m = motivo or ""
    for clave, codigo in (("ADR", "ADR"), ("otra clase", "BPA de otra clase de acción"),
                          ("viejas", "acciones en circulación viejas"),
                          ("no trae acciones", "falta de acciones en circulación"),
                          ("fuera de rango", "valor fuera de rango"), ("sin precio", "falta de precio")):
        if clave in m:
            return codigo
    return m[:40] or "?"


def _armar_basicos(c, precio):
    """El formato de `fund` de explorar.py, con la capitalizacion al precio de
    esta corrida."""
    cap, cap_motivo = None, c.get("accionesMotivo")
    acc, bpa = c.get("acciones"), c.get("bpaTTM")
    if acc and not (isinstance(precio, (int, float)) and precio > 0):
        cap_motivo = "sin precio"
    elif acc:
        if isinstance(bpa, (int, float)) and bpa > 0 and precio / bpa < 1:
            cap_motivo = "el BPA de la SEC es de otra clase de acción que la que cotiza (P/E < 1)"
        elif not 0.05e9 <= acc * precio <= 8e12:
            cap_motivo = f"capitalización fuera de rango ({acc * precio / 1e9:,.1f} B)"
        else:
            cap = round(acc * precio / 1e9, 2)
    comos = {c.get("crecBpaComo") if c.get("crecBpa") is not None else None,
             c.get("crecVentasComo") if c.get("crecVentas") is not None else None} - {None}
    sector = sector_de_sic(c.get("sic"))
    industria = industria_de_sic(c.get("sic"), c.get("sicDescripcion"))
    return {
        "capB": cap, "capFuente": "sec" if cap is not None else None, "capMotivo": None if cap is not None else cap_motivo,
        "crecBpa": c.get("crecBpa"), "crecVentas": c.get("crecVentas"),
        "crecFuente": ("anual" if "anual" in comos else "ttm") if comos else None,
        "sector": sector, "industria": industria,
        "fuenteSector": "sec" if (sector or industria) else None,
        "sic": c.get("sic"),
        "nombre": c.get("nombre"),
    }


def basicos(ticker, precio=None, solo_cache=False, cuenta=None):
    """(datos|None, motivo, desde_cache). Con solo_cache=True no se le pide
    nada a la SEC: si no esta en cache devuelve (None, _SIN_PEDIR, False)."""
    cuenta = cuenta if cuenta is not None else [0]
    with _basicos_lock:
        c = _basicos_cache.get(ticker)
    if c and time.time() - c["ts"] <= (TTL_BASICOS if c["d"] else TTL_FALLO):
        crudo, motivo, de_cache = c["d"], c["motivo"], True
    elif solo_cache:
        return None, _SIN_PEDIR, False
    else:
        crudo, motivo = _basicos_crudos(ticker, cuenta)
        with _basicos_lock:
            _basicos_cache[ticker] = {"d": crudo, "motivo": motivo, "ts": time.time()}
        de_cache = False
    if not crudo:
        return None, motivo, de_cache
    return _armar_basicos(crudo, precio), motivo, de_cache


def basicos_lote(tickers, precios=None, tope_seg=180, avance=None):
    """
    ({ticker: datos}, diagnostico) para Explorar.

    Secuencial y en el orden en que llegan (explorar las manda de la mas
    liquida a la menos). Con tope de tiempo: pasado el tope, solo se usa lo
    que ya este en cache, y el resto queda "sin pedir" para Yahoo/Nasdaq y
    para la proxima corrida. Un 403/429 de la SEC (o tres errores de red
    seguidos) corta las peticiones de inmediato: insistir puede terminar en
    un bloqueo de la IP.
    """
    t0 = time.time()
    precios = precios or {}
    cuenta = [0]
    datos = {}
    d = {"ok": True, "motivo": "ok", "pedidas": len(tickers), "conDatos": 0, "desdeCache": 0,
         "sinSec": 0, "sinPedir": 0, "errores": 0, "conCapitalizacion": 0, "conCrecBpa": 0,
         "conCrecVentas": 0, "anuales": 0, "conSector": 0, "conIndustria": 0,
         "capEnBlanco": {}, "noEstan": [], "topeSeg": tope_seg}
    if not SEC_USER_AGENT:
        d.update(ok=False, motivo="falta la variable SEC_USER_AGENT en Render", sinPedir=len(tickers),
                 segundos=0.0, peticiones=0)
        return datos, d
    parar, seguidos = None, 0
    for i, t in enumerate(tickers):
        solo_cache = parar is not None or (time.time() - t0) > tope_seg
        try:
            r, motivo, de_cache = basicos(t, precios.get(t), solo_cache, cuenta)
            seguidos = 0
        except SinSec as e:
            parar = parar or f"la SEC no se pudo usar: {e}"
            r, motivo, de_cache = None, _SIN_PEDIR, False
        except Exception as e:
            d["errores"] += 1
            seguidos += 1
            if seguidos >= 3 and not parar:
                parar = f"la SEC no responde ({type(e).__name__}: {str(e)[:80]})"
            r, motivo, de_cache = None, _SIN_PEDIR, False
        if avance:
            try:
                avance(i + 1, len(tickers))
            except Exception:
                pass
        if de_cache:
            d["desdeCache"] += 1
        if r is None:
            if motivo == _SIN_PEDIR:
                d["sinPedir"] += 1
            else:
                d["sinSec"] += 1
                if len(d["noEstan"]) < 15:
                    d["noEstan"].append(t)
            continue
        datos[t] = r
        d["conDatos"] += 1
        d["conCapitalizacion"] += r["capB"] is not None
        d["conCrecBpa"] += r["crecBpa"] is not None
        d["conCrecVentas"] += r["crecVentas"] is not None
        d["anuales"] += r["crecFuente"] == "anual"
        d["conSector"] += bool(r["sector"])
        d["conIndustria"] += bool(r["industria"])
        if r["capB"] is None:
            m = _codigo_cap(r.get("capMotivo"))
            d["capEnBlanco"][m] = d["capEnBlanco"].get(m, 0) + 1
    d["segundos"] = round(time.time() - t0, 1)
    d["peticiones"] = cuenta[0]
    if parar:
        d.update(ok=False, motivo=parar)
    elif d["sinPedir"]:
        d["motivo"] = (f"tope de {tope_seg} s: {d['sinPedir']} quedaron sin pedir "
                       f"(la próxima corrida sigue desde ahí)")
    print(f"[sec] Explorar: {d['conDatos']} de {len(tickers)} con datos "
          f"({d['desdeCache']} de caché, {d['peticiones']} peticiones, {d['segundos']} s) · {d['motivo']}")
    return datos, d
