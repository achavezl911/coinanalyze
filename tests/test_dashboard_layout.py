import re
from html.parser import HTMLParser
from pathlib import Path

# El panel puede ser N modulos: la fuente se descubre, no se supone. Ver
# tests/panel_fuentes.py — con UN fichero, FUENTE es byte a byte static/app.js.
from panel_fuentes import FUENTE as PANEL_FUENTE

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "app.css").read_text(encoding="utf-8")
JS = PANEL_FUENTE


class DashboardParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.section_ids = []
        self.section_links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        element_id = values.get("id")
        if element_id:
            self.ids.append(element_id)
        classes = values.get("class", "").split()
        if tag == "section" and element_id and "market-section" in classes:
            self.section_ids.append(element_id)
        if tag == "a" and values.get("href", "").startswith("#"):
            self.section_links.append(values["href"][1:])


def parsed_dashboard():
    parser = DashboardParser()
    parser.feed(HTML)
    return parser


def function_source(name, next_name):
    start = JS.index(f"function {name}")
    end = JS.index(f"function {next_name}", start)
    return JS[start:end]


def test_dashboard_has_unique_ids_and_market_reading_order():
    parsed = parsed_dashboard()
    # ORDEN DE LECTURA DE «MESA DE POSICION», 2026-09-08. Cambio por una tesis, no por gusto:
    # para dias-a-semanas en perpetuos el funding es el GASTO principal -se paga tres veces al
    # dia se mire o no-, asi que va en segundo lugar, delante de la estructura. Y `liquidez`
    # -libro, absorcion de 3 min, coste de ejecucion- baja al final: no se borra, deja de
    # competir por la atencion de quien opera en dias.
    #
    # ESTE TEST NO SE AFLOJA AL ACTUALIZARLO: sigue exigiendo que el orden del DOCUMENTO y el
    # de la NAVEGACION sean identicos, que es lo unico que impide que un enlace lleve a una
    # seccion que no esta donde se cree.
    expected = [
        "mesa",
        "coste",
        "estructura",
        "flujo",
        "derivados",
        "calidad",
        "replay",
        "contexto",
        "liquidez",
    ]
    assert parsed.section_ids == expected
    assert parsed.section_links == expected
    assert len(parsed.ids) == len(set(parsed.ids))


def test_javascript_only_references_existing_literal_ids():
    referenced_ids = set(re.findall(r"\$\('([^']+)'\)", JS))
    # EL ANCLA. Esto es un cuantificador universal sobre el texto del panel, y un universal
    # sobre el conjunto vacio es VERDADERO: con los modulos presentes pero MUDOS, `referenced_ids`
    # sale vacio, `missing` tambien, y el test aprueba sin haber mirado nada. Es el mismo agujero
    # que K90 tapo con su ancla (COLA 119, residuo R2). Aqui el sujeto es «el panel referencia
    # ids», asi que se exige que referencie alguno ANTES de comprobar que existen.
    assert referenced_ids, (
        "el panel descubierto no referencia NINGUN id con $('...'): o esta vacio o el "
        "descubridor no encontro sus modulos. Sin sujeto, este test aprobaria solo."
    )
    missing = referenced_ids - set(parsed_dashboard().ids)
    assert not missing


def test_summary_is_limited_to_four_supporting_indicators():
    summary = function_source("renderSummary", "rowDL")
    assert summary.count("card(") == 4


def test_decision_board_is_dom_safe_and_covers_three_horizons():
    assert 'id="decision-horizons"' in HTML
    decision = function_source("renderDecisionBoard", "refreshOverview")
    assert decision.count("horizonCard({") == 3
    assert ".innerHTML" not in decision
    assert "Confirmar" in JS
    assert "Salir si" in JS


def test_quick_flow_read_is_visible_on_entry_and_dom_safe():
    assert 'id="quick-read-body"' in HTML
    quick = function_source("renderQuickRead", "renderDaily")
    assert "body.replaceChildren()" in quick
    assert ".innerHTML" not in quick
    assert "Qué ocurre · qué significa · qué falta" in HTML
    refresh = JS[JS.index("async function refreshOverview") : JS.index("async function loadSection")]
    assert "renderQuickRead(state.daily)" in refresh


def test_cvd_90_session_read_has_a_full_width_safe_panel():
    assert 'id="market-reading"' in HTML
    assert ".reading-panel { grid-column: span 12; }" in CSS
    reading = function_source("renderMarketReading", "withScale")
    assert "body.replaceChildren()" in reading
    assert ".innerHTML" not in reading
    assert "dashboard.cvd_swing" in JS


def test_external_macro_is_separate_from_internal_percentiles_and_dom_safe():
    assert 'id="external-macro-body"' in HTML
    assert "Régimen macro externo" in HTML
    assert "Percentiles internos" in HTML
    assert ".external-macro-panel { grid-column: span 12; }" in CSS
    render = function_source("renderExternalMacro", "renderMacro")
    assert "body.replaceChildren()" in render
    assert ".innerHTML" not in render
    refresh = JS[JS.index("async function refreshOverview") : JS.index("async function loadSection")]
    # FASE 1 (2026-09-11): el resumen ya no pide `/api/external-macro` suelta; la saca del
    # SOBRE, que es UNA respuesta con UN generated_at. La afirmacion que importa no cambia
    # -que el resumen trae el macro externo-, cambia de DONDE.
    assert "external_macro_context" in refresh
    assert "/api/external-macro?symbol=${q}" not in refresh


def test_price_barriers_have_a_full_width_safe_panel():
    assert 'id="barrier-map"' in HTML
    assert ".barrier-panel { grid-column: span 12; }" in CSS
    barriers = function_source("renderBarriers", "horizonCard")
    assert "body.replaceChildren()" in barriers
    assert ".innerHTML" not in barriers
    assert "dashboard.barriers" in JS


def test_overview_is_light_and_stale_responses_are_rejected():
    refresh = JS[JS.index("async function refreshOverview") : JS.index("async function loadSection")]
    # FASE 1 (2026-09-11): de estas cuatro, `data-confidence` paso al SOBRE y las otras tres
    # siguen sueltas -dashboard/state porque el sobre no trae `scalp_persistence` ni
    # `signal_base_rate`, que el panel pinta; ohlcv y healthz porque no son FOTO-.
    for endpoint in ("dashboard/state", "ohlcv", "healthz"):
        assert endpoint in refresh
    assert "sobreConfianza" in refresh
    # Y las tres del tramo lento: mismo dato, ahora por su clave del sobre.
    for clave in ("trend_matrix", "swing_score", "structure_detail"):
        assert clave in refresh
    assert "scalp/alerts" not in refresh
    # ESTA LINEA DECIA `not in JS` -en TODO el fichero- y era la unica del test que no se
    # limitaba a `refresh`; sus seis hermanas hablan solo del resumen, que es lo que el test
    # se llama a si mismo: que el arranque sea LIGERO. Desde el 2026-09-06 /api/scalp/signals
    # se pinta en la pestaña #replay, que se carga A DEMANDA, asi que el arranque sigue sin
    # pagarla. Se afloja el alcance y se aprieta lo que de verdad importaba: que este en el
    # cargador de la pestaña y NO en el resumen. Eso es mas fuerte que el `not in JS` viejo,
    # que solo sabia decir "no esta en ningun sitio".
    assert "scalp/signals" not in refresh
    loader = JS[JS.index("async function loadSection") : JS.index("function connectStream")]
    assert "scalp/signals" in loader
    # La respuesta vieja se rechaza: antes «solo pinta la ULTIMA pedida» (`!== refreshSeq`), y
    # una vuelta lenta adelantada por otra que tardaba mas dejaba el panel sin pintar (f12b S2).
    # Hoy «no pinta si ya se pinto una MAS NUEVA», y la guarda va antes del primer efecto.
    guarda = refresh.index("requestId < (state.pintadoSeq || 0)) return;")
    assert refresh.index("if (symbol !== state.symbol) return;") < guarda
    assert guarda < refresh.index("state.pintadoSeq = requestId;") < refresh.index("if (context)")


def test_sections_are_hidden_and_loaded_on_demand():
    assert ".market-section[hidden] { display: none; }" in CSS
    navigation = JS[JS.index("function initSectionNav") : JS.index("async function boot")]
    assert "section.hidden = section.id !== id" in navigation
    loader = JS[JS.index("async function loadSection") : JS.index("function connectStream")]
    for section in ("flujo", "liquidez", "estructura", "contexto", "derivados", "calidad", "replay"):
        assert f"id === '{section}'" in loader


def test_funding_is_rendered_in_coinalyze_percentage_points():
    rate = function_source("rate", "dateTime")
    assert "n.toFixed(4)" in rate
    assert "n * 100" not in rate


def test_swing_rendering_does_not_inject_api_html():
    swing = function_source("renderSwing", "renderDailyBars")
    assert ".innerHTML" not in swing
    assert "textContent" in swing


def test_dashboard_removes_fixed_desktop_width_and_has_mobile_layouts():
    assert "min-width: 1180px" not in CSS
    assert "@media (max-width: 900px)" in CSS
    assert "@media (max-width: 700px)" in CSS
    assert "@media (max-width: 430px)" in CSS


def test_delta_matrix_exposes_window_coverage_and_oi_resolution():
    delta = function_source("renderDeltaMatrix", "renderAbsorption")
    assert "<th>Cobertura</th>" in HTML
    # v1.5.0: la matriz prioriza cada pata y su delta/volumen; la cabecera dejo de ser
    # "Spot | Futuros | Diferencia" porque la diferencia ya no encabeza la lectura.
    assert "<th>Horizonte</th><th>Cobertura</th><th>Δ spot</th><th>Δ futuros</th>" in HTML
    assert "<th>Δ/vol spot</th><th>Δ/vol fut</th><th>Cuadrante</th>" in HTML
    assert "ΔOI monedas (5m+)" in HTML
    assert "coverage_status" in delta
    assert "Cobertura 8h:" in JS
    assert ".summary-card .value { overflow-wrap: anywhere" in CSS


def test_el_diferencial_spot_fut_es_columna_de_auditoria_no_direccional():
    """No encabeza la tabla, no lleva color de signo y viene oculta por defecto."""
    delta = function_source("renderDeltaMatrix", "renderAbsorption")
    # La columna existe pero detras de un interruptor explicito.
    assert 'id="show-diff"' in HTML
    assert '<th class="diff-col" hidden>Diferencia</th>' in HTML
    # Se pinta en neutro: nunca recibe signClass, que es lo que la haria direccional.
    assert "diffCell.className = 'neutral diff-col'" in delta
    assert "signClass(r.diff)" not in delta
    # Y se declara que compara mercados de escala distinta.
    assert "escalas distintas" in HTML or "escala distinta" in HTML


def test_la_capa_de_auditoria_declara_su_ventana_y_no_agrega_en_el_navegador():
    """Las cinco rutas del grupo ENCHUFAR se pintan en #replay, y la banda dice el alcance.

    NO anaden superficie de senial -esta medido que no anticipa-: reconstruyen una senial ya
    emitida. Por eso el test vigila dos cosas y no una: que esten enchufadas, y que lo que se
    pinta salga del servidor en vez de calcularse aqui.
    """
    loader = JS[JS.index("async function loadSection") : JS.index("function connectStream")]
    for ruta in ("signals/ledger", "signals/replay", "signals/execution",
                 "signals/visibility", "scalp/signals"):
        assert ruta in loader, ruta
    # /api/signals/outcomes se quedo FUERA del grupo a proposito y sigue fuera.
    assert "signals/outcomes" not in JS

    banda = function_source("bandaAlcance", "agrupaPorObs")
    # El alcance sale de campos del sobre, no de cuentas hechas aqui.
    for campo in ("count", "limit", "truncated", "ventana_maxima_h", "servida_desde"):
        assert campo in banda, campo
    # CERO no es CERO DEFECTOS: la banda distingue "no hay" de "no se pudo pedir".
    assert "NO SE PUDO PEDIR" in banda
    assert "res.ok" in banda

    detalle = function_source("renderAuditoriaDetalle", "renderScalpHistorial")
    # No se promedia ni se elige un libro: se listan todos, uno por fila.
    for prohibido in ("reduce(", "Math.min(", "Math.max(", "/ anexos"):
        assert prohibido not in detalle, prohibido

    assert 'id="auditoria-alcance"' in HTML
    assert 'id="auditoria-body"' in HTML
    assert 'id="scalp-historial-alcance"' in HTML
    assert ".auditoria-panel { grid-column: span 12; }" in CSS


def test_la_mesa_da_precio_y_declara_el_alcance_de_cada_nivel():
    """Los niveles llegan a la tarjeta de decision, y cada uno dice sobre cuantas velas se calculo.

    Medido contra `ohlcv` el 2026-09-07T17:15Z: Asia iba sobre sus 480 velas, Londres sobre sus
    540, y Nueva York sobre 215 de las 540 que dura su ventana. La tarjeta los presentaba igual.
    """
    niveles = function_source("nivelesRows", "precio")
    # llegan por el SNAPSHOT, no por una peticion aparte: comparten `computed_at` con la Mesa.
    assert "state.desk.components && state.desk.components.reference_levels" in JS
    for clave in ("asia", "london", "new_york"):
        assert clave in niveles, clave
    alcance = function_source("alcance", "renderHypothesis")
    # LAS TRES CIFRAS: cuantas hay, cuantas cabian, y cuanto dura la ventana. Sin la tercera,
    # «215 de 216» parece completo y es el 40 % de la sesion.
    for campo in ("velas", "velas_posibles", "duracion_min"):
        assert campo in alcance, campo
    # SON REFERENCIA, NO PREDICCION: ni regla de entrada, ni puntuacion derivada, ni setup nuevo.
    for prohibido in ("if (s.high <", "rompe", "score +=", "señal", "entrada si"):
        assert prohibido not in niveles, prohibido


def test_la_confianza_no_lleva_una_tasa_de_acierto_escrita_a_mano():
    """PAN-1: dos tasas de BTC, de cuatro semanas, se pintaban para cualquier moneda y cualquier dia. Sin una ruta que
    sirva la tasa viva de esa moneda y esa etiqueta, con su n y sus fechas, no hay cifra (tests/js/pan1_direccion)."""
    conf = function_source("confianzaRow", "renderHypothesis")
    assert "CONFIANZA_MEDIDA" not in JS
    for cifra in ("45.1", "48.6", "0.3355", "619", "13717", "23 560", "23560"):
        assert cifra not in conf, cifra
    assert "sin dato" in conf
    # y `baja` no es un peldaño mas: es la ausencia de apuesta.
    assert "SIN dirección" in conf


def test_la_lectura_de_corto_declara_que_es_una_cifra_y_su_complemento():
    """Medido sobre 22 187 filas: long+short = 100 siempre, corr = -1.0000, cero filas con las dos
    altas. «62 L / 38 S» se leia como dos mediciones; es un solo numero dicho dos veces."""
    assert "Sesgo scalp" in JS
    assert "no una segunda lectura" in JS
    assert "}L / ${number(scalp.short_score, 0)}S" not in JS, "vuelve a pintarse como dos lecturas"
