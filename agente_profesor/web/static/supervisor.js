/*
 * ═══════════════════════════════════════════════════════════════════════════
 *  Dashboard del agente supervisor del profesor — Villa Olivar (Nivel 2)
 *  Sistemas Multiagente · Universidad de Jaén · Departamento de Informática
 * ═══════════════════════════════════════════════════════════════════════════
 *
 *  Carga el estado completo desde /supervisor/api/state, se suscribe a
 *  /supervisor/api/stream (SSE) para recibir actualizaciones en vivo,
 *  y permite seleccionar cualquier ejecución pasada del almacén SQLite
 *  desde el selector de la cabecera. Replica los patrones del
 *  supervisor de TicTacToe.
 */

(() => {
    "use strict";

    const VALOR_EN_VIVO = "live";
    const URL_STATE          = "/supervisor/api/state";
    const URL_STREAM         = "/supervisor/api/stream";
    const URL_FINALIZAR      = "/supervisor/api/finalizar";
    const URL_INYECTAR       = "/supervisor/api/inyectar";
    const URL_ESCENARIOS     = "/supervisor/api/escenarios";
    const URL_CATALOGO_N3    = "/supervisor/api/catalogo-escenarios";
    const URL_RECARGAR_CAT   = "/supervisor/api/recargar-catalogos";
    const URL_PROBAR         = "/supervisor/api/probar-escenario";
    const URL_LISTA_EJEC     = "/supervisor/api/ejecuciones";
    const URL_DETALLE_EJEC   = (id) => `/supervisor/api/ejecuciones/${id}`;
    const URL_CSV_VIVO       = (t) => `/supervisor/api/csv/${t}`;
    const URL_CSV_EJEC       = (id, t) => `/supervisor/api/ejecuciones/${id}/csv/${t}`;
    const URL_LISTA_BDS      = "/supervisor/api/bases-de-datos";
    const URL_SELECCIONAR_BD = "/supervisor/api/seleccionar-bd";

    // Reintentos consecutivos de SSE antes de mostrar el banner de
    // desconexión. EventSource reintenta de forma silenciosa cada ~3 s
    // por defecto; con 4 fallos el usuario lleva ya unos 12 s sin
    // datos, momento razonable para alertar sin ser ruidoso.
    const LIMITE_FALLOS_SSE = 4;

    // ── Estado global del cliente ─────────────────────────────────

    const estado = {
        supervisor: { jid: "", modo: "consulta", es_vivo: true },
        grupos: [],
        seguimientos: [],
        resumen: { total: 0, ok: 0, ko: 0,
                   por_estado: {}, por_grupo: {}, por_tipo: {},
                   latencia_total_ms: { mediana: 0, p95: 0, maximo: 0 } },
        examen: { activo: false, total: 0 },
        lotes_colaborativos: [],
        estados_agentes: [],
        log: [],
        timestamp: "",
    };
    let grupoActivo = "";
    // Recuperamos la pestaña activa de la sesión anterior. Si el
    // valor almacenado ya no corresponde a ninguna pestaña conocida
    // (renombrada o eliminada), caemos al defecto "seguimientos".
    const TABS_VALIDAS = new Set(
        ["seguimientos", "estados", "resumen", "log"],
    );
    const CLAVE_PESTANA_LS = "sv-pestana-activa";
    const guardada = localStorage.getItem(CLAVE_PESTANA_LS);
    let pestanaActiva = TABS_VALIDAS.has(guardada)
        ? guardada
        : "seguimientos";
    let fallosConsecutivosSSE = 0;
    let ejecucionSeleccionada = VALOR_EN_VIVO;
    let fuenteSSE = null;
    let supervisorFinalizado = false;
    // Cronómetro de tiempo activo del supervisor. ``uptimeSegundos``
    // se inicializa con el valor que envía el backend en cada snapshot
    // de estado (``uptime_segundos``) y se incrementa localmente cada
    // segundo mientras la conexión siga viva. ``conexionViva`` refleja
    // el estado de la conexión panel ↔ agente: cuando es ``false`` el
    // cronómetro se congela en el último valor conocido para no
    // sugerir que el supervisor sigue sumando tiempo sin responder.
    let uptimeSegundos = null;
    let conexionViva = true;
    // Modo del lanzador (``"consulta"`` o ``"activo"``). Se fija una
    // vez al cargar el primer estado y NO cambia durante la sesión.
    // No usar ``estado.supervisor.modo`` para decisiones que dependan
    // del lanzador, porque ese campo se sobreescribe con el modo
    // grabado en la ejecución cuando el usuario navega a una vista
    // histórica (p. ej. el "Archivo de persistencia" debe ocultarse
    // siempre en activo, incluso al cambiar a una ejecución pasada).
    let modoLanzador = "consulta";

    const TABS = [
        { id: "seguimientos", etiqueta: "Seguimientos" },
        { id: "estados",      etiqueta: "Estados de agentes" },
        { id: "resumen",      etiqueta: "Resumen" },
        { id: "log",          etiqueta: "Registro" },
    ];

    // ── Inicialización ────────────────────────────────────────────

    document.addEventListener("DOMContentLoaded", async () => {
        inicializarTema();
        inicializarReloj();
        inicializarUptime();
        inicializarBotonInyectar();
        inicializarBotonFinalizar();
        inicializarBotonRecargar();
        inicializarSelectorEjecucion();
        inicializarSelectorBd();
        renderizarTabs();

        // Primero cargamos el estado para saber el modo (consulta /
        // activo); de ese flag dependen tanto la lista de ejecuciones
        // (en consulta ocultamos la opción "En vivo") como la
        // segunda fila del header (selector de archivo de
        // persistencia, solo en consulta).
        await cargarEstadoEnVivo();
        // Fijamos el modo del lanzador antes de que cualquier
        // navegación a una ejecución histórica sobrescriba
        // ``estado.supervisor.modo``.
        modoLanzador = estado.supervisor.modo || "consulta";
        if (modoLanzador === "consulta") {
            await cargarListaBds();
        }
        await cargarListaEjecuciones();

        // Si el supervisor está en modo consulta y hay ejecuciones,
        // auto-seleccionamos la más reciente para que el usuario vea
        // datos sin tener que tocar el selector.
        if (modoLanzador === "consulta") {
            const select = document.getElementById("sv-ejecucion-select");
            const primeraHistorica = Array.from(select.options).find(
                (o) => o.value !== VALOR_EN_VIVO,
            );
            if (primeraHistorica) {
                select.value = primeraHistorica.value;
                ejecucionSeleccionada = primeraHistorica.value;
                await cargarEjecucionHistorica(primeraHistorica.value);
            }
        } else {
            conectarSSE();
        }
    });

    // ── Tema diurno/nocturno ─────────────────────────────────────

    function inicializarTema() {
        const guardado = localStorage.getItem("sv-tema") || "dark";
        document.documentElement.setAttribute("data-theme", guardado);
        actualizarIconoTema();

        const boton = document.getElementById("theme-toggle");
        boton.addEventListener("click", () => {
            const actual = document.documentElement.getAttribute("data-theme");
            const nuevo = actual === "dark" ? "light" : "dark";
            document.documentElement.setAttribute("data-theme", nuevo);
            localStorage.setItem("sv-tema", nuevo);
            actualizarIconoTema();
        });
    }

    function actualizarIconoTema() {
        const tema = document.documentElement.getAttribute("data-theme");
        const knob = document.getElementById("theme-toggle-knob");
        knob.textContent = tema === "dark" ? "🌙" : "☀️";
    }

    // ── Reloj de cabecera ────────────────────────────────────────

    function inicializarReloj() {
        const reloj = document.getElementById("sv-clock");
        const tick = () => {
            const ahora = new Date();
            const hh = String(ahora.getHours()).padStart(2, "0");
            const mm = String(ahora.getMinutes()).padStart(2, "0");
            const ss = String(ahora.getSeconds()).padStart(2, "0");
            reloj.textContent = `${hh}:${mm}:${ss}`;
        };
        tick();
        setInterval(tick, 1000);
    }

    // ── Cronómetro de tiempo activo y estado de conexión ─────────
    //
    // En modo activo la cabecera muestra, en lugar del selector de
    // ejecuciones, el tiempo que lleva en marcha el supervisor. El
    // backend envía el valor base en ``uptime_segundos``; aquí se
    // avanza un segundo cada vez, de modo que el cronómetro corra de
    // forma fluida entre snapshots. Si la conexión panel ↔ agente se
    // pierde, el contador se congela y la caja vira a rojo.

    function inicializarUptime() {
        // Tic local del cronómetro: solo avanza si hay un valor base
        // recibido del backend y la conexión sigue viva.
        setInterval(() => {
            if (conexionViva && typeof uptimeSegundos === "number") {
                uptimeSegundos += 1;
                renderizarUptime();
            }
        }, 1000);
        renderizarUptime();
        renderizarEstadoConexion();
    }

    // Repinta el cronómetro en formato HH:MM:SS. Sin un valor base
    // (modo consulta o backend que aún no lo expone) muestra
    // "--:--:--"; en modo consulta, además, el CSS oculta la caja.
    function renderizarUptime() {
        const el = document.getElementById("sv-uptime");
        if (el === null) return;
        if (typeof uptimeSegundos !== "number" || uptimeSegundos < 0) {
            el.textContent = "--:--:--";
            return;
        }
        const horas = Math.floor(uptimeSegundos / 3600);
        const minutos = Math.floor((uptimeSegundos % 3600) / 60);
        const segundos = uptimeSegundos % 60;
        el.textContent =
            String(horas).padStart(2, "0") + ":"
            + String(minutos).padStart(2, "0") + ":"
            + String(segundos).padStart(2, "0");
    }

    // Propaga el estado binario conectado/desconectado al atributo
    // ``data-conexion`` del punto luminoso y de la caja del
    // cronómetro (de él dependen los estilos rojos), y al texto de
    // la etiqueta de conexión de la cabecera.
    function renderizarEstadoConexion() {
        const valor = conexionViva ? "conectado" : "desconectado";
        const texto = document.getElementById("sv-connection-state");
        if (texto !== null) {
            texto.textContent = conexionViva
                ? "Conectado" : "Desconectado";
        }
        const caja = document.getElementById("sv-uptime-box");
        if (caja !== null) {
            caja.dataset.conexion = valor;
        }
        const dot = document.getElementById("sv-online-dot");
        if (dot !== null) {
            dot.dataset.conexion = valor;
        }
    }

    // ── Diálogo "Probar escenario" (§7.5, §8.2, §8.3) ─────────────
    //
    // Al pulsar el botón de la cabecera se abre un modal con dos
    // pestañas: Hitos públicos (siempre visible) y Modo examen (solo
    // si el cargador del supervisor encuentra YAML en `examen/`).
    // Cada pestaña expone los escenarios agrupados por hito; al
    // elegir uno, el formulario adapta el selector de grupos:
    //   - escenario individual → selector simple con un único grupo;
    //   - escenario colaborativo → multi-selector que exige al menos
    //     `grupos_minimos` Centralitas con presencia activa/parcial.

    // Cache del último catálogo cargado y de la pestaña activa del
    // diálogo. Se rellenan en `cargarCatalogoEscenarios` y se reusan
    // entre aperturas; el botón "Recargar catálogos" fuerza el fetch.
    let catalogoCache = null;
    let pestanaProbarActiva = "publicos";
    let escenarioSeleccionado = null;

    async function cargarCatalogoEscenarios({ forzar = false } = {}) {
        if (catalogoCache !== null && !forzar) return catalogoCache;
        try {
            const resp = await fetch(URL_CATALOGO_N3);
            catalogoCache = await resp.json();
        } catch (err) {
            console.error("Fallo al cargar el catálogo:", err);
            catalogoCache = {
                publicos: { total: 0, por_hito: {} },
                examen: { total: 0, por_hito: {} },
                modo_examen_activo: false,
                grupos_publicos_inyectables: 0,
            };
        }
        return catalogoCache;
    }

    function abrirDialogoProbar() {
        const overlay = document.getElementById("inyectar-overlay");
        document.getElementById("inyectar-mensaje").textContent = "";
        overlay.classList.remove("hidden");
    }

    function cerrarDialogoProbar() {
        document.getElementById("inyectar-overlay")
            .classList.add("hidden");
        escenarioSeleccionado = null;
    }

    // Renderiza el cuerpo del diálogo según la pestaña activa.
    // El cuerpo se compone de tres secciones: (a) lista de hitos del
    // catálogo elegido; (b) detalle del escenario seleccionado; (c)
    // selector de grupos + botón "Lanzar". La sección (b) y (c) solo
    // aparecen cuando hay escenario seleccionado.
    function renderizarDialogoProbar() {
        const tabPublicos = document.getElementById("probar-tab-publicos");
        const tabExamen   = document.getElementById("probar-tab-examen");
        const cuerpo      = document.getElementById("probar-cuerpo");

        const examenDisponible =
            (catalogoCache && catalogoCache.modo_examen_activo) === true;
        tabExamen.classList.toggle("hidden", !examenDisponible);
        if (!examenDisponible && pestanaProbarActiva === "examen") {
            pestanaProbarActiva = "publicos";
        }
        tabPublicos.classList.toggle(
            "active", pestanaProbarActiva === "publicos",
        );
        tabExamen.classList.toggle(
            "active", pestanaProbarActiva === "examen",
        );

        const seccion = catalogoCache
            ? catalogoCache[pestanaProbarActiva]
            : { total: 0, por_hito: {} };
        cuerpo.innerHTML = "";
        cuerpo.appendChild(renderizarListaHitos(seccion));
        if (escenarioSeleccionado) {
            cuerpo.appendChild(
                renderizarDetalleEscenario(escenarioSeleccionado),
            );
            cuerpo.appendChild(
                renderizarSelectorGrupos(escenarioSeleccionado),
            );
        }
    }

    function renderizarListaHitos(seccion) {
        const cont = document.createElement("div");
        cont.className = "sv-probar-hitos";
        if (!seccion || seccion.total === 0) {
            cont.innerHTML = `
                <p class="sv-probar-vacio">
                    No hay escenarios cargados en este catálogo.
                </p>
            `;
            return cont;
        }
        for (const [hito, escenarios] of Object.entries(seccion.por_hito)) {
            const grupoHito = document.createElement("div");
            grupoHito.className = "sv-probar-hito-grupo";
            grupoHito.innerHTML = `<h4>${escaparHTML(hito)}</h4>`;
            const lista = document.createElement("ul");
            lista.className = "sv-probar-lista-escenarios";
            for (const esc of escenarios) {
                const li = document.createElement("li");
                if (
                    escenarioSeleccionado
                    && escenarioSeleccionado.id === esc.id
                ) {
                    li.classList.add("active");
                }
                const marcaColab = esc.es_colaborativo
                    ? ` <span class="sv-pill warn">colab.×${esc.grupos_minimos}</span>`
                    : "";
                li.innerHTML = `
                    <button type="button" class="sv-probar-escenario-btn"
                            data-escenario-id="${escaparHTML(esc.id)}">
                        <span class="sv-probar-escenario-id">
                            ${escaparHTML(esc.id)}
                        </span>${marcaColab}
                        <span class="sv-probar-escenario-alerta">
                            ${escaparHTML(esc.alerta_texto || "—")}
                        </span>
                    </button>
                `;
                li.querySelector("button")
                    .addEventListener("click", () => {
                        escenarioSeleccionado = esc;
                        renderizarDialogoProbar();
                    });
                lista.appendChild(li);
            }
            grupoHito.appendChild(lista);
            cont.appendChild(grupoHito);
        }
        return cont;
    }

    function renderizarDetalleEscenario(escenario) {
        const cont = document.createElement("div");
        cont.className = "sv-probar-detalle";
        const modalidad = escenario.es_colaborativo
            ? `Colaborativa (≥ ${escenario.grupos_minimos} grupos)`
            : "Individual";
        cont.innerHTML = `
            <h4>${escaparHTML(escenario.id)}</h4>
            <p class="sv-probar-detalle-desc">
                ${escaparHTML(escenario.descripcion || "—")}
            </p>
            <dl class="sv-probar-detalle-meta">
                <dt>Hito</dt><dd>${escaparHTML(escenario.hito_evaluado)}</dd>
                <dt>Modalidad</dt><dd>${escaparHTML(modalidad)}</dd>
                <dt>Procedencia</dt><dd>${escaparHTML(
                    escenario.procedencia,
                )}</dd>
                <dt>Estados aceptables</dt><dd>${escaparHTML(
                    (escenario.estados_finales_aceptables || []).join(", ")
                    || "—",
                )}</dd>
                <dt>Roles requeridos</dt><dd>${escaparHTML(
                    (escenario.roles_requeridos || []).join(", ") || "—",
                )}</dd>
            </dl>
        `;
        return cont;
    }

    function renderizarSelectorGrupos(escenario) {
        const cont = document.createElement("div");
        cont.className = "sv-probar-selector-grupos";

        const inyectables = estado.grupos.filter(
            (g) => g.inyectable !== false,
        );
        const cumpleMinimos = (
            !escenario.es_colaborativo
            || inyectables.length >= escenario.grupos_minimos
        );

        if (escenario.es_colaborativo) {
            cont.innerHTML = `
                <p class="sv-probar-instruccion">
                    Selecciona al menos ${escenario.grupos_minimos}
                    grupos con Centralita activa o parcial.
                </p>
                <div class="sv-probar-checkboxes"
                     id="probar-checkboxes"></div>
            `;
            const checkboxes = cont.querySelector("#probar-checkboxes");
            for (const grupo of estado.grupos) {
                const inyectable = grupo.inyectable !== false;
                const id = `probar-grupo-${escaparHTML(grupo.id)}`;
                const fila = document.createElement("label");
                fila.className = "sv-probar-checkbox-fila";
                if (!inyectable) {
                    fila.classList.add("disabled");
                }
                fila.innerHTML = `
                    <input type="checkbox" id="${id}"
                           value="${escaparHTML(grupo.id)}"
                           ${inyectable ? "" : "disabled"}/>
                    <span>${escaparHTML(
                        grupo.nombre || grupo.id,
                    )}</span>
                    ${inyectable ? "" : "<em>(Centralita caída)</em>"}
                `;
                checkboxes.appendChild(fila);
            }
        } else {
            cont.innerHTML = `
                <label for="probar-grupo">Grupo destino</label>
                <select id="probar-grupo"></select>
            `;
            const select = cont.querySelector("#probar-grupo");
            for (const grupo of estado.grupos) {
                const inyectable = grupo.inyectable !== false;
                const opt = document.createElement("option");
                opt.value = grupo.id;
                opt.disabled = !inyectable;
                opt.textContent = inyectable
                    ? (grupo.nombre || grupo.id)
                    : `${grupo.nombre || grupo.id} (Centralita caída)`;
                select.appendChild(opt);
            }
        }

        const aviso = !cumpleMinimos
            ? `<p class="sv-probar-aviso">
                    Solo hay ${inyectables.length} grupos inyectables; este
                    escenario requiere al menos ${escenario.grupos_minimos}.
               </p>`
            : "";

        const acciones = document.createElement("div");
        acciones.className = "sv-form-actions";
        acciones.innerHTML = `
            ${aviso}
            <button type="button" class="sv-btn-secundario"
                    id="probar-cancelar">Cancelar</button>
            <button type="button" class="sv-inyectar-btn"
                    id="probar-lanzar"
                    ${cumpleMinimos ? "" : "disabled"}>
                Lanzar
            </button>
        `;
        cont.appendChild(acciones);

        cont.querySelector("#probar-cancelar")
            .addEventListener("click", cerrarDialogoProbar);
        const botonLanzar = cont.querySelector("#probar-lanzar");
        if (cumpleMinimos) {
            botonLanzar.addEventListener("click", lanzarEscenario);
        }
        return cont;
    }

    async function lanzarEscenario() {
        if (!escenarioSeleccionado) return;
        const mensajeEl = document.getElementById("inyectar-mensaje");
        const botonLanzar = document.getElementById("probar-lanzar");

        let gruposDestino;
        if (escenarioSeleccionado.es_colaborativo) {
            gruposDestino = Array.from(
                document.querySelectorAll(
                    "#probar-checkboxes input:checked",
                ),
            ).map((c) => c.value);
        } else {
            gruposDestino = [
                document.getElementById("probar-grupo").value,
            ];
        }

        if (gruposDestino.length === 0) {
            mensajeEl.textContent = "Selecciona al menos un grupo.";
            mensajeEl.dataset.tono = "ko";
            return;
        }

        botonLanzar.disabled = true;
        botonLanzar.textContent = "Lanzando…";
        mensajeEl.textContent = "";

        try {
            const resp = await fetch(URL_PROBAR, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                },
                body: JSON.stringify({
                    escenario_id: escenarioSeleccionado.id,
                    grupos: gruposDestino,
                }),
            });
            const datos = await resp.json().catch(() => ({}));
            if (resp.ok) {
                mensajeEl.textContent =
                    `Escenario lanzado: ${datos.escenario_id} → `
                    + `${datos.grupos.join(", ")}`;
                mensajeEl.dataset.tono = "ok";
                setTimeout(cerrarDialogoProbar, 1100);
            } else {
                mensajeEl.textContent =
                    "Error: " + (datos.error || resp.statusText);
                mensajeEl.dataset.tono = "ko";
            }
        } catch (err) {
            console.error("Fallo al lanzar:", err);
            mensajeEl.textContent = "Fallo de red al lanzar el escenario.";
            mensajeEl.dataset.tono = "ko";
        } finally {
            botonLanzar.disabled = false;
            botonLanzar.textContent = "Lanzar";
        }
    }

    async function recargarCatalogos() {
        const mensajeEl = document.getElementById("inyectar-mensaje");
        mensajeEl.textContent = "Recargando…";
        try {
            const resp = await fetch(URL_RECARGAR_CAT, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                },
                body: "{}",
            });
            const datos = await resp.json().catch(() => ({}));
            if (resp.ok) {
                catalogoCache = datos;
                escenarioSeleccionado = null;
                renderizarDialogoProbar();
                mensajeEl.textContent =
                    `Recarga correcta: ${datos.publicos.total} `
                    + `públicos, ${datos.examen.total} de examen.`;
                mensajeEl.dataset.tono = "ok";
            } else {
                mensajeEl.textContent =
                    "Error: " + (datos.error || resp.statusText);
                mensajeEl.dataset.tono = "ko";
            }
        } catch (err) {
            mensajeEl.textContent = "Fallo de red al recargar.";
            mensajeEl.dataset.tono = "ko";
        }
    }

    function inicializarBotonInyectar() {
        const boton = document.getElementById("sv-inyectar");
        if (boton === null) return;

        boton.addEventListener("click", async () => {
            if (modoLanzador !== "activo") {
                alert(
                    "El supervisor está en modo consulta. Para "
                    + "lanzar escenarios arráncalo con --modo activo.",
                );
                return;
            }
            if (estado.grupos.length === 0) {
                alert("No hay grupos descubiertos por el supervisor.");
                return;
            }
            await cargarCatalogoEscenarios();
            renderizarDialogoProbar();
            abrirDialogoProbar();
        });

        document.getElementById("inyectar-cerrar")
            .addEventListener("click", cerrarDialogoProbar);
        document.getElementById("inyectar-overlay")
            .addEventListener("click", (ev) => {
                if (ev.target.id === "inyectar-overlay") {
                    cerrarDialogoProbar();
                }
            });
        document.getElementById("probar-recargar")
            .addEventListener("click", recargarCatalogos);
        for (const tab of document.querySelectorAll(".sv-probar-tab")) {
            tab.addEventListener("click", () => {
                pestanaProbarActiva = tab.dataset.pestana;
                renderizarDialogoProbar();
            });
        }
    }

    // ── Botón Finalizar ───────────────────────────────────────────

    function inicializarBotonFinalizar() {
        const boton = document.getElementById("sv-finalizar");
        boton.addEventListener("click", async () => {
            if (supervisorFinalizado) return;

            const confirmar = confirm(
                "¿Finalizar el supervisor? Se cerrará el servidor "
                + "y el panel dejará de actualizarse."
            );
            if (!confirmar) return;

            boton.disabled = true;
            boton.textContent = "Finalizando…";

            let carpetaCsv = "";
            try {
                const respuesta = await fetch(URL_FINALIZAR, {
                    method: "POST",
                    headers: { "X-Requested-With": "XMLHttpRequest" },
                });
                const datos = await respuesta.json().catch(() => ({}));
                if (datos.csv_exportados) {
                    carpetaCsv = datos.csv_carpeta || "";
                }
            } catch (err) {
                console.error("Fallo al finalizar:", err);
            }

            // El servidor activa el evento de parada en ~300 ms.
            // Cerramos nosotros la suscripción SSE para no provocar
            // reintentos automáticos de EventSource.
            cerrarSSE();
            mostrarOverlayFinalizado(carpetaCsv);
        });
    }

    function mostrarOverlayFinalizado(carpetaCsv) {
        supervisorFinalizado = true;
        const overlay = document.getElementById("sv-fin-overlay");
        overlay.classList.remove("hidden");
        document.getElementById("sv-online-dot").style.background
            = "var(--ko)";

        // El supervisor ya no está vivo: congelamos el cronómetro de
        // tiempo activo y marcamos la conexión como caída para que la
        // cabecera lo refleje (caja roja, etiqueta "Desconectado").
        conexionViva = false;
        renderizarEstadoConexion();

        // Si el servidor ha guardado los CSV automáticos, mostramos
        // la ruta al usuario para que sepa dónde encontrarlos sin
        // tener que ir al terminal.
        const aviso = document.getElementById("sv-fin-csv");
        if (aviso) {
            if (carpetaCsv) {
                aviso.classList.remove("hidden");
                aviso.querySelector(".sv-fin-csv-ruta").textContent
                    = carpetaCsv;
            } else {
                aviso.classList.add("hidden");
            }
        }
    }

    // ── Selector de ejecuciones ──────────────────────────────────

    function inicializarSelectorEjecucion() {
        const select = document.getElementById("sv-ejecucion-select");
        select.addEventListener("change", async (evento) => {
            const valor = evento.target.value;
            ejecucionSeleccionada = valor;
            if (valor === VALOR_EN_VIVO) {
                await cargarEstadoEnVivo();
                conectarSSE();
            } else {
                cerrarSSE();
                await cargarEjecucionHistorica(valor);
            }
        });
    }

    async function cargarListaEjecuciones() {
        try {
            const respuesta = await fetch(URL_LISTA_EJEC);
            const datos = await respuesta.json();
            const select = document.getElementById("sv-ejecucion-select");

            select.innerHTML = "";
            // La opción "En vivo" solo tiene sentido si el lanzador
            // está en modo activo (hay un supervisor emitiendo). En
            // consulta solo se navegan ejecuciones históricas, así
            // que la omitimos. Atamos la decisión al modo del
            // lanzador (no a ``estado.supervisor.es_vivo``) para
            // que la opción no desaparezca al navegar a una vista
            // histórica desde el modo activo.
            if (modoLanzador === "activo") {
                const opLive = document.createElement("option");
                opLive.value = VALOR_EN_VIVO;
                opLive.textContent = "En vivo";
                select.appendChild(opLive);
            }

            for (const ejec of (datos.ejecuciones || [])) {
                const op = document.createElement("option");
                op.value = String(ejec.id);
                op.textContent = ejec.etiqueta
                    || `#${ejec.id} · ${ejec.modo}`;
                select.appendChild(op);
            }
        } catch (err) {
            console.error("Fallo al cargar ejecuciones:", err);
        }
    }

    function inicializarSelectorBd() {
        const select = document.getElementById("sv-bd-select");
        if (!select) return;
        select.addEventListener("change", async (evento) => {
            const nombre = evento.target.value;
            await seleccionarBd(nombre);
        });
    }

    async function cargarListaBds() {
        const select = document.getElementById("sv-bd-select");
        const mensaje = document.getElementById("sv-bd-mensaje");
        if (!select) return;
        try {
            const respuesta = await fetch(URL_LISTA_BDS);
            const datos = await respuesta.json();
            const bases = datos.bases_de_datos || [];

            select.innerHTML = "";
            if (bases.length === 0) {
                const op = document.createElement("option");
                op.value = "";
                op.textContent = "(no hay ficheros .db disponibles)";
                op.disabled = true;
                op.selected = true;
                select.appendChild(op);
                if (mensaje) {
                    mensaje.textContent =
                        `Carpeta vacía: ${datos.carpeta || "data/"}`;
                    mensaje.className = "sv-bd-mensaje error";
                }
                return;
            }
            for (const bd of bases) {
                const op = document.createElement("option");
                op.value = bd.nombre;
                op.textContent = bd.activa
                    ? `${bd.nombre} (activo)`
                    : bd.nombre;
                if (bd.activa) op.selected = true;
                select.appendChild(op);
            }
            if (mensaje) {
                mensaje.textContent = "";
                mensaje.className = "sv-bd-mensaje";
            }
        } catch (err) {
            console.error("Fallo al cargar lista de BDs:", err);
            if (mensaje) {
                mensaje.textContent = "No se pudo cargar la lista";
                mensaje.className = "sv-bd-mensaje error";
            }
        }
    }

    async function seleccionarBd(nombre) {
        const mensaje = document.getElementById("sv-bd-mensaje");
        if (!nombre) return;
        try {
            const respuesta = await fetch(URL_SELECCIONAR_BD, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ nombre }),
            });
            if (!respuesta.ok) {
                const cuerpo = await respuesta.json().catch(() => ({}));
                if (mensaje) {
                    mensaje.textContent =
                        cuerpo.error || `Error ${respuesta.status}`;
                    mensaje.className = "sv-bd-mensaje error";
                }
                return;
            }
            // Tras cambiar de almacén, repoblamos la lista de
            // ejecuciones desde el endpoint (la respuesta del POST
            // también las trae, pero rehacemos la lista para reusar
            // el render existente). Auto-seleccionamos la más
            // reciente y cargamos su detalle, replicando el flujo
            // que ya hace el inicio en modo consulta.
            await cargarListaEjecuciones();
            const selectEjec = document.getElementById(
                "sv-ejecucion-select",
            );
            const primera = Array.from(selectEjec.options).find(
                (o) => o.value !== VALOR_EN_VIVO && o.value !== "",
            );
            if (primera) {
                selectEjec.value = primera.value;
                ejecucionSeleccionada = primera.value;
                await cargarEjecucionHistorica(primera.value);
            }
            if (mensaje) {
                mensaje.textContent = `Cargado ${nombre}`;
                mensaje.className = "sv-bd-mensaje ok";
            }
            // Refrescamos la lista de BDs para que la nueva activa
            // aparezca con el sufijo "(activo)".
            await cargarListaBds();
        } catch (err) {
            console.error("Fallo al seleccionar BD:", err);
            if (mensaje) {
                mensaje.textContent = "Error al cambiar de archivo";
                mensaje.className = "sv-bd-mensaje error";
            }
        }
    }

    // ── Carga de estado ──────────────────────────────────────────

    async function cargarEstadoEnVivo() {
        try {
            const respuesta = await fetch(URL_STATE);
            const datos = await respuesta.json();
            actualizarEstado(datos);
        } catch (err) {
            console.error("Fallo al cargar estado en vivo:", err);
        }
    }

    async function cargarEjecucionHistorica(idEjec) {
        try {
            const respuesta = await fetch(URL_DETALLE_EJEC(idEjec));
            if (!respuesta.ok) {
                console.warn("Ejecución no disponible:", idEjec);
                return;
            }
            const datos = await respuesta.json();
            actualizarEstado(datos);
        } catch (err) {
            console.error("Fallo al cargar ejecución:", err);
        }
    }

    // ── Suscripción SSE para actualizaciones en vivo ────────────

    function conectarSSE() {
        cerrarSSE();
        if (supervisorFinalizado) return;
        // En modo consulta no hay un agente vivo que vaya a publicar
        // eventos; abrir el SSE solo añade ruido (reintentos
        // silenciosos del navegador, banner de desconexión espurio
        // ante cualquier corte de red trivial). El selector ya
        // distingue ejecuciones históricas de "En vivo".
        if (modoLanzador !== "activo") return;

        fuenteSSE = new EventSource(URL_STREAM);

        fuenteSSE.addEventListener("state", (evento) => {
            try {
                actualizarEstado(JSON.parse(evento.data));
            } catch (err) {
                console.error("Fallo al procesar SSE state:", err);
            }
        });

        fuenteSSE.addEventListener("seguimiento", (evento) => {
            try {
                aplicarActualizacionSeguimiento(JSON.parse(evento.data));
            } catch (err) {
                console.error("Fallo al procesar SSE seguimiento:", err);
            }
        });

        fuenteSSE.addEventListener("log", (evento) => {
            try {
                const datos = JSON.parse(evento.data);
                estado.log.unshift(datos);
                if (pestanaActiva === "log") renderizarPanel();
            } catch (err) {
                console.error("Fallo al procesar SSE log:", err);
            }
        });

        fuenteSSE.addEventListener("estado_agente", (evento) => {
            try {
                aplicarActualizacionEstadoAgente(JSON.parse(evento.data));
            } catch (err) {
                console.error("Fallo al procesar SSE estado_agente:", err);
            }
        });

        fuenteSSE.addEventListener("cierre", () => {
            cerrarSSE();
            mostrarOverlayFinalizado();
        });

        // EventSource emite 'open' cuando la conexión queda
        // establecida (también tras un reintento). Reseteamos el
        // contador y ocultamos el banner si estaba visible.
        fuenteSSE.addEventListener("open", () => {
            fallosConsecutivosSSE = 0;
            ocultarBannerDesconexion();
            actualizarIndicadorConexion("ok");
        });

        fuenteSSE.onerror = () => {
            // Si el usuario finalizó el supervisor o el panel está en
            // modo consulta, los reintentos de EventSource no son una
            // anomalía: no mostramos el banner para no confundir.
            if (supervisorFinalizado || modoLanzador !== "activo") {
                return;
            }
            fallosConsecutivosSSE += 1;
            actualizarIndicadorConexion("warn");
            if (fallosConsecutivosSSE >= LIMITE_FALLOS_SSE) {
                mostrarBannerDesconexion();
            }
        };
    }

    // Actualiza el indicador de conexión de la cabecera en una sola
    // operación: color, ``title`` y ``aria-label`` del punto, y
    // —vía ``conexionViva``— la etiqueta textual y la caja del
    // cronómetro. Centralizar evita que el color y el texto se
    // desincronicen y permite a los lectores de pantalla anunciar
    // el estado de la conexión.
    function actualizarIndicadorConexion(estadoConexion) {
        // Estado binario: solo ``"ok"`` cuenta como conexión viva.
        // Cualquier otro valor congela el cronómetro y enrojece la
        // cabecera, igual que el supervisor en vivo de TicTacToe.
        conexionViva = (estadoConexion === "ok");
        renderizarEstadoConexion();

        const dot = document.getElementById("sv-online-dot");
        if (dot === null) return;
        const config = {
            ok: {
                color: "var(--ok)",
                texto:
                    "Conexión en tiempo real activa. El panel "
                    + "recibe eventos del supervisor según ocurren.",
            },
            warn: {
                color: "var(--ko)",
                texto:
                    "Conexión con el supervisor perdida. El "
                    + "navegador está intentando reconectar; el "
                    + "cronómetro de tiempo activo está congelado.",
            },
        };
        const elegido = config[estadoConexion] || config.warn;
        dot.style.background = elegido.color;
        dot.style.boxShadow = `0 0 6px ${elegido.color}`;
        dot.setAttribute("title", elegido.texto);
        dot.setAttribute("aria-label", elegido.texto);
    }

    function mostrarBannerDesconexion() {
        // Defensa en profundidad: en modo consulta no hay un canal SSE
        // que pueda perderse, así que el banner no tiene sentido. Si
        // algún flujo llegara aquí por descuido, lo bloqueamos en el
        // punto de salida en lugar de fiarnos solo del guard en
        // onerror.
        if (modoLanzador !== "activo") return;
        const banner = document.getElementById("sv-banner-desconexion");
        if (banner) banner.classList.remove("hidden");
    }

    function ocultarBannerDesconexion() {
        const banner = document.getElementById("sv-banner-desconexion");
        if (banner) banner.classList.add("hidden");
    }

    function inicializarBotonRecargar() {
        const boton = document.getElementById("sv-banner-recargar");
        if (boton === null) return;
        boton.addEventListener("click", () => {
            window.location.reload();
        });
    }

    function cerrarSSE() {
        if (fuenteSSE) {
            fuenteSSE.close();
            fuenteSSE = null;
        }
    }

    // ── Actualización del estado y re-render ────────────────────

    function actualizarEstado(datos) {
        // Descartamos snapshots más antiguos que el ya aplicado: en
        // el arranque, el fetch inicial y el primer evento SSE compiten
        // y, sin esta guarda, un fetch lento podría pisar un evento SSE
        // posterior. La marca `_actualizado_en` es ISO 8601 con
        // microsegundos, generada por el handler en cada construcción
        // del estado.
        if (estado._actualizado_en && datos._actualizado_en
                && datos._actualizado_en < estado._actualizado_en) {
            return;
        }
        Object.assign(estado, datos);
        // El backend incluye el cronómetro de tiempo activo en cada
        // snapshot completo de estado. Lo sincronizamos para corregir
        // la posible deriva del tic local frente al reloj del agente.
        if (typeof estado.uptime_segundos === "number") {
            uptimeSegundos = estado.uptime_segundos;
            renderizarUptime();
        }
        if (!grupoActivo && estado.grupos.length > 0) {
            grupoActivo = estado.grupos[0].id;
        }
        renderizarTodo();
    }

    function aplicarActualizacionSeguimiento(seguimiento) {
        const idx = estado.seguimientos.findIndex(
            (s) => s.id_emergencia === seguimiento.id_emergencia,
        );
        if (idx >= 0) {
            estado.seguimientos[idx] = seguimiento;
        } else {
            estado.seguimientos.unshift(seguimiento);
        }
        renderizarTodo();
    }

    function aplicarActualizacionEstadoAgente(entrada) {
        // Reemplaza la entrada existente para (grupo, rol) o la añade
        // si es la primera vez que se observa esa combinación.
        const idx = estado.estados_agentes.findIndex(
            (e) => e.grupo === entrada.grupo && e.rol === entrada.rol,
        );
        if (idx >= 0) {
            estado.estados_agentes[idx] = entrada;
        } else {
            estado.estados_agentes.push(entrada);
        }
        if (pestanaActiva === "estados") renderizarPanel();
    }

    function renderizarTodo() {
        renderizarHeaderInfo();
        renderizarSidebar();
        renderizarStats();
        renderizarPanel();
    }

    // ── Cabecera ─────────────────────────────────────────────────

    function renderizarHeaderInfo() {
        document.getElementById("sv-supervisor-jid").textContent
            = estado.supervisor.jid || "profesor_emergencias@—";
        document.getElementById("sv-modo").textContent
            = estado.supervisor.modo || "consulta";

        // Localización del registro REST en exploración. Solo se
        // muestra en modo activo: en consulta `estado.supervisor.registro`
        // llega como `null` porque el panel no contacta con ningún
        // registro. Tener el perfil y la URL a la vista evita confundir
        // los perfiles 'docker' y 'servidor' de config/config.yaml.
        const registroPill = document.getElementById("sv-registro");
        if (registroPill) {
            const registro = estado.supervisor.registro;
            if (registro && registro.url_base) {
                registroPill.textContent =
                    `📡 ${registro.perfil} · ${registro.url_base}`;
                registroPill.title =
                    "Registro REST que el supervisor está explorando\n"
                    + `Perfil: ${registro.perfil}\n`
                    + `URL: ${registro.url_base}\n`
                    + `Proyecto: ${registro.proyecto}`;
                registroPill.hidden = false;
            } else if (registro) {
                // Perfil mal configurado: el supervisor no resolvió
                // ninguna URL para él. Se avisa en la propia cabecera.
                registroPill.textContent =
                    `📡 ${registro.perfil} · perfil no encontrado`;
                registroPill.title =
                    `El perfil '${registro.perfil}' no está definido `
                    + "en perfiles_registro de config/config.yaml.";
                registroPill.hidden = false;
            } else {
                registroPill.hidden = true;
            }
        }

        const stats = `${estado.grupos.length} grupos · `
            + `${estado.seguimientos.length} seguimientos`;
        document.getElementById("sv-global-stats").textContent = stats;

        // El botón "Probar escenario" solo tiene sentido cuando hay
        // un supervisor vivo que pueda inyectar el incidente. En modo
        // consulta (lectura de un .db cerrado) lo escondemos para
        // evitar que el usuario lo pulse y reciba un 409.
        const botonInyectar = document.getElementById("sv-inyectar");
        if (botonInyectar) {
            botonInyectar.hidden = modoLanzador !== "activo";
        }

        // La segunda fila del header (selector de archivo de
        // persistencia) se rige por el modo del lanzador, no por
        // ``estado.supervisor.es_vivo``: en modo activo, navegar a
        // una ejecución histórica pone ``es_vivo=false`` en el
        // estado pero el lanzador sigue en activo y la BD activa la
        // controla el agente, así que el selector debe quedar
        // oculto siempre.
        const filaBd = document.getElementById("sv-header-row-bd");
        if (filaBd) {
            filaBd.classList.toggle(
                "hidden", modoLanzador !== "consulta",
            );
        }

        // Banner informativo de catálogos cargados. Aparece bajo la
        // cabecera siempre que el cargador del supervisor haya leído
        // al menos un escenario, ya sea público o de examen. El texto
        // se adapta a lo que hay:
        //
        //   - Solo públicos          → "N escenarios públicos cargados"
        //   - Públicos + examen      → "Modo examen activo — N públicos
        //                              + M de examen (N+M en total)"
        //
        // Si el cargador no expone nada (modo consulta o catálogos
        // vacíos), el banner se oculta para no añadir ruido.
        const banner = document.getElementById("sv-banner-examen");
        if (banner) {
            const examen = estado.examen
                || { activo: false, total: 0, publicos: 0 };
            const totalExamen = examen.total || 0;
            const totalPublicos = examen.publicos || 0;
            const hayCatalogo = examen.activo || totalPublicos > 0;
            if (hayCatalogo) {
                banner.classList.remove("hidden");
                // Distintivo visual del modo examen activo: la clase
                // ``modo-examen`` permite al CSS marcar el banner con
                // énfasis (color, peso) cuando hay escenarios de
                // examen, sin tocar el banner cuando sólo hay
                // públicos.
                banner.classList.toggle("modo-examen", examen.activo);
                const totalGlobal = totalExamen + totalPublicos;
                const textoBanner = examen.activo
                    ? `Modo examen activo — ${totalPublicos} `
                        + `público${totalPublicos === 1 ? "" : "s"} + `
                        + `${totalExamen} de examen `
                        + `(${totalGlobal} en total)`
                    : `${totalPublicos} escenario`
                        + `${totalPublicos === 1 ? "" : "s"} público`
                        + `${totalPublicos === 1 ? "" : "s"} cargado`
                        + `${totalPublicos === 1 ? "" : "s"}`;
                document.getElementById("sv-banner-examen-texto")
                    .textContent = textoBanner;
            } else {
                banner.classList.add("hidden");
                banner.classList.remove("modo-examen");
            }
        }

        // El dot se vuelve gris en vista histórica para que el
        // usuario sepa que no hay flujo en vivo.
        const dot = document.getElementById("sv-online-dot");
        if (dot && !supervisorFinalizado) {
            const enVivo = ejecucionSeleccionada === VALOR_EN_VIVO
                && estado.supervisor.es_vivo;
            dot.style.background = enVivo ? "var(--ok)" : "var(--muted)";
        }
    }

    // ── Sidebar de grupos ────────────────────────────────────────

    function renderizarSidebar() {
        const cont = document.getElementById("sv-grupos-list");
        cont.innerHTML = "";

        const vistaGeneral = crearItemGrupo({
            id: "",
            nombre: "Vista general",
            descripcion: "Resumen agregado de todos los grupos",
            esVistaGeneral: true,
        }, totalSeguimientos(), totalOK(), totalKO(), 0);
        cont.appendChild(vistaGeneral);

        // La barra lateral es **acumulativa**: la lista `estado.grupos`
        // viene del serializador N3 (§7.2) y conserva los grupos que se
        // hayan descubierto al menos una vez en la sesión, aunque su
        // presencia actual sea AUSENTE. No se reordena por presencia
        // para no agitar la vista entre rondas.
        for (const grupo of estado.grupos) {
            const total = grupo.seguimientos_total
                ?? seguimientosDeGrupo(grupo.id).length;
            const ok = grupo.seguimientos_ok
                ?? seguimientosDeGrupo(grupo.id).filter(esOK).length;
            const ko = grupo.seguimientos_ko
                ?? seguimientosDeGrupo(grupo.id).filter(esKO).length;
            const operativos = grupo.publicos_operativos ?? 0;
            cont.appendChild(
                crearItemGrupo(grupo, total, ok, ko, operativos),
            );
        }
    }

    function crearItemGrupo(grupo, total, ok, ko, publicosOperativos) {
        const div = document.createElement("div");
        div.className = "sv-grupo-item";
        if (grupoActivo === grupo.id) div.classList.add("active");

        // Indicador de presencia §7.2 (centrado en la Centralita).
        // En la Vista general el indicador no aplica.
        const presencia = grupo.esVistaGeneral
            ? null
            : (grupo.presencia || "activo");
        if (presencia !== null) {
            div.classList.add(`sv-grupo-presencia-${presencia}`);
        }

        const nombre = grupo.nombre || grupo.id || "Vista general";
        const indicadorHTML = presencia === null
            ? ""
            : `<span class="sv-presencia-dot sv-presencia-${presencia}"
                       title="${escaparHTML(textoPresencia(grupo))}"
                       aria-label="${escaparHTML(textoPresencia(grupo))}"
                  ></span>`;
        const metaHTML = grupo.esVistaGeneral
            ? escaparHTML(grupo.descripcion || "—")
            : escaparHTML(composicionResumida(grupo));

        const operativosPillHTML = grupo.esVistaGeneral
            ? ""
            : `<span class="sv-pill">${publicosOperativos} púb. op.</span>`;

        div.innerHTML = `
            <div class="sv-grupo-cabecera">
                ${indicadorHTML}
                <span class="sv-grupo-nombre">${escaparHTML(nombre)}</span>
            </div>
            <div class="sv-grupo-meta">${metaHTML}</div>
            <div class="sv-grupo-pills">
                <span class="sv-pill">${total} segs</span>
                <span class="sv-pill ok">${ok} OK</span>
                <span class="sv-pill ko">${ko} KO</span>
                ${operativosPillHTML}
            </div>
        `;
        div.addEventListener("click", () => {
            grupoActivo = grupo.id;
            renderizarTodo();
        });
        return div;
    }

    // Texto que describe la presencia del grupo en el registro.
    // Se usa en el atributo `title` y `aria-label` del dot indicador
    // para que un lector de pantalla anuncie el estado completo.
    function textoPresencia(grupo) {
        const presencia = grupo.presencia || "activo";
        const rolCaido = grupo.rol_caido;
        let texto;
        if (presencia === "activo") {
            texto = "Activo en el registro";
        } else if (presencia === "parcial") {
            texto = rolCaido
                ? `Parcial — falta el especialista público "${rolCaido}"`
                : "Parcial — falta algún especialista público esperado";
        } else {
            const desde = grupo.instante_ultima_presencia
                ? ` (caída desde ${formatearISO(
                      grupo.instante_ultima_presencia,
                  )})`
                : "";
            texto = `Centralita ausente del registro${desde}`;
        }
        return texto;
    }

    // Resumen de la composición pública observada para la entrada
    // de la barra lateral. Cuando aún no se ha observado ningún
    // público, se usa el placeholder "—" para no dejar la línea vacía.
    function composicionResumida(grupo) {
        const composicion = grupo.composicion_publica_observada || [];
        let resumen;
        if (composicion.length === 0) {
            resumen = "—";
        } else {
            resumen = composicion.join(" + ");
        }
        return resumen;
    }

    // ── Métricas (cabecera del panel) ────────────────────────────

    function renderizarStats() {
        const cont = document.getElementById("sv-stats");
        cont.innerHTML = "";

        const seguimientos = seguimientosVisibles();
        const ok = seguimientos.filter(esOK).length;
        const ko = seguimientos.filter(esKO).length;
        const enCurso = seguimientos.length - ok - ko;

        const latTotal = mediana(
            seguimientos.map((s) => s.latencia_total_ms)
                .filter((v) => v != null),
        );

        const tarjetas = [
            { label: "Seguimientos", value: seguimientos.length,
              sub: estado.timestamp },
            { label: "Resueltos", value: ok, claseExtra: "ok",
              sub: porcentaje(ok, seguimientos.length) },
            { label: "En error", value: ko, claseExtra: "ko",
              sub: porcentaje(ko, seguimientos.length) },
            { label: "En curso", value: enCurso, claseExtra: "warn",
              sub: porcentaje(enCurso, seguimientos.length) },
            { label: "Latencia total (mediana)",
              value: formatearMs(latTotal),
              sub: "alerta → informe" },
        ];

        for (const t of tarjetas) {
            const div = document.createElement("div");
            div.className = "sv-stat" + (t.claseExtra ? " " + t.claseExtra : "");
            div.innerHTML = `
                <div class="sv-stat-label">${escaparHTML(t.label)}</div>
                <div class="sv-stat-value">${escaparHTML(String(t.value))}</div>
                <div class="sv-stat-sub">${escaparHTML(t.sub || "")}</div>
            `;
            cont.appendChild(div);
        }

        document.getElementById("sv-grupo-nombre").textContent
            = grupoActivo ? grupoActivo : "Vista general";

        let descripcion = "Resumen agregado de todos los grupos";
        if (grupoActivo) {
            // En vista por grupo (§7.2) la cabecera expone la
            // composición pública observada (centralita + especialistas
            // presentes) y, a título informativo, los roles privados
            // esperados deducidos por el contrato del §4.
            const grupoSel = estado.grupos.find(
                (g) => g.id === grupoActivo,
            );
            if (grupoSel) {
                const composicion = (
                    grupoSel.composicion_publica_observada || []
                ).join(" + ") || "—";
                const privados = (
                    grupoSel.roles_privados_esperados || []
                ).join(", ");
                descripcion = `Composición pública: ${composicion}`;
                if (privados) {
                    descripcion +=
                        ` · privados esperados: ${privados}`;
                }
            } else {
                descripcion = "Seguimientos del grupo seleccionado";
            }
        }
        if (ejecucionSeleccionada !== VALOR_EN_VIVO) {
            const select = document.getElementById("sv-ejecucion-select");
            const opcion = Array.from(select.options).find(
                (o) => o.value === ejecucionSeleccionada,
            );
            if (opcion) {
                descripcion += ` · ${opcion.textContent}`;
            }
        }
        document.getElementById("sv-grupo-desc").textContent = descripcion;
    }

    // ── Pestañas ─────────────────────────────────────────────────

    function renderizarTabs() {
        const cont = document.getElementById("sv-tabs");
        cont.innerHTML = "";
        for (const tab of TABS) {
            const btn = document.createElement("button");
            btn.className = "sv-tab";
            const esActiva = tab.id === pestanaActiva;
            if (esActiva) btn.classList.add("active");
            // Patrón ARIA "tabs": cada botón es un ``role="tab"`` con
            // su propio id, ``aria-selected`` y ``aria-controls``
            // apuntando al panel. El ``tabindex`` deja entrar el
            // foco solo en el tab activo (los demás se navegan con
            // las flechas, comportamiento estándar de los lectores).
            btn.setAttribute("role", "tab");
            btn.id = `sv-tab-${tab.id}`;
            btn.setAttribute("aria-selected", esActiva ? "true" : "false");
            btn.setAttribute("aria-controls", "sv-panel-content");
            btn.setAttribute("tabindex", esActiva ? "0" : "-1");
            btn.innerHTML = `${escaparHTML(tab.etiqueta)}`
                + `<span class="sv-tab-badge" id="badge-${tab.id}"`
                + ` aria-hidden="true">0</span>`;
            btn.addEventListener("click", () => {
                pestanaActiva = tab.id;
                localStorage.setItem(CLAVE_PESTANA_LS, tab.id);
                renderizarTabs();
                renderizarPanel();
            });
            cont.appendChild(btn);
        }
        // El panel apunta al tab que lo etiqueta. Sin esto el lector
        // anuncia el tabpanel sin saber qué pestaña activa.
        const panel = document.getElementById("sv-panel-content");
        if (panel !== null) {
            panel.setAttribute(
                "aria-labelledby", `sv-tab-${pestanaActiva}`,
            );
        }
        actualizarBadgesTabs();
    }

    function actualizarBadgesTabs() {
        const segs = seguimientosVisibles();
        const set = (id, valor) => {
            const el = document.getElementById(`badge-${id}`);
            if (el) el.textContent = String(valor);
        };
        set("seguimientos", segs.length);
        // En la pestaña *Estados* el badge cuenta los públicos sondeados
        // del filtro activo: en Vista general son todos; con un grupo
        // seleccionado, solo los del grupo.
        const publicos = (estado.estados_agentes || [])
            .filter((e) => !grupoActivo || e.grupo === grupoActivo);
        set("estados", publicos.length);
        set("resumen", Object.keys(estado.resumen.por_estado || {}).length);
        set("log", estado.log.length);
    }

    // ── Panel central ────────────────────────────────────────────

    function renderizarPanel() {
        actualizarBadgesTabs();
        const cont = document.getElementById("sv-panel-content");
        cont.innerHTML = "";

        const acciones = document.createElement("div");
        acciones.className = "sv-panel-actions";
        const csv = (tipo) =>
            ejecucionSeleccionada === VALOR_EN_VIVO
                ? URL_CSV_VIVO(tipo)
                : URL_CSV_EJEC(ejecucionSeleccionada, tipo);
        acciones.innerHTML = `
            <a class="sv-btn" href="${csv('seguimientos')}" download>⤓ CSV seguimientos</a>
            <a class="sv-btn" href="${csv('resumen')}" download>⤓ CSV resumen</a>
            <a class="sv-btn" href="${csv('log')}" download>⤓ CSV log</a>
        `;
        cont.appendChild(acciones);

        if (pestanaActiva === "seguimientos") {
            cont.appendChild(crearTablaSeguimientos());
        } else if (pestanaActiva === "estados") {
            cont.appendChild(crearTablaEstados());
        } else if (pestanaActiva === "resumen") {
            cont.appendChild(crearPanelResumen());
        } else if (pestanaActiva === "log") {
            cont.appendChild(crearPanelLog());
        }
    }

    // ── Especificación declarativa de columnas ───────────────────
    // Cada entrada describe una columna de la tabla con su etiqueta
    // visible y la función que renderiza la celda a partir del
    // registro completo. Para añadir un campo nuevo ("recursos",
    // "prioridad_actual"...) basta con sumar una entrada al array
    // correspondiente: la cabecera y el cuerpo se generan a partir
    // de aquí, sin tocar el HTML de la tabla.

    // En N3 el autómata de seguimientos colapsa la fase agree/inform
    // del N2 en un único terminal HTTP. La tabla de seguimientos refleja
    // esa simplificación: una sola latencia (`latencia_total_ms`) y los
    // metadatos del escenario evaluado (hito, procedencia) para que el
    // profesor identifique de un vistazo qué hito se está probando.
    const COLUMNAS_SEGUIMIENTOS = [
        {
            etiqueta: "ID",
            render: (s) => {
                const idCorto = (s.id_emergencia || "").slice(0, 8);
                return `<span class="sv-id">${escaparHTML(idCorto)}</span>`;
            },
        },
        { etiqueta: "Grupo", render: (s) => escaparHTML(s.grupo) },
        {
            etiqueta: "Hito",
            render: (s) => escaparHTML(s.hito_evaluado || "—"),
        },
        {
            etiqueta: "Escenario",
            render: (s) => escaparHTML(s.escenario_id || "—"),
        },
        { etiqueta: "Tipo", render: (s) => escaparHTML(s.tipo_emergencia) },
        { etiqueta: "Prioridad", render: (s) => escaparHTML(s.prioridad) },
        {
            etiqueta: "Estado",
            render: (s) =>
                `<span class="sv-estado-tag ${claseCSSSegura(s.estado)}">`
                + `${escaparHTML(s.estado)}</span>`,
        },
        {
            etiqueta: "Latencia total",
            render: (s) => formatearMs(s.latencia_total_ms),
        },
    ];

    // Plan §7.3: la pestaña *Estados de agentes* del Nivel 3 está
    // reservada a los **públicos** (Centralita + dos especialistas
    // públicos del grupo). Los privados no se sondean y solo aparecen
    // como etiqueta informativa en la cabecera del grupo, no aquí.
    const COLUMNAS_ESTADOS = [
        { etiqueta: "Grupo", render: (e) => escaparHTML(e.grupo) },
        { etiqueta: "Rol", render: (e) => escaparHTML(e.rol) },
        {
            etiqueta: "URL A2A",
            render: (e) =>
                `<span class="sv-id">${escaparHTML(e.url_a2a || "—")}</span>`,
        },
        {
            etiqueta: "Estado observado",
            render: (e) =>
                `<span class="sv-estado-tag `
                + `${claseCSSSegura(e.estado_observado || "sin_sondear")}">`
                + `${escaparHTML(e.estado_observado || "sin_sondear")}</span>`,
        },
        {
            etiqueta: "Detalle",
            render: (e) => escaparHTML(e.detalle_estado || "—"),
        },
        {
            etiqueta: "Emergencia actual",
            render: (e) => escaparHTML(e.emergencia_actual || "—"),
        },
        {
            etiqueta: "Último sondeo",
            render: (e) => escaparHTML(formatearISO(e.ultima_observacion)),
        },
    ];

    // Construye una tabla genérica a partir de la spec de columnas.
    // ``caption`` describe la tabla para lectores de pantalla; se
    // emite como ``<caption>`` con la clase utility ``sv-sr-only``
    // (visible solo para tecnologías asistivas) ya que el contexto
    // visual lo aporta la pestaña activa o el ``<h3>`` cercano.
    function construirTabla(filas, columnas, alClicarFila, caption) {
        const wrap = document.createElement("div");
        wrap.className = "sv-table-wrap";
        const cabeceras = columnas
            .map((c) => `<th scope="col">${escaparHTML(c.etiqueta)}</th>`)
            .join("");
        const captionHTML = caption
            ? `<caption class="sv-sr-only">${escaparHTML(caption)}</caption>`
            : "";
        wrap.innerHTML = `
            <table class="sv-table">
                ${captionHTML}
                <thead><tr>${cabeceras}</tr></thead>
                <tbody></tbody>
            </table>
        `;
        const tbody = wrap.querySelector("tbody");
        for (const registro of filas) {
            const tr = document.createElement("tr");
            tr.innerHTML = columnas
                .map((c) => `<td>${c.render(registro)}</td>`)
                .join("");
            if (alClicarFila) {
                tr.addEventListener("click", () => alClicarFila(registro));
            }
            tbody.appendChild(tr);
        }
        return wrap;
    }

    function crearTablaSeguimientos() {
        const seguimientos = seguimientosVisibles();
        if (seguimientos.length === 0) {
            return crearVacio(
                "Aún no hay seguimientos en este grupo.",
            );
        }
        return construirTabla(
            seguimientos,
            COLUMNAS_SEGUIMIENTOS,
            abrirModalSeguimiento,
            "Seguimientos del grupo seleccionado, con identificador, "
            + "tipo, prioridad, estado y latencias.",
        );
    }

    function crearTablaEstados() {
        if (estado.grupos.length === 0) {
            return crearVacio(
                "No hay grupos configurados. Añade grupos en "
                + "agente_profesor/config_profesor.yaml para "
                + "empezar a sondearlos.",
            );
        }
        const filas = (estado.estados_agentes || [])
            .filter((e) => !grupoActivo || e.grupo === grupoActivo);
        if (filas.length === 0) {
            return crearVacio(
                "Aún no se han recibido respuestas de sondeo. "
                + "El supervisor envía un query-ref periódico a cada "
                + "agente del grupo; aquí aparecerán las respuestas.",
            );
        }
        return construirTabla(
            filas,
            COLUMNAS_ESTADOS,
            null,
            "Estado actual de los agentes sondeados, con rol, JID, "
            + "estado, emergencia atendida y latencia del último sondeo.",
        );
    }

    function crearPanelResumen() {
        const r = estado.resumen;
        // Sin seguimientos no hay nada que resumir: la rejilla con
        // ceros y los repartos vacíos confunden más que informan.
        if ((r.total || 0) === 0) {
            return crearVacio(
                "Aún no hay seguimientos para resumir. Inyecta un "
                + "incidente desde el botón de la cabecera o espera "
                + "a la primera respuesta del grupo.",
            );
        }
        const wrap = document.createElement("div");

        const filaTotales = `
            <div class="sv-stats-grid">
                <div class="sv-stat ok">
                    <div class="sv-stat-label">Resueltos</div>
                    <div class="sv-stat-value">${r.ok}</div>
                </div>
                <div class="sv-stat ko">
                    <div class="sv-stat-label">En error</div>
                    <div class="sv-stat-value">${r.ko}</div>
                </div>
                <div class="sv-stat">
                    <div class="sv-stat-label">Latencia total (P95)</div>
                    <div class="sv-stat-value">${formatearMs(
                        (r.latencia_total_ms || {}).p95,
                    )}</div>
                </div>
                <div class="sv-stat">
                    <div class="sv-stat-label">Latencia total (máximo)</div>
                    <div class="sv-stat-value">${formatearMs(
                        (r.latencia_total_ms || {}).maximo,
                    )}</div>
                </div>
            </div>
        `;

        wrap.innerHTML = filaTotales
            + crearTablaReparto("Por estado", r.por_estado)
            + crearTablaReparto("Por grupo", r.por_grupo)
            + crearTablaReparto("Por tipo de emergencia", r.por_tipo)
            + crearTablaLotesColaborativos(estado.lotes_colaborativos);
        return wrap;
    }

    // Tabla de coherencia colaborativa (plan §8.2 y §12 F5). Cada
    // fila es un lote correlacionado por `id_emergencia`; las
    // columnas resumen la métrica de resolución uniforme y la
    // cobertura de roles requeridos. Si no hay lotes, no se emite
    // ninguna tabla para no añadir ruido visual al Resumen.
    function crearTablaLotesColaborativos(lotes) {
        if (!lotes || lotes.length === 0) return "";
        const filas = lotes.map((lote) => {
            const rolesCubiertos = (lote.roles_cubiertos || []).join(", ")
                || "—";
            const rolesFalta = (lote.roles_no_cubiertos || []).join(", ")
                || "—";
            const tonoCoherencia =
                lote.coherencia === "uniforme" ? "ok"
                : lote.coherencia === "parcial" ? "warn"
                : "ko";
            const idCorto = (lote.id_emergencia || "").slice(0, 8);
            return `
                <tr>
                    <td><span class="sv-id">${escaparHTML(idCorto)}</span></td>
                    <td>${escaparHTML(lote.hito_evaluado || "—")}</td>
                    <td>${escaparHTML(lote.escenario_id || "—")}</td>
                    <td>${lote.total}</td>
                    <td>
                        <span class="sv-pill ${tonoCoherencia}">
                            ${escaparHTML(lote.coherencia)}
                        </span>
                        (${lote.aceptables}/${lote.total},
                         ${lote.porcentaje_aceptables}%)
                    </td>
                    <td>${escaparHTML(rolesCubiertos)}</td>
                    <td>${escaparHTML(rolesFalta)}</td>
                </tr>
            `;
        }).join("");
        return `
            <h3 style="color:var(--primary);margin:18px 0 8px 0;font-size:1rem">
                Coherencia colaborativa
            </h3>
            <div class="sv-table-wrap">
                <table class="sv-table">
                    <caption class="sv-sr-only">
                        Coherencia colaborativa por lote (id de emergencia,
                        hito, escenario, total de grupos, resultado y roles).
                    </caption>
                    <thead><tr>
                        <th scope="col">ID</th>
                        <th scope="col">Hito</th>
                        <th scope="col">Escenario</th>
                        <th scope="col">Grupos</th>
                        <th scope="col">Coherencia</th>
                        <th scope="col">Roles cubiertos</th>
                        <th scope="col">Roles que faltan</th>
                    </tr></thead>
                    <tbody>${filas}</tbody>
                </table>
            </div>
        `;
    }

    function crearTablaReparto(titulo, datos) {
        const filas = Object.entries(datos || {}).map(
            ([k, v]) => `<tr><td>${escaparHTML(k)}</td><td>${v}</td></tr>`,
        ).join("");
        if (!filas) return "";
        // El ``<caption>`` queda oculto visualmente (la cabecera la
        // da el ``<h3>``), pero los lectores de pantalla anuncian la
        // tabla con su propósito en lugar de "tabla, dos columnas".
        return `
            <h3 style="color:var(--primary);margin:18px 0 8px 0;font-size:1rem">
                ${escaparHTML(titulo)}
            </h3>
            <div class="sv-table-wrap">
                <table class="sv-table">
                    <caption class="sv-sr-only">
                        ${escaparHTML(titulo)}
                    </caption>
                    <thead><tr>
                        <th scope="col">Clave</th>
                        <th scope="col">Total</th>
                    </tr></thead>
                    <tbody>${filas}</tbody>
                </table>
            </div>
        `;
    }

    function crearPanelLog() {
        if (estado.log.length === 0) {
            return crearVacio(
                "Sin eventos registrados todavía. El supervisor "
                + "publica aquí cada arranque, inyección, respuesta "
                + "y aviso del sistema.",
            );
        }
        const cont = document.createElement("div");
        cont.className = "sv-log";
        for (const evento of estado.log) {
            const fila = document.createElement("div");
            fila.className = "sv-log-row";
            const tipo = (evento.tipo || "").toLowerCase();
            fila.innerHTML = `
                <span class="sv-log-ts">${escaparHTML(evento.ts || "")}</span>
                <span class="sv-log-tipo ${tipo}">${escaparHTML(evento.tipo || "")}</span>
                <span class="sv-log-detalle">
                    <strong>${escaparHTML(evento.de || "")}</strong> —
                    ${escaparHTML(evento.detalle || "")}
                </span>
            `;
            cont.appendChild(fila);
        }
        return cont;
    }

    function crearVacio(mensaje) {
        const div = document.createElement("div");
        div.className = "sv-empty";
        div.textContent = mensaje;
        return div;
    }

    // ── Modal de detalle ─────────────────────────────────────────

    // Tope de eventos mostrados en la línea de tiempo del modal. Los
    // protocolos actuales generan ≤10 eventos por seguimiento; el
    // tope solo entra en juego si en el futuro se añaden reintentos
    // o eventos paralelos. Mostramos los más antiguos primero
    // (orden cronológico ascendente).
    const LIMITE_EVENTOS_TIMELINE = 100;

    function abrirModalSeguimiento(s) {
        const overlay = document.getElementById("modal-overlay");
        const body = document.getElementById("modal-body");

        // Ordenamos por ``instante`` (ISO 8601 ordena lexicográficamente
        // como cronológicamente) antes de truncar, así el corte
        // siempre cae al final del histórico, no en la mitad.
        const eventosOrdenados = (s.eventos || [])
            .slice()
            .sort((a, b) => {
                const ia = a.instante || "";
                const ib = b.instante || "";
                if (ia < ib) return -1;
                if (ia > ib) return 1;
                return 0;
            });
        const totalEventos = eventosOrdenados.length;
        const eventosVisibles = eventosOrdenados.slice(
            0, LIMITE_EVENTOS_TIMELINE,
        );
        const truncadosHTML = totalEventos > LIMITE_EVENTOS_TIMELINE
            ? `<div class="sv-timeline-truncado">
                 Mostrando los primeros ${LIMITE_EVENTOS_TIMELINE}
                 eventos de ${totalEventos}.
               </div>`
            : "";

        const eventosHTML = eventosVisibles.map((ev) => `
            <div class="sv-timeline-event">
                <span class="sv-timeline-ts">${escaparHTML(formatearISO(ev.instante))}</span>
                <span class="sv-timeline-tipo">${escaparHTML(ev.tipo)}</span>
                <div class="sv-timeline-detalle">
                    ${escaparHTML(ev.detalle || "")}
                </div>
            </div>
        `).join("") + truncadosHTML;

        const informeHTML = s.informe
            ? renderizarInforme(s.informe)
            : "";

        const errorHTML = s.error
            ? `<div style="margin-top:14px;color:var(--ko);font-weight:600">
                 Error: ${escaparHTML(s.error)}
               </div>`
            : "";

        // El ``id="modal-titulo"`` enlaza con ``aria-labelledby`` del
        // overlay (ver supervisor.html) para que el lector anuncie
        // el título completo del seguimiento al abrir el modal.
        body.innerHTML = `
            <h3 id="modal-titulo">Seguimiento ${escaparHTML(s.tipo_emergencia)}
                <span class="sv-estado-tag ${claseCSSSegura(s.estado)}"
                      style="margin-left:6px">${escaparHTML(s.estado)}</span></h3>
            <div class="sv-modal-meta">
                ${escaparHTML(s.id_emergencia)} · grupo
                ${escaparHTML(s.grupo)} · prioridad
                ${escaparHTML(s.prioridad)}
            </div>
            <div style="color:var(--secondary);margin-bottom:12px">
                ${escaparHTML(s.descripcion || "")}
            </div>
            <h4 style="color:var(--primary);font-size:0.95rem">Línea de tiempo</h4>
            <div class="sv-timeline">${eventosHTML}</div>
            ${errorHTML}
            ${informeHTML}
        `;

        overlay.classList.remove("hidden");
        overlay.addEventListener("click", cerrarModal, { once: true });
        document.getElementById("modal-close")
            .addEventListener("click", cerrarModal, { once: true });
    }

    function cerrarModal() {
        document.getElementById("modal-overlay").classList.add("hidden");
    }

    // ── Render del InformeResolucion ─────────────────────────────
    //
    // El informe llega como dict con campos del modelo Pydantic
    // InformeResolucion (ver ontologia/modelos_compartidos.py).
    // En vez de volcar JSON crudo, lo presentamos como ficha
    // legible: resumen destacado, metadatos en cuadrícula, agentes
    // como chips y acciones como lista numerada.
    //
    // Campos conocidos que ya tienen su propio bloque visual:
    const CAMPOS_INFORME_CONOCIDOS = new Set([
        "tipo_mensaje", "id_emergencia", "tipo_emergencia",
        "prioridad", "estado_final", "resumen",
        "agentes_participantes", "acciones_realizadas",
        "marca_temporal",
    ]);

    function renderizarInforme(informe) {
        const resumen = informe.resumen || "";
        const estadoFinal = informe.estado_final || "—";
        const marca = informe.marca_temporal
            ? formatearFechaCompleta(informe.marca_temporal)
            : "—";

        const agentes = Array.isArray(informe.agentes_participantes)
            ? informe.agentes_participantes : [];
        const acciones = Array.isArray(informe.acciones_realizadas)
            ? informe.acciones_realizadas : [];

        const chipsAgentes = agentes.length === 0
            ? `<span class="sv-informe-vacio">
                 No se ha indicado ningún agente.
               </span>`
            : agentes.map((jid) => {
                const nombre = String(jid).split("@")[0] || jid;
                return `<span class="sv-chip-agente"
                              title="${escaparHTML(jid)}">
                          ${escaparHTML(nombre)}
                        </span>`;
            }).join("");

        const listaAcciones = acciones.length === 0
            ? `<li class="sv-informe-vacio">
                 No se han registrado acciones.
               </li>`
            : acciones.map((accion) => `
                <li>${escaparHTML(accion)}</li>
            `).join("");

        // Campos que vengan en el informe pero que no encajen en
        // ninguna sección dedicada se muestran en una tabla genérica
        // para que no se pierda información.
        const camposExtra = Object.entries(informe)
            .filter(([clave]) => !CAMPOS_INFORME_CONOCIDOS.has(clave));
        const tablaExtra = camposExtra.length === 0 ? "" : `
            <h5 class="sv-informe-subtitulo">Datos adicionales</h5>
            <table class="sv-informe-tabla">
                ${camposExtra.map(([clave, valor]) => `
                    <tr>
                        <th>${escaparHTML(clave)}</th>
                        <td>${escaparHTML(formatearValorInforme(valor))}</td>
                    </tr>
                `).join("")}
            </table>
        `;

        const jsonOriginal = escaparHTML(
            JSON.stringify(informe, null, 2),
        );

        const resultado = `
            <h4 class="sv-informe-titulo">
                Informe de resolución
                <span class="sv-informe-estado">
                    ${escaparHTML(estadoFinal)}
                </span>
            </h4>

            ${resumen ? `
                <div class="sv-informe-resumen">
                    ${escaparHTML(resumen)}
                </div>
            ` : ""}

            <dl class="sv-informe-meta">
                <div>
                    <dt>Tipo de emergencia</dt>
                    <dd>${escaparHTML(informe.tipo_emergencia || "—")}</dd>
                </div>
                <div>
                    <dt>Prioridad</dt>
                    <dd>${escaparHTML(informe.prioridad || "—")}</dd>
                </div>
                <div>
                    <dt>Cierre</dt>
                    <dd>${escaparHTML(marca)}</dd>
                </div>
                <div>
                    <dt>ID de emergencia</dt>
                    <dd class="sv-informe-mono">
                        ${escaparHTML(informe.id_emergencia || "—")}
                    </dd>
                </div>
            </dl>

            <h5 class="sv-informe-subtitulo">
                Agentes participantes
                <span class="sv-informe-contador">
                    (${agentes.length})
                </span>
            </h5>
            <div class="sv-chips-agentes">${chipsAgentes}</div>

            <h5 class="sv-informe-subtitulo">
                Acciones realizadas
                <span class="sv-informe-contador">
                    (${acciones.length})
                </span>
            </h5>
            <ol class="sv-informe-acciones">${listaAcciones}</ol>

            ${tablaExtra}

            <details class="sv-informe-json">
                <summary>Ver JSON original</summary>
                <pre class="sv-json">${jsonOriginal}</pre>
            </details>
        `;
        return resultado;
    }

    function formatearFechaCompleta(iso) {
        const fecha = new Date(iso);
        if (isNaN(fecha.getTime())) return iso;
        const dd = String(fecha.getDate()).padStart(2, "0");
        const mm = String(fecha.getMonth() + 1).padStart(2, "0");
        const yyyy = fecha.getFullYear();
        const hh = String(fecha.getHours()).padStart(2, "0");
        const mi = String(fecha.getMinutes()).padStart(2, "0");
        const ss = String(fecha.getSeconds()).padStart(2, "0");
        return `${dd}/${mm}/${yyyy} ${hh}:${mi}:${ss}`;
    }

    function formatearValorInforme(valor) {
        if (valor == null) return "—";
        if (Array.isArray(valor)) return valor.join(", ");
        if (typeof valor === "object") return JSON.stringify(valor);
        return String(valor);
    }

    // ── Helpers ──────────────────────────────────────────────────

    function seguimientosVisibles() {
        const resultado = grupoActivo
            ? seguimientosDeGrupo(grupoActivo)
            : estado.seguimientos.slice();
        return resultado;
    }

    function seguimientosDeGrupo(grupoId) {
        return estado.seguimientos.filter((s) => s.grupo === grupoId);
    }

    const ESTADOS_OK_JS = new Set(["RESUELTO"]);
    const ESTADOS_KO_JS = new Set(["RECHAZADO", "TIMEOUT", "FALLIDO"]);

    function esOK(s) { return ESTADOS_OK_JS.has(s.estado); }
    function esKO(s) { return ESTADOS_KO_JS.has(s.estado); }

    function totalSeguimientos() { return estado.seguimientos.length; }
    function totalOK() { return estado.seguimientos.filter(esOK).length; }
    function totalKO() { return estado.seguimientos.filter(esKO).length; }

    function mediana(valores) {
        if (!valores.length) return null;
        const orden = valores.slice().sort((a, b) => a - b);
        const idx = Math.floor(orden.length / 2);
        return orden[idx];
    }

    function formatearMs(valor) {
        if (valor == null) return "—";
        if (valor < 1000) return `${valor} ms`;
        return `${(valor / 1000).toFixed(2)} s`;
    }

    function formatearISO(iso) {
        if (!iso) return "";
        const fecha = new Date(iso);
        if (isNaN(fecha.getTime())) return iso;
        const hh = String(fecha.getHours()).padStart(2, "0");
        const mm = String(fecha.getMinutes()).padStart(2, "0");
        const ss = String(fecha.getSeconds()).padStart(2, "0");
        return `${hh}:${mm}:${ss}`;
    }

    function porcentaje(parte, total) {
        if (!total) return "0%";
        return `${Math.round((parte / total) * 100)}%`;
    }

    function escaparHTML(texto) {
        return String(texto)
            .replaceAll("&", "&amp;")
            .replaceAll("<", "&lt;")
            .replaceAll(">", "&gt;")
            .replaceAll('"', "&quot;")
            .replaceAll("'", "&#39;");
    }

    // Saneado del nombre de clase CSS: solo letras, dígitos, guion y
    // bajo. Cualquier otro carácter se sustituye por "_". Defiende
    // ante futuros valores de EstadoSeguimiento con espacios o
    // caracteres especiales que romperían el selector CSS.
    function claseCSSSegura(texto) {
        return String(texto).replace(/[^A-Za-z0-9_-]/g, "_");
    }

})();
