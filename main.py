"""
Lista compartida de tickers.

ANTES este archivo tambien era un punto de entrada de linea de comandos
(`python main.py --loop`) que corria su propio ciclo de alertas por fuera
del servidor Flask. Ese camino quedo roto por el rediseño de v3 -- llamaba
a data_source.get_quotes() con el formato viejo, a alerts_engine.py (logica
de umbral -4% que ya no se usa) y a notify.send_email_alert()/
send_push_alert() con firmas de 4 argumentos que signals.py y notify.py ya
no tienen (ver notify.send_alert(), bidireccional).

Como server.py SOLO necesita `from main import TICKERS` para armar la
grilla de la app, y el resto de este archivo nunca se ejecuta bajo
gunicorn (no es `__main__`), se dejo unicamente la lista: mantener el
codigo viejo generaba un riesgo real -- si alguna de esas funciones dejaba
de existir con ese nombre (como paso ahora, send_email_alert -> send_alert),
el `import` de arriba fallaba y tumbaba TODO el servidor al desplegar,
aunque nadie fuera a correr `python main.py --loop` nunca.
"""

# ---------------------------------------------------------------------------
# Ambiente 1 (Chile · CLP)
# ---------------------------------------------------------------------------
# REDUCIDO A 5 NOMBRES (agosto 2026, a pedido de Cristian).
# Desde el 8-oct-2026 son 7: volvieron ANDINA-B y CHILE (ver la lista).
#
# POR QUE
# =======
# Cristian esta migrando su cartera de Chile a EE.UU. Las unicas posiciones
# chilenas que le quedan -- y que esta cerrando, no abriendo -- son estas
# cinco. Barrer los 50 papeles chilenos de antes gastaba ~50 peticiones a
# Yahoo en cada ciclo para mirar acciones que no va a comprar. Ese
# presupuesto de peticiones es exactamente el que necesitaba el Nasdaq-100
# que se agrega mas abajo: el ciclo dura lo mismo que antes, pero mirando
# cosas que si le sirven.
#
# LO QUE ESTO NO HACE
# ===================
# No borra nada. Las 45 que salieron quedan aca abajo comentadas, en el
# mismo orden, y volver a activar cualquiera es descomentar una linea. El
# buscador de la app sigue encontrando cualquier ticker que este en esta
# lista -- si algun dia Cristian quiere mirar SQM-B otra vez, se
# descomenta y listo.
#
# OJO AL DESPLEGAR: si tienes una posicion registrada en "Mis movimientos"
# de una accion que NO este en esta lista, esa posicion deja de mostrarse
# en "Mi Cartera" (la app arma la grilla desde aca). Los movimientos NO se
# pierden -- siguen en el respaldo y en el historial -- pero la fila
# desaparece hasta que el ticker vuelva a la lista. Antes de subir esto,
# revisa que tus posiciones chilenas abiertas sean solo estas cinco.
TICKERS = [
    "COPEC", "FALABELLA", "RIPLEY", "LTM", "SOCOVESA",
    # -- Reactivadas a pedido de Cristian (8-oct-2026): Embotelladora Andina
    #    serie B y Banco de Chile. Estaban comentadas mas abajo desde el
    #    recorte de agosto; son las mismas dos lineas, descomentadas. Chile
    #    pasa de 5 a 7 simbolos por ciclo.
    "ANDINA-B", "CHILE",
    # -- Sacadas del barrido en agosto 2026 (ver comentario de arriba).
    #    Estaban todas verificadas contra Yahoo Finance y funcionaban; se
    #    quitaron por presupuesto de peticiones, no porque fallaran.
    # "AGUAS-A", "BCI", "BSANTANDER", "CAP", "CCU",
    # "CENCOSUD", "CMPC", "COLBUN", "CONCHATORO",
    # "ECL", "ENELAM", "ENELCHILE", "ENTEL", "IAM",
    # "MALLPLAZA", "PARAUCO",
    # "SMU", "SONDA", "SQM-B", "VAPORES",
    # -- Las siguientes eran del IGPA (indice mas amplio), no del IPSA --
    # "ANTARCHILE", "QUINENCO", "HABITAT", "CUPRUM",
    # "PROVIDA", "PLANVITAL", "SK", "CAMANCHACA",
    # "ALMENDRAL", "ENELGXCH", "WATTS", "CRISTALES", "BESALCO",
    # "PUCOBRE", "LIPIGAS", "BLUMAR", "ORO-BLANCO", "AAISA",
    # "ENJOY", "INDISA",
    # "ITAUCL", "CENCOSHOPP", "ILC", "SALFACORP", "SMSAAM",
    # Removidas antes de esto (no existen en Yahoo Finance con .SN,
    # confirmado en produccion): ITAUCORP, SECURITY, BICECORP, SAAM, EMBONOR
]

# Ambiente 2 (EE.UU. · USD) -- especificacion v3, seccion 2.3. Nucleo de
# ETFs sugerido; ajustar segun preferencia real del usuario. Estos NO
# llevan sufijo .SN al pedirlos a Yahoo (ver data_source.get_market_data
# con suffix="").
# ---------------------------------------------------------------------------
# ETF DE SECTOR E INDUSTRIA -- una sola lista para toda la app
# ---------------------------------------------------------------------------
# Estas dos listas VIVIAN en explorar.py. Se movieron aca el 27-ago-2026,
# cuando los 21 que faltaban entraron a la grilla.
#
# POR QUE SE MOVIERON
# ===================
# Si se quedaban alla, agregar un sector nuevo obligaba a editar TRES
# listas: la de explorar.py, TICKERS_USA aca, y stocksUSA en el frontend.
# Olvidar una no da error: da una tarjeta que nunca recibe precio, o un
# simbolo que el servidor pide cada media hora y nadie ve. Ese desajuste
# silencioso ya nos costo caro con la grilla y el frontend, y no habia
# ninguna razon para repetirlo. Ahora explorar.py las IMPORTA de aca:
#
#     from main import ETFS_SECTOR, ETFS_INDUSTRIA
#
# Esa direccion es la unica que se puede: main.py no importa NADA (mira el
# docstring de arriba, se dejo asi a proposito), asi que no hay import
# circular posible. Al reves si lo habria, porque explorar.py arrastra
# requests, data_source e indicador_fuerza_fase.
#
# EL FORMATO ES (nombre, ticker) y lo pide explorar.py: el nombre es la
# etiqueta que se muestra en el paso 1, y el ticker es lo que se le manda a
# Yahoo. Agregar un sector aca lo mete solo en los tres lugares: en el paso
# 1 de Explorar, en la grilla (TICKERS_USA, mas abajo) y en la lista de
# exclusion del embudo (ETFS_NO_ANALIZAR). Lo unico que sigue quedando a
# mano es la entrada del frontend, que es otro archivo.
_ETFS_SECTOR_CRUDO = [
    ("Tecnología", "XLK"), ("Salud", "XLV"), ("Financiero", "XLF"),
    ("Consumo discrecional", "XLY"), ("Consumo básico", "XLP"),
    ("Energía", "XLE"), ("Industrial", "XLI"), ("Materiales", "XLB"),
    ("Utilities", "XLU"), ("Inmobiliario", "XLRE"), ("Comunicaciones", "XLC"),
]

_ETFS_INDUSTRIA_CRUDO = [
    ("Semiconductores", "SMH"), ("Software", "IGV"), ("Ciberseguridad", "CIBR"),
    ("Biotecnología", "XBI"), ("Aeroespacial y defensa", "ITA"),
    ("Banca regional", "KRE"), ("Retail", "XRT"), ("Petróleo y gas E&P", "XOP"),
    ("Oro y mineras", "GDX"), ("Transporte", "IYT"),
    ("Infraestructura", "PAVE"), ("Nuclear / uranio", "URA"),
]

# Los nombres publicos que importa explorar.py.
ETFS_SECTOR = _ETFS_SECTOR_CRUDO
ETFS_INDUSTRIA = _ETFS_INDUSTRIA_CRUDO

TICKERS_USA = [
    # --- Nucleo de ETF (los 7 que ya estaban) ---
    "VOO", "VTI", "VT", "VXUS", "QQQM", "QQQ", "SCHD",
    "BND",
    # --- 100 acciones grandes de EE.UU. ---
    # Elegidas del catalogo de Racional que me pasaste, priorizando
    # capitalizacion de mercado y peso en el S&P 500. Se dejaron fuera a
    # proposito: ETF apalancados/inversos (2X, 3X, "Short"), warrants,
    # papeles OTC y tickers marcados .OLD en ese catalogo -- Honeywell
    # aparecia como "HON.OLD", que es un simbolo retirado, asi que no se
    # incluyo en vez de arriesgar un 404 permanente.
    #
    # OJO con Berkshire: el catalogo lo lista como "BRK.B", pero Yahoo usa
    # guion en las clases de accion. Aca va "BRK-B" porque este texto se
    # manda tal cual como simbolo a Yahoo (ver data_source.get_market_data).
    # Block aparece como "XYZ": cambio su simbolo desde "SQ" en enero 2025.
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META",
    "TSLA", "AVGO", "TSM", "ORCL", "NFLX", "AMD",
    "CRM", "ADBE", "INTC", "QCOM", "TXN", "AMAT",
    "LRCX", "KLAC", "MU", "ASML", "ARM", "PLTR",
    "NOW", "INTU", "IBM", "CSCO", "ACN", "UBER",
    "SHOP", "PANW", "CRWD", "SNOW", "ANET", "MRVL",
    "DELL", "SMCI", "COIN", "SPOT", "ABNB", "BKNG",
    "MELI", "XYZ", "PYPL", "BRK-B", "JPM", "V",
    "MA", "BAC", "WFC", "GS", "MS", "C",
    "BLK", "AXP", "SCHW", "SPGI", "KKR", "BX",
    "LLY", "JNJ", "UNH", "ABBV", "MRK", "TMO",
    "ABT", "PFE", "AMGN", "DHR", "ISRG", "NVO",
    "VRTX", "BMY", "MDT", "WMT", "COST", "PG",
    "HD", "KO", "PEP", "MCD", "NKE", "SBUX",
    "DIS", "PM", "TGT", "LOW", "TJX", "XOM",
    "CVX", "COP", "CAT", "BA", "GE", "RTX",
    "UNP", "LMT", "DE", "LIN",
    # Agregado a pedido: ETF sectorial de aeroespacial/defensa.
    "ITA",
    # Agregadas a pedido (lista revisada una por una contra lo que ya
    # estaba, solo se suman las que faltaban -- ANET y LLY ya estaban):
    # Skyward Specialty Insurance, Ero Copper, Enova International,
    # Paysign, WisdomTree.
    "SKWD", "ERO", "ENVA", "PAYS", "WT",

    # --- Cripto (agosto 2026, a pedido de Cristian) ---
    # ACTUALIZADO 27-ago-2026: EN EL FRONTEND esto ya NO vive en la grilla de
    # EE.UU. -- se movio a `stocksCripto`, que es el ambiente Cripto, y ahi se
    # muestra EN PESOS (Cristian compra en Buda.com, en pesos; mientras estuvo
    # del lado de EE.UU. su costo se guardaba como si fueran dolares y la
    # tarjeta marcaba -99,9%).
    #
    # ACA, EN EL BACKEND, TIENE QUE SEGUIR EN ESTA LISTA. De aca sale su
    # precio, por /quotes-usa, igual que antes; el frontend lo multiplica por
    # el dolar observado que ya recibe en /quotes. Sacarlo de aca dejaria la
    # tarjeta en "Calculando..." para siempre.
    #
    # Por eso la comprobacion "backend y frontend tienen la misma lista" ahora
    # es contra la UNION de las dos listas del frontend:
    #     TICKERS_USA  ==  stocksUSA  +  stocksCripto
    #
    # Agregar otra moneda son tres lugares: el ticker aca, en CRIPTO_TICKERS
    # del frontend y en su `stocksCripto`. Yahoo las nombra PAR-USD
    # (ETH-USD, SOL-USD), igual que BTC-USD.
    # Yahoo entrega BTC-USD por el mismo endpoint de precio/historial que
    # cualquier accion (ver data_source.get_market_data, suffix=""), asi que
    # no necesita ningun codigo aparte para aparecer en la grilla ni para
    # que Explorar le baje el historial. Lo que SI es distinto: no tiene
    # capitalizacion bursatil ni crecimiento de utilidades/ingresos como una
    # empresa, asi que esos tres filtros de Explorar no se le pueden aplicar
    # -- ver SIN_FUNDAMENTALES mas abajo. Lo que SI se le calcula igual que
    # al resto: precio, volumen, tendencia, fase de Weinstein y fuerza
    # relativa contra el indice.
    "BTC-USD",

    # -----------------------------------------------------------------------
    # NASDAQ-100 (agosto 2026)
    # -----------------------------------------------------------------------
    # Agregado con el presupuesto de peticiones que liberaron los 45 papeles
    # chilenos que salieron de TICKERS. Son SOLO los miembros del indice que
    # NO estaban ya en la lista de arriba -- AAPL, MSFT, NVDA, AMZN, GOOGL,
    # META, TSLA, AVGO, NFLX, AMD, COST, PEP, ADBE, CSCO, INTU, TXN, QCOM,
    # AMAT, LRCX, KLAC, MU, ASML, ARM, PLTR, PANW, CRWD, ABNB, BKNG, MELI,
    # PYPL, ISRG, AMGN, VRTX, SBUX, LIN, MRVL, INTC, APP y ANET ya estaban,
    # asi que no se repiten.
    #
    # POR QUE ESTOS Y NO OTROS
    # ========================
    # Es un indice publico y estable: sus miembros se pueden verificar, a
    # diferencia de inventar una lista "de crecimiento" a ojo. Se dejaron
    # FUERA a proposito los casos donde el simbolo pudo cambiar y un 404
    # permanente costaria una peticion en cada ciclo para siempre (mismo
    # problema que ya paso con ITAUCORP y SAAM en Chile): ANSS (Ansys fue
    # absorbida por Synopsys en 2025) y WBD (se dividio en dos empresas).
    # Si alguna de estas igual falla, data_source.py lo imprime en el log
    # con el nombre del simbolo -- revisa el log del primer despliegue y
    # comenta la que aparezca.
    #
    # HON va con su simbolo real. En el catalogo de Racional aparecia como
    # "HON.OLD" y por eso se habia dejado fuera en v3; ese sufijo era del
    # catalogo, no de Yahoo, donde Honeywell es simplemente HON.
    "GOOG", "ADI", "ADP", "ADSK", "AEP", "AXON", "AZN",
    "BIIB", "BKR", "CCEP", "CDNS", "CDW", "CEG", "CHTR",
    "CMCSA", "CPRT", "CSGP", "CSX", "CTAS", "CTSH", "DASH",
    "DDOG", "DXCM", "EA", "EXC", "FANG", "FAST", "FTNT",
    "GEHC", "GFS", "GILD", "HON", "IDXX", "KDP", "KHC",
    "LULU", "MAR", "MCHP", "MNST", "MSTR", "NXPI", "ODFL",
    "ON", "ORLY", "PAYX", "PCAR", "PDD", "REGN", "ROP",
    "ROST", "SNPS", "TEAM", "TMUS", "TTD", "TTWO", "VRSK",
    "WDAY", "XEL", "ZS",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (27-ago-2026)
    # -----------------------------------------------------------------------
    # De la lista que paso venian diez nombres, pero DELL, LLY, MA y V ya
    # estaban en la grilla desde antes -- no se repiten aca (repetirlos
    # rompe el assert de mas abajo). Estas seis son las que faltaban de
    # verdad.
    #
    # TRES SON ETF, y por eso ademas van a ETFS_NO_ANALIZAR mas abajo: se
    # ven en la grilla, pero no entran al embudo de Explorar (un fondo no
    # tiene capitalizacion ni crecimiento de utilidades que filtrar).
    #
    #   ARKK -- ARK Innovation. Fondo de gestion activa de tecnologia.
    #   IYT  -- iShares U.S. Transportation. OJO: este simbolo YA se usaba
    #           en explorar.py como el ETF de la industria "Transporte" del
    #           paso 1. Que ahora tambien este en la grilla no lo rompe:
    #           son dos usos distintos del mismo simbolo y el historial se
    #           cachea igual, pero si algun dia se saca de aca, NO tocar el
    #           de explorar.py.
    #   URSP -- ProShares Ultra S&P 500 Equal Weight. Es APALANCADO 2x, la
    #           unica excepcion a la regla de "nada apalancado" que dice el
    #           comentario del bloque de las 100 grandes. Entra porque
    #           Cristian lo pidio, pero amplifica al doble las subidas Y las
    #           bajadas: la alerta de caida se le va a disparar mucho mas
    #           seguido que al resto de la grilla, y no significa lo mismo.
    #
    # LAS OTRAS TRES SON ACCIONES NORMALES y si entran al embudo completo:
    #
    #   BUSE -- First Busey, banca regional (Nasdaq).
    #   HNGE -- Hinge Health, salud digital (NYSE). Salio a bolsa en mayo de
    #           2025, asi que recien ahora tiene el año de historial que
    #           necesitan la fase de Weinstein y la fuerza relativa. Si el
    #           embudo la deja en "sin dato", es por eso y no por un error.
    #   UBS  -- UBS Group AG, banca global (la accion que cotiza en NYSE).
    "ARKK", "BUSE", "HNGE", "IYT", "UBS", "URSP",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (11-sep-2026)
    # -----------------------------------------------------------------------
    # Mismo pedido de siempre, lista mas larga: de los 14 tickers que paso
    # esta vez, 10 ya estaban en la grilla (ARKK, BUSE, DELL, HNGE, IYT,
    # LLY, MA, UBS, URSP, V -- los primeros seis del bloque de arriba,
    # 27-ago-2026, y los otros cuatro de antes). Estas cuatro son las que
    # faltaban de verdad. Las cuatro son ACCIONES NORMALES, ninguna es ETF,
    # asi que entran al embudo completo (UNIVERSO_ANALISIS) apenas se
    # agregan aca -- no van a ETFS_NO_ANALIZAR.
    #
    #   CF   -- CF Industries. Fertilizantes nitrogenados (NYSE). Ya era
    #           miembro de SP500 mas abajo, asi que ya entraba al embudo;
    #           lo que le faltaba era la grilla.
    #   TECK -- Teck Resources Class B. Minera diversificada canadiense
    #           (cobre, zinc), cotiza en NYSE. No es miembro de SP500 ni de
    #           Nasdaq-100.
    #   CDNA -- CareDx. Diagnostico de trasplantes / genomica (Nasdaq). No
    #           es miembro de ningun indice de los que arma
    #           UNIVERSO_ANALISIS.
    #   DHT  -- DHT Holdings. Transporte maritimo de petroleo crudo (NYSE).
    #           Tampoco es miembro de indice.
    "CDNA", "CF", "DHT", "TECK",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (22-sep-2026)
    # -----------------------------------------------------------------------
    # Dos simbolos, uno de cada tipo -- por eso no se tratan igual:
    #
    #   SPCX -- Space Exploration Technologies Corp. Clase A (Nasdaq). Es
    #           ACCION NORMAL, asi que entra sola al embudo completo.
    #           OJO CON SU HISTORIAL: salio a bolsa en junio de 2026, asi
    #           que hoy tiene ~3 meses de precios. La SMA100 necesita 100
    #           ruedas (~5 meses) y la fuerza relativa compara contra 1 año:
    #           las dos van a decir "sin dato" hasta ~febrero de 2027. Eso
    #           NO es un error de la app ni un simbolo muerto -- es una
    #           empresa recien listada, igual que paso con HNGE. La tarjeta
    #           igual muestra precio, variacion del dia y alerta de caida.
    #
    #   VLUE -- iShares MSCI USA Value Factor ETF (Cboe). Es ETF, asi que
    #           ADEMAS va a ETFS_NO_ANALIZAR mas abajo: no tiene
    #           capitalizacion ni crecimiento de utilidades que filtrar, y
    #           sin esa exclusion el embudo lo mandaria a "revisar a mano"
    #           en cada corrida para nada. No es de sector ni de industria
    #           (es de FACTOR: value), asi que NO va en ETFS_SECTOR ni en
    #           ETFS_INDUSTRIA -- esas dos listas son las del paso 1 de
    #           Explorar y meterlo ahi le inventaria un sector que no tiene.
    #
    # LA GRILLA QUEDA EN 206. El acuerdo escrito era "si hay que agregar
    # mas, primero sacar algo"; Cristian eligio agregar sin sacar (22-sep-
    # 2026), porque el salto es chico (+1%). Si empiezan los 429 de Yahoo y
    # tarjetas pegadas en "Calculando...", ese es el sintoma y ahi si hay
    # que recortar.
    "SPCX", "VLUE",

    # -----------------------------------------------------------------------
    # ETF NUEVOS, AL SEPARAR LA PESTAÑA DE ETF (23-sep-2026)
    # -----------------------------------------------------------------------
    # Cristian separo la grilla de EE.UU. en dos ambientes, acciones y ETF, y
    # pidio ademas ampliar la lista de ETF. Estos siete son los que AGREGAN
    # algo que la grilla no tenia:
    #
    #   GLD  -- oro fisico. No habia ninguna exposicion a metales.
    #   SLV  -- plata fisica. Idem.
    #   TLT  -- bonos del Tesoro a 20+ años. BND es el agregado (corto y
    #           largo mezclados); TLT es la parte larga sola, que es la que
    #           se mueve con las tasas y sirve de contrapeso a las acciones.
    #   VIG  -- dividendos CRECIENTES. No es lo mismo que SCHD, que busca
    #           dividendo ALTO: son dos indices distintos y se comportan
    #           distinto en una caida.
    #   MTUM -- factor momentum.
    #   QUAL -- factor calidad.
    #   USMV -- factor minima volatilidad.
    #           Los tres ultimos son los hermanos de VLUE (factor value, que
    #           entro el 22-sep). Con los cuatro juntos se puede leer que
    #           FACTOR esta mandando, que es una lectura que antes no existia
    #           en la app.
    #
    # LO QUE SE DEJO FUERA A PROPOSITO, y por que -- son la misma curva dos
    # veces, y una tarjeta duplicada no informa, solo gasta una peticion:
    #
    #   SPY, IVV -- siguen el mismo indice que VOO, que ya esta. SPY ademas
    #               es el benchmark de Explorar (ver BENCHMARK en
    #               explorar.py); tenerlo tambien como tarjeta confundiria
    #               la referencia con una posicion.
    #   QQQ      -- mismo indice que QQQM, que ya esta (QQQM es el mismo
    #               fondo con menos comision).
    #   AGG      -- mismo agregado de bonos que BND.
    #   SOXX     -- mismos semiconductores que SMH, que ya esta como ETF de
    #               industria del paso 1 de Explorar.
    #
    # COSTO: la grilla pasa de 206 a 213 (+3%). Sigue siendo la MISMA tanda
    # de Yahoo cada 30 minutos -- separar la pestaña no cuesta nada, lo que
    # cuesta son estos siete simbolos. Si empiezan los 429 y las tarjetas se
    # quedan en "Calculando...", estos son los primeros candidatos a salir.
    "GLD", "SLV", "DBC", "TLT", "VIG", "MTUM", "QUAL", "USMV",

    # -----------------------------------------------------------------------
    # AGREGADA A PEDIDO DE CRISTIAN (1-oct-2026)
    # -----------------------------------------------------------------------
    #   TEVA -- Teva Pharmaceutical Industries (NYSE, ADR israeli).
    #           Farmaceutica de genericos. Accion normal: NO es ETF, asi que
    #           entra sola al embudo de Explorar (no esta en el S&P 500 ni
    #           en el Nasdaq-100, asi que este es el unico lugar que la mete).
    #
    # La grilla pasa de 215 a 216. Como en las veces anteriores, se agrega
    # sin sacar nada; si aparecen 429 de Yahoo y tarjetas en "Calculando...",
    # ahi toca recortar.
    "TEVA",

    # -----------------------------------------------------------------------
    # AGREGADA A PEDIDO DE CRISTIAN (5-oct-2026)
    # -----------------------------------------------------------------------
    #   KEYS -- Keysight Technologies (NYSE). Instrumentos de medicion y
    #           prueba electronica. Accion normal: NO es ETF. Ya estaba en
    #           el embudo de Explorar por ser del S&P 500 (ver SP500 mas
    #           abajo); lo nuevo es que ahora tiene TARJETA en la grilla y
    #           se refresca sola cada ciclo.
    #
    # La grilla pasa de 216 a 217. Se agrega sin sacar nada, igual que
    # TEVA; si aparecen 429 de Yahoo y tarjetas en "Calculando...", ahi
    # toca recortar.
    "KEYS",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (8-oct-2026)
    # -----------------------------------------------------------------------
    # El pedido traia seis simbolos de EE.UU.: EWJ, FAST, EXPD, DELL, HNGS
    # y BE. FAST y DELL ya tenian tarjeta desde antes -- no se repiten aca
    # (repetirlos rompe el assert de mas abajo). "HNGS" no se agrego: no es
    # un simbolo que se conozca, y lo mas probable es que sea HNGE (Hinge
    # Health), que ya esta en la grilla desde el 27-ago-2026. Estos tres
    # son los que faltaban de verdad:
    #
    #   EXPD -- Expeditors International of Washington (NYSE). Logistica y
    #           agenciamiento de carga. Accion normal: NO es ETF. Ya estaba
    #           en el embudo de Explorar por ser del S&P 500; lo nuevo es la
    #           TARJETA en la grilla.
    #   BE   -- Bloom Energy (NYSE). Celdas de combustible para generacion
    #           electrica en sitio. Accion normal: NO es ETF. No es del
    #           S&P 500 ni del Nasdaq-100, asi que este es el unico lugar
    #           que la mete al embudo.
    #   EWJ  -- iShares MSCI Japan ETF (NYSE Arca). Es ETF, asi que ADEMAS
    #           va a ETFS_NO_ANALIZAR y a ETFS_OTROS mas abajo. Es de PAIS,
    #           no de sector ni de industria: NO va en ETFS_SECTOR ni en
    #           ETFS_INDUSTRIA. Es el primer ETF de un solo pais de la
    #           grilla (VXUS es todo el mundo menos EE.UU.).
    #
    # La grilla pasa de 217 a 220 (43 ETF). Se agrega sin sacar nada, igual
    # que TEVA y KEYS; si aparecen 429 de Yahoo y tarjetas en
    # "Calculando...", ahi toca recortar.
    "EXPD", "BE", "EWJ",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (9-oct-2026)
    # -----------------------------------------------------------------------
    # El pedido decia "OIT y APH". "OIT" no es un simbolo que se conozca; se
    # asume IOT (Samsara), que es la que esta en el analisis del 9-oct.
    #
    #   APH -- Amphenol (NYSE). Conectores y sensores electronicos. Accion
    #          normal: NO es ETF. Ya estaba en el embudo de Explorar por ser
    #          del S&P 500; lo nuevo es la TARJETA en la grilla.
    #   IOT -- Samsara (NYSE). Plataforma de IoT para operaciones fisicas.
    #          Accion normal: NO es ETF. No es del S&P 500 ni del
    #          Nasdaq-100, asi que este es el unico lugar que la mete al
    #          embudo. Salio a bolsa en dic-2021: tiene historial de sobra.
    #
    # La grilla pasa de 220 a 222. Se agrega sin sacar nada, igual que TEVA,
    # KEYS y los de EXPD; si aparecen 429 de Yahoo y tarjetas en
    # "Calculando...", ahi toca recortar.
    "APH", "IOT",

    # -----------------------------------------------------------------------
    # AGREGADA A PEDIDO DE CRISTIAN (29-oct-2026)
    # -----------------------------------------------------------------------
    #   CNC -- Centene (NYSE). Seguros de salud administrados (Medicaid,
    #          Medicare, mercado de la ACA). Accion normal: NO es ETF. Ya
    #          estaba en el embudo de Explorar por ser del S&P 500; lo nuevo
    #          es la TARJETA en la grilla.
    #
    # La grilla pasa de 222 a 223. Igual que las anteriores, se agrega sin
    # sacar nada; si aparecen 429 de Yahoo y tarjetas en "Calculando...",
    # ahi toca recortar.
    "CNC",

    # -----------------------------------------------------------------------
    # AGREGADA A PEDIDO DE CRISTIAN (5-nov-2026)
    # -----------------------------------------------------------------------
    #   XMHQ -- Invesco S&P MidCap Quality ETF (NYSE Arca). Sigue al S&P
    #           MidCap 400 Quality: ~80 empresas MEDIANAS elegidas por
    #           rentabilidad sobre patrimonio, calidad de las utilidades
    #           (accruals) y bajo apalancamiento. Es ETF de FACTOR -- el
    #           hermano de QUAL en empresas medianas --, asi que ADEMAS va a
    #           ETFS_NO_ANALIZAR y a ETFS_OTROS mas abajo. NO va en
    #           ETFS_SECTOR ni en ETFS_INDUSTRIA.
    #
    # La grilla pasa de 223 a 224 (44 ETF). Igual que las anteriores, se
    # agrega sin sacar nada; si aparecen 429 de Yahoo y tarjetas en
    # "Calculando...", ahi toca recortar.
    "XMHQ",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (5-nov-2026, segundo pedido)
    # -----------------------------------------------------------------------
    # El pedido traia ocho: XBI, XMHQ, MTD, VLTO, VRSN, CCEP, WSM y FAST.
    # XBI (ETF de industria), XMHQ (recien agregado), CCEP y FAST ya tenian
    # tarjeta -- no se repiten (romperia el assert de mas abajo). Entran:
    #
    #   MTD  -- Mettler-Toledo (NYSE). Instrumentos de precision para
    #           laboratorio e industria.
    #   VLTO -- Veralto (NYSE). Calidad de agua y marcado/codificacion de
    #           envases; separada de Danaher en 2023.
    #   VRSN -- VeriSign (Nasdaq). Registro de los dominios .com y .net.
    #   WSM  -- Williams-Sonoma (NYSE). Retail de articulos para el hogar.
    #
    # Las cuatro son acciones normales (NO ETF) y ya estaban en el embudo de
    # Explorar por ser del S&P 500; lo nuevo es la TARJETA en la grilla.
    # La grilla pasa de 224 a 228. Igual que las anteriores, se agrega sin
    # sacar nada; si aparecen 429 de Yahoo y tarjetas en "Calculando...",
    # ahi toca recortar.
    "MTD", "VLTO", "VRSN", "WSM",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (13-nov-2026)
    # -----------------------------------------------------------------------
    #   LFST -- LifeStance Health Group (Nasdaq). Salud mental ambulatoria en
    #           EE.UU.: psiquiatras, psicologos y terapeutas, en consulta y
    #           por telemedicina, pagados sobre todo por seguros. Accion
    #           normal: NO es ETF.
    #   TGTX -- TG Therapeutics (Nasdaq). Biotecnologia; vive de Briumvi
    #           (ublituximab), anticuerpo anti-CD20 para la esclerosis
    #           multiple recurrente. Accion normal: NO es ETF.
    #
    # Ninguna es del S&P 500 ni del Nasdaq-100, asi que este es el unico
    # lugar que las mete al embudo de Explorar. Las dos tienen historial de
    # sobra (LFST salio a bolsa en jun-2021; TGTX cotiza hace mas de una
    # decada). La grilla pasa de 228 a 230. Igual que las anteriores, se
    # agrega sin sacar nada; si aparecen 429 de Yahoo y tarjetas en
    # "Calculando...", ahi toca recortar.
    "LFST", "TGTX",

    # -----------------------------------------------------------------------
    # AGREGADAS A PEDIDO DE CRISTIAN (20-nov-2026)
    # -----------------------------------------------------------------------
    #   KNSA -- Kiniksa Pharmaceuticals International, plc (Nasdaq). Biofarma
    #           comercial; vive de ARCALYST (rilonacept), para la pericarditis
    #           recurrente. Con sede en Londres, pero informa a la SEC con
    #           10-K/10-Q como una empresa de EE.UU. Accion normal: NO es ETF.
    #   CON  -- Concentra Group Holdings Parent (NYSE). La mayor red de salud
    #           ocupacional de EE.UU.: accidentes del trabajo, examenes
    #           preocupacionales y test de drogas, pagados por empleadores y
    #           seguros laborales. Separada de Select Medical; cotiza desde
    #           el 25-jul-2024. Accion normal: NO es ETF.
    #
    # Las dos salieron verdes en el analisis del 20-11-2026. Ninguna es del
    # S&P 500 ni del Nasdaq-100, asi que este es el unico lugar que las mete
    # a UNIVERSO_ANALISIS (541 -> 543). Las dos tienen mas de un ano de
    # historial, asi que la SMA100 y la fuerza relativa salen completas. La
    # grilla pasa de 230 a 232. Igual que las anteriores, se agrega sin
    # sacar nada; si aparecen 429 de Yahoo y tarjetas en "Calculando...",
    # ahi toca recortar.
    "KNSA", "CON",

    # -----------------------------------------------------------------------
    # AGREGADA A PEDIDO DE CRISTIAN (3-dic-2026): "incluir eton"
    # -----------------------------------------------------------------------
    #   ETON -- Eton Pharmaceuticals (Nasdaq). Farmaceutica de enfermedades
    #           raras: ALKINDI SPRINKLE (hidrocortisona pediatrica para la
    #           insuficiencia suprarrenal), Increlex y otros de nicho.
    #           Accion normal: NO es ETF. Cotiza desde nov-2018, asi que
    #           tiene historial de sobra.
    #
    # No es del S&P 500 ni del Nasdaq-100: este es el unico lugar que la
    # mete a UNIVERSO_ANALISIS (543 -> 544). La grilla pasa de 232 a 233,
    # sin sacar nada; si aparecen 429 de Yahoo, ahi toca recortar.
    "ETON",

    # -----------------------------------------------------------------------
    # AGREGADA A PEDIDO DE CRISTIAN (14-dic-2026): "incluir VCEL"
    # -----------------------------------------------------------------------
    #   VCEL -- Vericel Corp (Nasdaq). Medicina regenerativa: MACI
    #           (cartilago de rodilla cultivado a partir de celulas del
    #           propio paciente), Epicel (piel cultivada para grandes
    #           quemados) y NexoBrid (desbridamiento enzimatico de
    #           quemaduras). Accion normal: NO es ETF. Cotiza hace muchos
    #           anos (ex Aastrom Biosciences), asi que tiene historial de sobra.
    #
    # No es del S&P 500 ni del Nasdaq-100: este es el unico lugar que la
    # mete a UNIVERSO_ANALISIS. La grilla sube una tarjeta, sin sacar nada;
    # si aparecen 429 de Yahoo, ahi toca recortar.
    "VCEL",

    # -----------------------------------------------------------------------
    # LOS ETF DEL REPORTE QUE NO ESTABAN (17-dic-2026, a pedido)
    # -----------------------------------------------------------------------
    # Vienen en la cartera de ETF del reporte de Inversapiens desde el 18-nov
    # (DBEU desde diciembre) y no tenian precio en la app, asi que no se
    # podian esperar en "A seguir": el servidor no acepta ETF en la
    # watchlist personal (universo_mercado.py excluye los ETF).
    #   IAK  -- iShares U.S. Insurance: aseguradoras de EE.UU. (vida, danos).
    #   FSTA -- Fidelity MSCI Consumer Staples: consumo basico de EE.UU. de
    #           todo tamano (XLP solo trae las del S&P 500).
    #   VSDA -- VictoryShares Dividend Accelerator: 75 empresas con mas
    #           probabilidad de seguir subiendo su dividendo.
    #   SELV -- SEI Enhanced Low Volatility U.S. Large Cap: grandes de EE.UU.
    #           con menos volatilidad que el mercado (gestion activa).
    #   DBEU -- Xtrackers MSCI Europe Hedged Equity: Europa desarrollada con
    #           la moneda cubierta contra el dolar.
    # Son ETF: ADEMAS van a ETFS_NO_ANALIZAR y a ETFS_OTROS mas abajo.
    # La grilla pasa de 234 a 239.
    "IAK", "FSTA", "VSDA", "SELV", "DBEU",

    # -----------------------------------------------------------------------
    # LOS ETF DE SECTOR E INDUSTRIA (27-ago-2026)
    # -----------------------------------------------------------------------
    # Son los mismos 23 que Explorar mide en el paso 1 -- ITA e IYT ya
    # estaban en la grilla desde antes, asi que aca van los 21 restantes.
    # NO se escriben a mano: salen de ETFS_SECTOR y ETFS_INDUSTRIA, que
    # ahora viven mas abajo en este mismo archivo. Ver el comentario de esas
    # listas para saber por que se movieron desde explorar.py.
    #
    # POR QUE ENTRAN A LA GRILLA
    # ==========================
    # El metodo de Cristian empieza por el sector: primero se mira que
    # sector esta fuerte y despues se busca la accion adentro. Hasta ahora
    # esa lectura solo existia dentro de Explorar, que se corre a mano. En
    # la grilla se ven todos los dias, al lado de las acciones.
    #
    # LO QUE ESTO CUESTA
    # ==================
    # La grilla pasa de 179 a 200 simbolos: ~12% mas peticiones a Yahoo en
    # cada ciclo de 30 minutos. Sigue debajo del techo con el que se venia
    # trabajando, pero es el limite: si hay que agregar mas cosas, primero
    # sacar algo. El sintoma de haberse pasado son los 429 de Yahoo y las
    # tarjetas que se quedan en "Calculando..." (ver
    # data_source._MAX_WORKERS = 8, puesto justo por esto).
    #
    # Ninguno entra al embudo de Explorar: ETFS_NO_ANALIZAR los excluye a
    # todos automaticamente, mas abajo.
]

# Los 23 ETF del paso 1 se agregan aca y no escritos a mano arriba: los que
# ya estaban en la lista literal (ITA e IYT) se saltan, y el orden en que
# entran es el de ETFS_SECTOR/ETFS_INDUSTRIA, que es como se dibujan las
# tarjetas -- tiene que calzar con stocksUSA del frontend.
#
# OJO: se filtra por "no estaba ya" y NO se deduplica la lista entera a
# proposito. El assert de mas abajo tiene que seguir cachando un simbolo
# repetido escrito a mano en el bloque literal; si aca se dedujera todo, ese
# error se taparia solo y nunca lo veriamos.
TICKERS_USA += [t for _, t in _ETFS_SECTOR_CRUDO + _ETFS_INDUSTRIA_CRUDO
                if t not in TICKERS_USA]

# Control de tamaño: si esta lista crece mucho mas, el ciclo de fondo
# empieza a rozar el limite de 429 de Yahoo (data_source._MAX_WORKERS = 8
# esta puesto justo por eso). Cualquier ampliacion futura -- el S&P 500
# completo, por ejemplo -- deberia ir a un universo aparte que solo se
# recorra cuando Cristian pida el analisis a mano, NO en el ciclo de 30
# minutos que alimenta la grilla.
assert len(set(TICKERS_USA)) == len(TICKERS_USA), \
    "TICKERS_USA tiene simbolos repetidos: " + ", ".join(
        sorted({t for t in TICKERS_USA if TICKERS_USA.count(t) > 1}))

# ===========================================================================
# UNIVERSO DE ANALISIS -- S&P 500 + Nasdaq-100
# ===========================================================================
# ESTO NO SE BARRE CADA 30 MINUTOS. Leelo antes de tocarlo.
#
# TICKERS_USA (arriba) es la GRILLA: lo que la app dibuja como tarjetas y
# refresca solo, cada ciclo. Son 172 y ese numero esta calibrado contra el
# unico worker de Render y contra el limite de 429 de Yahoo.
#
# UNIVERSO_ANALISIS (esto) es otra cosa: la lista completa sobre la que
# corre el EMBUDO del modulo Explorar, y solo cuando Cristian aprieta
# "Ejecutar analisis" a mano. Son ~560 simbolos. Meterlos en el ciclo
# automatico tumbaria el servidor -- ya paso una vez, cuando el ambiente de
# EE.UU. crecio de 7 a 107 instrumentos y get_stats bloqueaba el worker
# hasta un minuto (ver el comentario largo en server.py). Por eso viven
# separados: uno es "lo que miro todo el rato", el otro es "lo que reviso
# cuando me siento a buscar".
#
# DE DONDE SALEN
# ==============
# Componentes del S&P 500 y del Nasdaq-100 tomados de las listas publicas
# de Wikipedia (agosto 2026), no escritos de memoria. Las clases de accion
# van con guion y no con punto, que es como las pide Yahoo: BRK-B, BF-B.
#
# "Todo el Nasdaq" son ~3.000 papeles, la mayoria micro caps sin volumen
# que el embudo descartaria en el primer filtro igual. El Nasdaq-100 es la
# parte que sirve, y es lo que esta aca.
#
# SIMBOLOS QUE PUEDEN NO EXISTIR
# ===============================
# En una lista de 500 siempre hay alguno renombrado o recien salido de
# bolsa. En vez de pedirte que leas logs, data_source.py ahora los pone en
# CUARENTENA solo: el primero que responde "no existe" queda anotado y no
# se vuelve a pedir mientras el servidor siga vivo. Se consultan en
# /universo-diag.
SP500 = [
    "A", "AAPL", "ABBV", "ABNB", "ABT", "ACGL", "ACN", "ADBE",
    "ADI", "ADM", "ADP", "ADSK", "AEE", "AEP", "AES", "AFL",
    "AIG", "AIZ", "AJG", "AKAM", "ALB", "ALGN", "ALL", "ALLE",
    "AMAT", "AMCR", "AMD", "AME", "AMGN", "AMP", "AMT", "AMZN",
    "ANET", "AON", "AOS", "APA", "APD", "APH", "APO", "APP",
    "APTV", "ARE", "ARES", "ATO", "AVB", "AVGO", "AVY", "AWK",
    "AXON", "AXP", "AZO", "BA", "BAC", "BALL", "BAX", "BBY",
    "BDX", "BEN", "BF-B", "BG", "BIIB", "BKNG", "BKR", "BLDR",
    "BLK", "BMY", "BNY", "BR", "BRK-B", "BRO", "BSX", "BX",
    "BXP", "C", "CAG", "CAH", "CARR", "CASY", "CAT", "CB",
    "CBOE", "CBRE", "CCI", "CCL", "CDNS", "CDW", "CEG", "CF",
    "CFG", "CHD", "CHRW", "CHTR", "CI", "CIEN", "CINF", "CL",
    "CLX", "CMCSA", "CME", "CMG", "CMI", "CMS", "CNC", "CNP",
    "COF", "COHR", "COIN", "COO", "COP", "COR", "COST", "CPAY",
    "CPB", "CPRT", "CPT", "CRH", "CRL", "CRM", "CRWD", "CSCO",
    "CSGP", "CSX", "CTAS", "CTSH", "CTVA", "CVNA", "CVS", "CVX",
    "D", "DAL", "DASH", "DD", "DDOG", "DE", "DECK", "DELL",
    "DG", "DGX", "DHI", "DHR", "DIS", "DLR", "DLTR", "DOC",
    "DOV", "DOW", "DPZ", "DRI", "DTE", "DUK", "DVA", "DVN",
    "DXCM", "EA", "EBAY", "ECL", "ED", "EFX", "EG", "EIX",
    "EL", "ELV", "EME", "EMR", "EOG", "EPAM", "EQIX", "EQR",
    "EQT", "ERIE", "ES", "ESS", "ETN", "ETR", "EVRG", "EW",
    "EXC", "EXE", "EXPD", "EXPE", "EXR", "F", "FANG", "FAST",
    "FCX", "FDS", "FDX", "FE", "FFIV", "FICO", "FIS", "FISV",
    "FITB", "FIX", "FOX", "FOXA", "FRT", "FSLR", "FTNT", "FTV",
    "GD", "GDDY", "GE", "GEHC", "GEN", "GEV", "GILD", "GIS",
    "GL", "GLW", "GM", "GNRC", "GOOG", "GOOGL", "GPC", "GPN",
    "GRMN", "GS", "GWW", "HAL", "HAS", "HBAN", "HCA", "HD",
    "HIG", "HII", "HLT", "HON", "HOOD", "HPE", "HPQ", "HRL",
    "HSIC", "HST", "HSY", "HUBB", "HUM", "HWM", "IBKR", "IBM",
    "ICE", "IDXX", "IEX", "IFF", "INCY", "INTC", "INTU", "INVH",
    "IP", "IQV", "IR", "IRM", "ISRG", "IT", "ITW", "IVZ",
    "J", "JBHT", "JBL", "JCI", "JKHY", "JNJ", "JPM", "KDP",
    "KEY", "KEYS", "KHC", "KIM", "KKR", "KLAC", "KMB", "KMI",
    "KO", "KR", "KVUE", "L", "LDOS", "LEN", "LH", "LHX",
    "LII", "LIN", "LITE", "LLY", "LMT", "LNT", "LOW", "LRCX",
    "LULU", "LUV", "LVS", "LYB", "LYV", "MA", "MAA", "MAR",
    "MAS", "MCD", "MCHP", "MCK", "MCO", "MDLZ", "MDT", "MET",
    "META", "MGM", "MKC", "MLM", "MMM", "MNST", "MO", "MOS",
    "MPC", "MPWR", "MRK", "MRNA", "MRSH", "MS", "MSCI", "MSFT",
    "MSI", "MTB", "MTD", "MU", "NCLH", "NDAQ", "NDSN", "NEE",
    "NEM", "NFLX", "NI", "NKE", "NOC", "NOW", "NRG", "NSC",
    "NTAP", "NTRS", "NUE", "NVDA", "NVR", "NWS", "NWSA", "NXPI",
    "O", "ODFL", "OKE", "OMC", "ON", "ORCL", "ORLY", "OTIS",
    "OXY", "PANW", "PAYX", "PCAR", "PCG", "PEG", "PEP", "PFE",
    "PFG", "PG", "PGR", "PH", "PHM", "PKG", "PLD", "PLTR",
    "PM", "PNC", "PNR", "PNW", "PODD", "POOL", "PPG", "PPL",
    "PRU", "PSA", "PSKY", "PSX", "PTC", "PWR", "PYPL", "Q",
    "QCOM", "RCL", "REG", "REGN", "RF", "RJF", "RL", "RMD",
    "ROK", "ROL", "ROP", "ROST", "RSG", "RTX", "RVTY", "SATS",
    "SBAC", "SBUX", "SCHW", "SHW", "SJM", "SLB", "SMCI", "SNA",
    "SNDK", "SNPS", "SO", "SOLV", "SPG", "SPGI", "SRE", "STE",
    "STLD", "STT", "STX", "STZ", "SW", "SWK", "SWKS", "SYF",
    "SYK", "SYY", "T", "TAP", "TDG", "TDY", "TECH", "TEL",
    "TER", "TFC", "TGT", "TJX", "TKO", "TMO", "TMUS", "TPL",
    "TPR", "TRGP", "TRMB", "TROW", "TRV", "TSCO", "TSLA", "TSN",
    "TT", "TTD", "TTWO", "TXN", "TXT", "TYL", "UAL", "UBER",
    "UDR", "UHS", "ULTA", "UNH", "UNP", "UPS", "URI", "USB",
    "V", "VEEV", "VICI", "VLO", "VLTO", "VMC", "VRSK", "VRSN",
    "VRT", "VRTX", "VST", "VTR", "VTRS", "VZ", "WAB", "WAT",
    "WBD", "WDAY", "WDC", "WEC", "WELL", "WFC", "WM", "WMB",
    "WMT", "WRB", "WSM", "WST", "WTW", "WY", "WYNN", "XEL",
    "XOM", "XYL", "XYZ", "YUM", "ZBH", "ZBRA", "ZTS",
]

NASDAQ100 = [
    "AAPL", "ABNB", "ADBE", "ADI", "ADP", "ADSK", "AEP", "ALNY",
    "AMAT", "AMD", "AMGN", "AMZN", "APP", "ARM", "ASML", "AVGO",
    "AXON", "BKNG", "BKR", "CCEP", "CDNS", "CEG", "CHTR", "CMCSA",
    "COST", "CPRT", "CRWD", "CSCO", "CSGP", "CSX", "CTAS", "CTSH",
    "DASH", "DDOG", "DXCM", "EA", "EXC", "FANG", "FAST", "FER",
    "FTNT", "GEHC", "GILD", "GOOG", "GOOGL", "HON", "IDXX", "INSM",
    "INTC", "INTU", "ISRG", "KDP", "KHC", "KLAC", "LIN", "LRCX",
    "MAR", "MCHP", "MDLZ", "MELI", "META", "MNST", "MPWR", "MRVL",
    "MSFT", "MSTR", "MU", "NFLX", "NVDA", "NXPI", "ODFL", "ORLY",
    "PANW", "PAYX", "PCAR", "PDD", "PEP", "PLTR", "PYPL", "QCOM",
    "REGN", "ROP", "ROST", "SBUX", "SHOP", "SNDK", "SNPS", "STX",
    "TMUS", "TRI", "TSLA", "TTWO", "TXN", "VRSK", "VRTX", "WBD",
    "WDAY", "WDC", "WMT", "XEL", "ZS",
]

# ---------------------------------------------------------------------------
# LOS ETF NO ENTRAN AL EMBUDO
# ---------------------------------------------------------------------------
# Visto en la corrida real del 22 de agosto: en la lista "para revisar a
# mano" aparecieron VOO, VXUS y SCHD. No es un error de datos -- es que un
# ETF NO TIENE capitalizacion bursatil ni crecimiento de utilidades en el
# sentido de una empresa, asi que el embudo los marca como "sin dato" y los
# manda a revisar. Pero revisarlos no lleva a ninguna parte: no hay nada que
# revisar. Son fondos indexados, no candidatas de un metodo de seleccion de
# ACCIONES.
#
# Siguen en TICKERS_USA (la grilla): Cristian los tiene y quiere ver su
# precio todos los dias. Lo que no tiene sentido es evaluarlos con los siete
# filtros del metodo.
ETFS_NO_ANALIZAR = (
    ["VOO", "VTI", "VT", "VXUS", "QQQM", "QQQ", "SCHD", "BND"]   # nucleo de la cartera
    + ["ARKK"]                                            # gestion activa de tecnologia
    + ["URSP"]                                            # apalancado 2x sobre el S&P equiponderado
    + ["VLUE"]                                            # factor value (22-sep-2026)
    # Los siete del 23-sep-2026 (ver el bloque de TICKERS_USA). Metales,
    # bonos largos, dividendos crecientes y los tres factores que acompañan
    # a VLUE. Ninguno tiene capitalizacion ni crecimiento de utilidades.
    + ["GLD", "SLV", "DBC", "TLT", "VIG", "MTUM", "QUAL", "USMV"]
    + ["EWJ"]                                             # pais: Japon (8-oct-2026)
    + ["XMHQ"]                                            # factor calidad, empresas medianas (5-nov-2026)
    + ["IAK", "FSTA", "VSDA", "SELV", "DBEU"]              # los del reporte que faltaban (17-dic-2026)
    # Los 23 del paso 1 de Explorar (incluye ITA y IYT, que antes estaban
    # escritos a mano aca). Se leen de la lista de arriba a proposito: asi
    # agregar un sector nuevo NO obliga a acordarse de excluirlo tambien.
    + [t for _, t in ETFS_SECTOR]
    + [t for _, t in ETFS_INDUSTRIA]
)
# WT NO va en esta lista: es WisdomTree Inc., la empresa que administra los
# ETF, y cotiza como accion normal. Se deja escrito porque es el error facil
# de cometer al leer la lista rapido.
_vistos = set()
ETFS_NO_ANALIZAR = [t for t in ETFS_NO_ANALIZAR
                    if not (t in _vistos or _vistos.add(t))]
del _vistos

# ---------------------------------------------------------------------------
# QUE ES UN ETF, EN UN SOLO LUGAR (23-sep-2026)
# ---------------------------------------------------------------------------
# Al separar la grilla de EE.UU. en dos ambientes (acciones y ETF) hizo falta
# una respuesta a "¿este simbolo es un fondo?". Ya existia, pero escondida:
# ETFS_NO_ANALIZAR es exactamente esa lista -- lo que se excluye del embudo
# se excluye PORQUE es un fondo, no por otra razon.
#
# Se le pone nombre propio en vez de escribir una lista nueva, que es como
# empiezan las listas que se desincronizan. Si algun dia hubiera un simbolo
# que es ETF pero SI entra al embudo (o al reves), habria que separarlas de
# verdad -- hoy no lo hay, y el assert de abajo lo deja escrito.
#
# OJO: `WT` NO esta aca, y esta bien. Es WisdomTree, la GESTORA de ETF, y
# cotiza como accion normal. Es el error facil al leer la lista rapido.
# Los ETF que NO son de sector ni de industria: los amplios, los de renta
# fija, los metales y los de factor. Llevan nombre en español porque el
# ranking de Explorar los muestra igual que a los 23 del paso 1 -- y porque
# "VXUS" no le dice nada a nadie leyendo una lista a las siete de la manana.
#
# Los nombres son lo que el fondo SIGUE, no su nombre comercial: importa
# poder comparar dos filas del ranking, no saber quien lo administra.
ETFS_OTROS = [
    ("S&P 500",                      "VOO"),
    ("Mercado total EE.UU.",         "VTI"),
    ("Mercado mundial",              "VT"),
    ("Internacional (sin EE.UU.)",   "VXUS"),
    ("Japón",                        "EWJ"),
    ("Nasdaq 100 (QQQM)",             "QQQM"),
    ("Nasdaq 100 (QQQ)",              "QQQ"),
    ("S&P 500 equiponderado (2x)",   "URSP"),
    ("Dividendo alto",               "SCHD"),
    ("Dividendo creciente",          "VIG"),
    ("Bonos agregados EE.UU.",       "BND"),
    ("Bonos del Tesoro 20+ años",    "TLT"),
    ("Oro",                          "GLD"),
    ("Plata",                        "SLV"),
    ("Commodities",                  "DBC"),
    ("Innovación disruptiva",        "ARKK"),
    ("Factor value",                 "VLUE"),
    ("Factor momentum",              "MTUM"),
    ("Factor calidad",               "QUAL"),
    ("Factor calidad mid cap",       "XMHQ"),
    ("Factor mínima volatilidad",    "USMV"),
    # Los del reporte que faltaban (17-dic-2026).
    ("Seguros EE.UU.",               "IAK"),
    ("Consumo básico (todo tamaño)", "FSTA"),
    ("Dividendo acelerado",          "VSDA"),
    ("Baja volatilidad (activo)",    "SELV"),
    ("Europa (moneda cubierta)",     "DBEU"),
]

ETFS_USA = sorted(t for t in ETFS_NO_ANALIZAR if t in TICKERS_USA)
ACCIONES_USA = [t for t in TICKERS_USA if t not in set(ETFS_USA)]

# Que los dos ambientes sumen la grilla entera: si alguien agrega un ETF a
# TICKERS_USA y se olvida de ETFS_NO_ANALIZAR, aparece como accion en la
# pestaña equivocada Y el embudo lo manda a "revisar a mano" para nada. Esto
# no lo detecta -- eso no se puede automatizar -- pero al menos garantiza
# que ningun simbolo se pierda ni se cuente dos veces.
assert len(ETFS_USA) + len(ACCIONES_USA) == len(TICKERS_USA), \
    "ETFS_USA + ACCIONES_USA no suman TICKERS_USA"

# Y que los tres grupos CON NOMBRE cubran exactamente esos ETF. Esto si
# detecta el olvido tipico: agregar un ETF a la grilla y a ETFS_NO_ANALIZAR
# pero no ponerle nombre, con lo que desaparece del ranking de Explorar sin
# que nada avise. Importar el modulo ya lo caza.
_ETFS_CON_NOMBRE = [t for _, t in ETFS_SECTOR + ETFS_INDUSTRIA + ETFS_OTROS]
assert sorted(_ETFS_CON_NOMBRE) == ETFS_USA, (
    "Los ETF con nombre no calzan con los de la grilla. "
    "Sin nombre: " + ", ".join(sorted(set(ETFS_USA) - set(_ETFS_CON_NOMBRE))) + ". "
    "Con nombre pero fuera de la grilla: "
    + ", ".join(sorted(set(_ETFS_CON_NOMBRE) - set(ETFS_USA))))
assert len(set(_ETFS_CON_NOMBRE)) == len(_ETFS_CON_NOMBRE), \
    "Un ETF aparece con nombre en dos grupos a la vez"

# El universo real del analisis: los dos indices MAS la grilla (que trae
# cosas que no estan en ningun indice y Cristian igual quiere mirar --
# ASML, TSM, NVO, SHOP, MELI, ARM y las cinco chicas que pidio), MENOS los
# ETF, por lo que dice el comentario de arriba.
UNIVERSO_ANALISIS = sorted(
    (set(SP500) | set(NASDAQ100) | set(TICKERS_USA)) - set(ETFS_NO_ANALIZAR))

# ---------------------------------------------------------------------------
# ACTIVOS SIN FUNDAMENTALES DE EMPRESA (Bitcoin, y lo que se agregue despues)
# ---------------------------------------------------------------------------
# Distinto de ETFS_NO_ANALIZAR de arriba -- ojo con la diferencia:
#
#   ETFS_NO_ANALIZAR   = NO entra al embudo de Explorar. Se ve el precio en
#                         la grilla y nada mas: ni fase de Weinstein, ni
#                         fuerza relativa, ni los siete filtros del metodo.
#   SIN_FUNDAMENTALES  = SI entra al embudo entero -- precio, volumen,
#                         tendencia, fase de Weinstein, fuerza relativa --
#                         pero SOLO salta los tres filtros que necesitan que
#                         el ticker sea una empresa: capitalizacion
#                         bursatil, crecimiento del BPA, crecimiento de
#                         ingresos. Una criptomoneda no tiene nada de eso
#                         (no hay "utilidades" ni "acciones en circulacion"),
#                         asi que exigirselo la sacaria del embudo por un
#                         motivo que no tiene que ver con si es una buena
#                         entrada tecnica o no.
#
# A diferencia de un ETF (que es un fondo, no algo que "elegir" con este
# metodo), Bitcoin SI es candidato de una primera alerta tecnica -- por eso
# entra al embudo completo en vez de quedar excluido como los ETF.
SIN_FUNDAMENTALES = {"BTC-USD"}
