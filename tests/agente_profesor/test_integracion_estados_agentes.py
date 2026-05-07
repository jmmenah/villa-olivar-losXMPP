"""Tests de integración del sondeo de estados de agentes.

Verifican el flujo **end-to-end** desde que el supervisor emite el
``query-ref`` hasta que el estado del agente aparece en la pestaña
"Estados de agentes" del panel web (handler ``/supervisor/api/state``).

Motivación: los grupos reportan que sus agentes responden al sondeo
pero "no aparecen" en la pestaña. La integración cruza varios módulos
(``SondeoEstadoBehaviour``, ``ReceptorRespuestasBehaviour``,
``procesar_estado_agente_recibido``, ``handler_state``) y los tests
unitarios por sí solos no cubren los desencuentros entre ellos. Aquí
se prueba la cadena completa con un agente simulado y un cliente
aiohttp, sin levantar SPADE ni XMPP.

Cada escenario documenta también qué observación esperaría el
profesor en el panel y qué fallo del lado del grupo se detecta con la
prueba.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from aiohttp import web

from agente_profesor.comportamientos.receptor import (
    ReceptorRespuestasBehaviour,
)
from agente_profesor.comportamientos.sondeo import (
    SondeoEstadoBehaviour,
)
from agente_profesor.web.handlers import registrar_rutas
from tests.agente_profesor.conftest import MensajeSimulado


# ─── Helpers ────────────────────────────────────────────────────────────────

def _construir_sondeo(agente, period: float = 15.0) -> SondeoEstadoBehaviour:
    """Crea el behaviour con ``send`` mockeado para inspeccionar emisiones."""
    behaviour = SondeoEstadoBehaviour(period=period)
    behaviour.agent = agente
    behaviour.send = AsyncMock()
    return behaviour


def _construir_receptor(
    agente, mensaje,
) -> ReceptorRespuestasBehaviour:
    """Crea el receptor con ``receive`` que devuelve ``mensaje``."""
    behaviour = ReceptorRespuestasBehaviour()
    behaviour.agent = agente
    behaviour.receive = AsyncMock(return_value=mensaje)
    return behaviour


def _cuerpo_estado_agente(
    agente_jid: str,
    estado: str = "libre",
    emergencia_actual: str = None,
    detalle: str = "",
) -> str:
    """Serializa un ``EstadoAgente`` válido al formato que enviarían los grupos."""
    cuerpo = {
        "tipo_mensaje": "estado_agente",
        "agente": agente_jid,
        "estado": estado,
        "detalle": detalle,
    }
    if emergencia_actual is not None:
        cuerpo["emergencia_actual"] = emergencia_actual
    return json.dumps(cuerpo, ensure_ascii=False)


def _conversation_id_de_consulta_a(
    agente, rol: str, id_grupo: str,
) -> str:
    """Localiza el ``conversation_id`` registrado para ``(grupo, rol)``."""
    coincidencia = next(
        (
            cid
            for cid, meta in agente.consultas_en_curso.items()
            if meta["rol"] == rol and meta["grupo"] == id_grupo
        ),
        None,
    )
    assert coincidencia is not None, (
        f"No hay consulta abierta para ({id_grupo}, {rol}). "
        f"El sondeo no emitió esa combinación o `consultas_en_curso` "
        "se ha vaciado antes de tiempo."
    )
    return coincidencia


@pytest.fixture
async def cliente_panel_estados(aiohttp_client, agente_simulado):
    """Cliente HTTP del panel con el agente simulado inyectado.

    No precarga seguimientos: las pruebas de esta suite se centran en
    la pestaña de estados, no en la línea de tiempo de inyecciones.
    """
    app = web.Application()
    registrar_rutas(app)
    app["agente"] = agente_simulado
    app["modo"] = "activo"
    return await aiohttp_client(app)


# ─── Escenario 1: flujo completo correcto ──────────────────────────────────

class TestFlujoCompleto:
    """Sondeo → respuesta válida → estado visible en la pestaña.

    Este es el camino feliz que un grupo bien integrado debe completar
    en cada ciclo de sondeo. Si esta prueba se rompe, hay una
    regresión en uno de los cuatro módulos de la cadena.
    """

    @pytest.mark.asyncio
    async def test_estado_aparece_en_endpoint_tras_respuesta_valida(
        self, agente_simulado, cliente_panel_estados,
    ):
        # 1. El sondeo emite consultas a todos los (grupo, rol).
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()

        # 2. Un agente del grupo "fenix" responde a la consulta de
        #    "bomberos" con un EstadoAgente válido.
        cid = _conversation_id_de_consulta_a(
            agente_simulado, rol="bomberos", id_grupo="fenix",
        )
        respuesta = MensajeSimulado(
            performativa="inform",
            conversation_id=cid,
            cuerpo=_cuerpo_estado_agente(
                agente_jid="bomberos_fenix@localhost",
                estado="ocupado",
                emergencia_actual="EM-042",
                detalle="Camión B-12 desplazado",
            ),
        )
        receptor = _construir_receptor(agente_simulado, respuesta)
        await receptor.run()

        # 3. La pestaña del panel debe mostrar ese estado.
        resp = await cliente_panel_estados.get("/supervisor/api/state")
        assert resp.status == 200
        datos = await resp.json()
        estados = datos["estados_agentes"]

        # Debe haber exactamente una entrada para (fenix, bomberos).
        coincidencias = [
            e for e in estados
            if e["grupo"] == "fenix" and e["rol"] == "bomberos"
        ]
        assert len(coincidencias) == 1
        registro = coincidencias[0]
        assert registro["estado"] == "ocupado"
        assert registro["emergencia_actual"] == "EM-042"
        assert registro["detalle"] == "Camión B-12 desplazado"
        assert registro["jid"] == "bomberos_fenix@localhost"
        assert registro["latencia_ms"] >= 0

    @pytest.mark.asyncio
    async def test_marca_temporal_es_iso8601_parseable(
        self, agente_simulado, cliente_panel_estados,
    ):
        """El frontend espera ISO 8601; verificamos que el handler lo emite."""
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()
        cid = _conversation_id_de_consulta_a(
            agente_simulado, rol="centralita", id_grupo="fenix",
        )
        receptor = _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid,
                cuerpo=_cuerpo_estado_agente(
                    "centralita_fenix@localhost", "libre",
                ),
            ),
        )
        await receptor.run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        registro = next(
            e for e in (await resp.json())["estados_agentes"]
            if e["grupo"] == "fenix" and e["rol"] == "centralita"
        )
        # Debe parsear como datetime sin lanzar excepción.
        datetime.fromisoformat(registro["marca_temporal"])


# ─── Escenario 2: la queja del alumno (conversation_id desconocido) ────────

class TestRespuestaSinConsultaAbierta:
    """Reproduce el síntoma reportado por los grupos.

    Cuando los agentes del grupo responden con un ``conversation_id``
    que el supervisor no tiene en ``consultas_en_curso`` (por ejemplo,
    porque el grupo lo genera de cero en lugar de replicar el del
    ``query-ref`` original), el inform NO se interpreta como sondeo.
    El receptor lo trata como ``InformeResolucion`` → registra un
    warning y el estado JAMÁS llega a la pestaña, aunque el cuerpo del
    EstadoAgente sea perfectamente válido.

    Mensaje al alumno cuando esta prueba "pasa con su bug":
    "Tu agente sí envía un EstadoAgente correcto, pero tu respuesta
    debe replicar el ``conversation_id`` del ``query-ref`` recibido.
    Usa ``msg.make_reply()`` en SPADE: copia automáticamente las
    cabeceras incluyendo ``conversation_id``."
    """

    @pytest.mark.asyncio
    async def test_inform_con_cid_no_registrado_no_aparece(
        self, agente_simulado, cliente_panel_estados,
    ):
        # NO hay sondeo previo: consultas_en_curso queda vacío.
        assert agente_simulado.consultas_en_curso == {}

        # El agente responde con un CID que él mismo se inventó.
        respuesta = MensajeSimulado(
            performativa="inform",
            conversation_id="cid-inventado-por-el-grupo",
            cuerpo=_cuerpo_estado_agente(
                "bomberos_fenix@localhost", "libre",
            ),
        )
        receptor = _construir_receptor(agente_simulado, respuesta)
        await receptor.run()

        # La pestaña sigue vacía de estados.
        resp = await cliente_panel_estados.get("/supervisor/api/state")
        datos = await resp.json()
        assert datos["estados_agentes"] == []

        # Y queda traza diagnóstica en el log que verá el profesor.
        warnings = [
            ev for ev in agente_simulado.llamadas_eventos
            if ev["tipo"] == "warn"
        ]
        assert any(
            "conversation_id desconocido" in ev["detalle"]
            for ev in warnings
        )

    @pytest.mark.asyncio
    async def test_inform_con_cid_de_otro_sondeo_finalizado(
        self, agente_simulado, cliente_panel_estados,
    ):
        """Caso menos obvio: un agente lento que responde dos veces.

        El primer inform consume la consulta; el segundo (con el mismo
        cid) ya no la encuentra y se trata como InformeResolucion.
        Esto puede ocurrir si el grupo cachea respuestas o tiene un
        bucle que reenvía. Verificamos que el segundo no contamina la
        pestaña.
        """
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()
        cid = _conversation_id_de_consulta_a(
            agente_simulado, rol="sanitario", id_grupo="olivar42",
        )

        # Primera respuesta: consume la consulta y asienta el estado.
        await _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid,
                cuerpo=_cuerpo_estado_agente(
                    "sanitario_olivar42@localhost", "libre",
                ),
            ),
        ).run()
        # Segunda respuesta con el mismo cid (duplicada por el grupo).
        await _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid,
                cuerpo=_cuerpo_estado_agente(
                    "sanitario_olivar42@localhost", "ocupado",
                ),
            ),
        ).run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        datos = await resp.json()
        registros = [
            e for e in datos["estados_agentes"]
            if e["grupo"] == "olivar42" and e["rol"] == "sanitario"
        ]
        # El primer estado quedó asentado y nadie lo ha sobrescrito.
        assert len(registros) == 1
        assert registros[0]["estado"] == "libre"


# ─── Escenario 3: varios roles del mismo grupo coexisten ───────────────────

class TestVariosRolesPorGrupo:
    """La pestaña debe mostrar todos los roles que han respondido.

    Si un grupo arranca cuatro de los cinco roles (p. ej. omite el
    municipal por simplicidad), la pestaña debe reflejar los cuatro
    presentes y el quinto ausente. Los grupos suelen comprobar
    visualmente esto antes de la corrección.
    """

    @pytest.mark.asyncio
    async def test_cuatro_roles_responden_y_aparecen_los_cuatro(
        self, agente_simulado, cliente_panel_estados,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()

        roles_que_responden = (
            "centralita", "bomberos", "sanitario", "policia",
        )
        for rol in roles_que_responden:
            cid = _conversation_id_de_consulta_a(
                agente_simulado, rol=rol, id_grupo="fenix",
            )
            await _construir_receptor(
                agente_simulado,
                MensajeSimulado(
                    performativa="inform", conversation_id=cid,
                    cuerpo=_cuerpo_estado_agente(
                        f"{rol}_fenix@localhost", "libre",
                    ),
                ),
            ).run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        datos = await resp.json()
        roles_visibles = {
            e["rol"]
            for e in datos["estados_agentes"]
            if e["grupo"] == "fenix"
        }
        assert roles_visibles == set(roles_que_responden)
        # El rol "municipal" no respondió: no debe aparecer.
        assert "municipal" not in roles_visibles


# ─── Escenario 4: un nuevo sondeo sobrescribe el estado anterior ───────────

class TestSobrescrituraEntreSondeos:
    """En sondeos sucesivos, la pestaña refleja el estado más reciente.

    Si el primer ciclo registra "libre" y el segundo "ocupado", la
    pestaña sólo debe mostrar "ocupado". Los grupos que cachean su
    estado y no lo actualizan provocan que esta prueba siga viendo el
    primero — lo cual es correcto desde el punto de vista del
    supervisor, pero un mal indicio del comportamiento del grupo.
    """

    @pytest.mark.asyncio
    async def test_segundo_estado_sustituye_al_primero(
        self, agente_simulado, cliente_panel_estados,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()

        # ─ Primer ciclo: "libre".
        await sondeo.run()
        cid_1 = _conversation_id_de_consulta_a(
            agente_simulado, rol="bomberos", id_grupo="fenix",
        )
        await _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid_1,
                cuerpo=_cuerpo_estado_agente(
                    "bomberos_fenix@localhost", "libre",
                ),
            ),
        ).run()

        # ─ Segundo ciclo: "ocupado". El sondeo genera un cid nuevo.
        await sondeo.run()
        cid_2 = _conversation_id_de_consulta_a(
            agente_simulado, rol="bomberos", id_grupo="fenix",
        )
        # `cid_2` es distinto: la consulta del primer ciclo ya no
        # está en `consultas_en_curso` (la consumió el inform anterior).
        assert cid_2 != cid_1

        await _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid_2,
                cuerpo=_cuerpo_estado_agente(
                    "bomberos_fenix@localhost",
                    "ocupado",
                    emergencia_actual="EM-100",
                ),
            ),
        ).run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        registros = [
            e for e in (await resp.json())["estados_agentes"]
            if e["grupo"] == "fenix" and e["rol"] == "bomberos"
        ]
        # Sigue habiendo una sola entrada por (grupo, rol).
        assert len(registros) == 1
        assert registros[0]["estado"] == "ocupado"
        assert registros[0]["emergencia_actual"] == "EM-100"


# ─── Escenario 5: cuerpo inválido del EstadoAgente ─────────────────────────

class TestCuerpoEstadoInvalido:
    """Si el grupo manda un cuerpo no parseable, la pestaña no muestra nada.

    El receptor consume la consulta (sabe que era nuestra) pero no
    asienta el estado, y deja un warning en el log para que el
    profesor pueda diagnosticar al grupo.

    Mensaje al alumno cuando esta prueba "pasa con su bug":
    "El supervisor recibe tu inform pero rechaza el cuerpo. Verifica
    que serializas con ``EstadoAgente(...).model_dump_json()`` y no a
    mano: faltar un campo ``required`` o usar un valor fuera del
    esquema invalida el mensaje entero."
    """

    @pytest.mark.asyncio
    async def test_json_no_parseable_no_asienta_estado(
        self, agente_simulado, cliente_panel_estados,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()
        cid = _conversation_id_de_consulta_a(
            agente_simulado, rol="policia", id_grupo="fenix",
        )

        await _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid,
                cuerpo="{esto no es json válido",
            ),
        ).run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        datos = await resp.json()
        assert all(
            not (e["grupo"] == "fenix" and e["rol"] == "policia")
            for e in datos["estados_agentes"]
        )
        # El warning del sondeo está en el log para diagnóstico.
        assert any(
            ev["de"] == "sondeo" and "EstadoAgente inválido" in ev["detalle"]
            for ev in agente_simulado.llamadas_eventos
        )

    @pytest.mark.asyncio
    async def test_falta_campo_required_no_asienta_estado(
        self, agente_simulado, cliente_panel_estados,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()
        cid = _conversation_id_de_consulta_a(
            agente_simulado, rol="municipal", id_grupo="olivar42",
        )

        # `estado` es obligatorio en EstadoAgente; lo omitimos.
        cuerpo_invalido = json.dumps({
            "tipo_mensaje": "estado_agente",
            "agente": "municipal_olivar42@localhost",
            # sin "estado"
            "detalle": "olvidé el campo required",
        })
        await _construir_receptor(
            agente_simulado,
            MensajeSimulado(
                performativa="inform", conversation_id=cid,
                cuerpo=cuerpo_invalido,
            ),
        ).run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        datos = await resp.json()
        assert all(
            not (e["grupo"] == "olivar42" and e["rol"] == "municipal")
            for e in datos["estados_agentes"]
        )


# ─── Escenario 6: aislamiento entre grupos ─────────────────────────────────

class TestAislamientoEntreGrupos:
    """El estado de un agente del grupo A no se atribuye al grupo B.

    Detecta una clase peligrosa de bug: si la clave del diccionario
    ``estados_agentes`` se construye sólo por ``rol`` (sin grupo), la
    respuesta de "bomberos" del grupo A sobrescribiría la de
    "bomberos" del grupo B y la pestaña mostraría datos cruzados. La
    clave correcta es ``(grupo, rol)``.
    """

    @pytest.mark.asyncio
    async def test_bomberos_de_dos_grupos_coexisten(
        self, agente_simulado, cliente_panel_estados,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()

        for id_grupo, estado in (
            ("fenix", "libre"),
            ("olivar42", "ocupado"),
        ):
            cid = _conversation_id_de_consulta_a(
                agente_simulado, rol="bomberos", id_grupo=id_grupo,
            )
            await _construir_receptor(
                agente_simulado,
                MensajeSimulado(
                    performativa="inform", conversation_id=cid,
                    cuerpo=_cuerpo_estado_agente(
                        f"bomberos_{id_grupo}@localhost", estado,
                    ),
                ),
            ).run()

        resp = await cliente_panel_estados.get("/supervisor/api/state")
        registros = {
            e["grupo"]: e["estado"]
            for e in (await resp.json())["estados_agentes"]
            if e["rol"] == "bomberos"
        }
        assert registros == {"fenix": "libre", "olivar42": "ocupado"}


# ─── Escenario 7: el evento SSE llega al frontend ──────────────────────────

class TestNotificacionSSEEnVivo:
    """El frontend recibe un evento ``estado_agente`` por SSE.

    Es la pieza que faltaba en el flujo original: aunque el supervisor
    asentara el estado en ``estados_agentes`` y el endpoint
    ``/supervisor/api/state`` lo expusiera correctamente, el frontend
    no se enteraba en vivo (sólo al recargar). Este test consume el
    stream SSE real con un cliente aiohttp para verificar que ahora
    sí llega un evento ``estado_agente`` con la entrada actualizada.
    """

    @pytest.mark.asyncio
    async def test_evento_estado_agente_llega_al_stream(
        self, agente_simulado, cliente_panel_estados,
    ):
        # Abrimos el stream antes de empujar el estado para no
        # perdernos el evento; el primer "state" inicial lo
        # descartamos para quedarnos sólo con el incremento.
        async with cliente_panel_estados.get(
            "/supervisor/api/stream",
        ) as stream:
            assert stream.status == 200
            # Prepara la consulta y dispara el procesamiento del
            # estado en una tarea para que el bucle SSE siga corriendo.
            sondeo = _construir_sondeo(agente_simulado)
            await sondeo.on_start()
            await sondeo.run()
            cid = _conversation_id_de_consulta_a(
                agente_simulado, rol="bomberos", id_grupo="fenix",
            )
            await _construir_receptor(
                agente_simulado,
                MensajeSimulado(
                    performativa="inform", conversation_id=cid,
                    cuerpo=_cuerpo_estado_agente(
                        "bomberos_fenix@localhost",
                        estado="ocupado",
                        emergencia_actual="EM-77",
                    ),
                ),
            ).run()

            # Lee del stream hasta encontrar un evento estado_agente
            # o hasta agotar un tope razonable de líneas (el primer
            # evento "state" inicial puede consumir varios fragmentos).
            evento_actual = None
            datos_actuales: list[str] = []
            estado_agente_visto = None
            for _ in range(200):
                linea_raw = await asyncio.wait_for(
                    stream.content.readline(), timeout=2.0,
                )
                if not linea_raw:
                    break
                linea = linea_raw.decode("utf-8").rstrip("\n")
                if linea.startswith("event:"):
                    evento_actual = linea.split(":", 1)[1].strip()
                    datos_actuales = []
                elif linea.startswith("data:"):
                    datos_actuales.append(linea.split(":", 1)[1].lstrip())
                elif linea == "" and evento_actual == "estado_agente":
                    estado_agente_visto = json.loads(
                        "".join(datos_actuales),
                    )
                    break
                elif linea == "":
                    evento_actual = None

            assert estado_agente_visto is not None, (
                "No llegó ningún evento SSE 'estado_agente' tras "
                "asentar el estado en el supervisor."
            )
            assert estado_agente_visto["grupo"] == "fenix"
            assert estado_agente_visto["rol"] == "bomberos"
            assert estado_agente_visto["estado"] == "ocupado"
            assert estado_agente_visto["emergencia_actual"] == "EM-77"

    @pytest.mark.asyncio
    async def test_estado_invalido_no_emite_estado_agente_en_stream(
        self, agente_simulado, cliente_panel_estados,
    ):
        """Si el cuerpo no parsea, el frontend no recibe basura."""
        async with cliente_panel_estados.get(
            "/supervisor/api/stream",
        ) as stream:
            assert stream.status == 200
            sondeo = _construir_sondeo(agente_simulado)
            await sondeo.on_start()
            await sondeo.run()
            cid = _conversation_id_de_consulta_a(
                agente_simulado, rol="policia", id_grupo="olivar42",
            )
            await _construir_receptor(
                agente_simulado,
                MensajeSimulado(
                    performativa="inform", conversation_id=cid,
                    cuerpo="{json malformado",
                ),
            ).run()

            # Damos un margen pequeño para que cualquier evento
            # incorrecto se publique antes de cerrar el stream.
            evento_actual = None
            estado_agente_visto = False
            try:
                for _ in range(40):
                    linea = (
                        await asyncio.wait_for(
                            stream.content.readline(), timeout=0.4,
                        )
                    ).decode("utf-8").rstrip("\n")
                    if linea.startswith("event:"):
                        evento_actual = linea.split(":", 1)[1].strip()
                        if evento_actual == "estado_agente":
                            estado_agente_visto = True
                            break
            except asyncio.TimeoutError:
                pass

            assert not estado_agente_visto


# ─── Limpieza simétrica del suscriptor SSE (hallazgo H2) ───────────────────

class TestLimpiezaSuscriptorSSE:
    """H2 · El manejador SSE retira siempre la cola al cerrar la conexión.

    Antes del arreglo, el alta del suscriptor (``append`` a
    ``_suscriptores_sse``) ocurría fuera del bloque ``try/finally``
    encargado de limpiar la cola. Si el primer envío (o cualquier
    paso intermedio) lanzaba una excepción no contemplada, la cola
    quedaba registrada para siempre y ``notificar_sse`` perdía
    tiempo depositando eventos en una cola sin consumidor. Tras
    el arreglo, un único bloque ``try/finally`` cubre todo el
    ciclo de vida del suscriptor.

    Escenarios cubiertos:

    - ``test_excepcion_inesperada_no_deja_cola_huerfana``: se
      sustituye dinámicamente ``StreamResponse.write`` para forzar
      un ``RuntimeError`` en el primer envío de un cliente real
      conectado a ``/supervisor/api/stream``. Tras cerrar la
      conexión, la lista ``_suscriptores_sse`` queda vacía: el
      bloque ``finally`` simétrico ejecutó la limpieza incluso
      ante un tipo de excepción que el código original no
      contemplaba.
    """

    @pytest.mark.asyncio
    async def test_excepcion_inesperada_no_deja_cola_huerfana(
        self, agente_simulado, monkeypatch, aiohttp_client,
    ):
        """Forzamos un fallo en `_construir_estado` (json.dumps) y
        verificamos que la lista de suscriptores queda vacía tras
        cerrar la conexión."""
        from aiohttp import web as _web

        from agente_profesor.web import handlers as _h

        # Estado inicial: lista de suscriptores limpia.
        _h._suscriptores_sse.clear()

        # Forzamos que el primer write falle con un TypeError. El
        # nuevo handler debe atraparlo (vía finally) y desregistrar.
        contador_writes = {"n": 0}
        write_original = _web.StreamResponse.write

        async def _write_fallido(self, data):
            contador_writes["n"] += 1
            if contador_writes["n"] == 1:
                raise RuntimeError("fallo simulado en el primer write")
            return await write_original(self, data)

        monkeypatch.setattr(_web.StreamResponse, "write", _write_fallido)

        app = _web.Application()
        _h.registrar_rutas(app)
        app["agente"] = agente_simulado
        app["modo"] = "activo"
        cliente = await aiohttp_client(app)

        # El handler lanzará RuntimeError al primer write; aiohttp lo
        # registra como error 500 y cierra la conexión. El cliente
        # observa un payload incompleto. Lo importante es que el
        # `try/finally` del handler se haya ejecutado antes de que la
        # excepción saliera del handler.
        try:
            async with cliente.get("/supervisor/api/stream") as stream:
                try:
                    await asyncio.wait_for(
                        stream.content.read(), timeout=1.0,
                    )
                except (asyncio.TimeoutError, Exception):
                    pass
        except Exception:
            # ClientPayloadError esperado al fallar el handler; no
            # condiciona la aserción siguiente.
            pass

        # Tras la conexión, la cola NO debe seguir registrada.
        assert _h._suscriptores_sse == [], (
            "La cola SSE quedó huérfana en `_suscriptores_sse` tras "
            "una excepción inesperada — el `try/finally` no es "
            "simétrico."
        )
