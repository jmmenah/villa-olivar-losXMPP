"""Tests del ``InyectorIncidentesBehaviour``.

Verifican el flujo de inyección manual y el round-robin del modo
automático sin arrancar SPADE: se construye una instancia del
behaviour, se le asigna el agente simulado y se sustituye el método
``send`` por una corrutina que captura los mensajes enviados.
"""
from __future__ import annotations

import json
from typing import List
from unittest.mock import AsyncMock

import pytest

from agente_profesor.comportamientos.inyector import (
    ONTOLOGIA_EMERGENCIAS,
    PROTOCOLO_INYECCION,
    TIPO_MENSAJE_INYECCION,
    InyectorIncidentesBehaviour,
)
from agente_profesor.escenarios import (
    claves_escenarios,
    construir_id_emergencia,
)
from agente_profesor.seguimientos import EstadoSeguimiento


# ─── Helper de instanciación ───────────────────────────────────────────────

def _construir_behaviour(agente, period: float = 30.0) -> InyectorIncidentesBehaviour:
    """Construye el behaviour y le asigna el agente simulado.

    Replica el patrón usado en TicTacToe (``test_supervisor_behaviours.py``):
    se llama a ``on_start`` manualmente para inicializar el estado
    interno y se reemplaza ``send`` por un ``AsyncMock``.
    """
    behaviour = InyectorIncidentesBehaviour(period=period)
    behaviour.agent = agente
    behaviour.send = AsyncMock()
    return behaviour


# ─── Inyección manual a un grupo conocido ──────────────────────────────────

class TestInyeccionManual:
    """``inyectar_a_grupo`` envía un request y crea un seguimiento."""

    @pytest.mark.asyncio
    async def test_envia_request_al_jid_de_la_centralita(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        seguimiento = await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        assert seguimiento is not None
        # Comprobar que se ha llamado a send con un mensaje cuyo
        # destinatario es el jid_centralita del grupo.
        assert behaviour.send.await_count == 1
        mensaje_enviado = behaviour.send.await_args.args[0]
        assert mensaje_enviado.to == "centralita_fenix@localhost"

    @pytest.mark.asyncio
    async def test_metadatos_fipa_acl_son_los_esperados(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        mensaje = behaviour.send.await_args.args[0]
        # SPADE almacena las metadatas con set_metadata; las
        # recuperamos accediendo al diccionario interno (`metadata`).
        meta = mensaje.metadata
        assert meta["performative"] == "request"
        assert meta["protocol"] == PROTOCOLO_INYECCION
        assert meta["ontology"] == ONTOLOGIA_EMERGENCIAS
        assert meta["language"] == "json-pydantic"

    @pytest.mark.asyncio
    async def test_conversation_id_es_el_id_emergencia(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        seguimiento = await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        mensaje = behaviour.send.await_args.args[0]
        assert mensaje.metadata["conversation_id"] == seguimiento.id_emergencia

    @pytest.mark.asyncio
    async def test_cuerpo_del_request_es_json_valido(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        mensaje = behaviour.send.await_args.args[0]
        cuerpo = json.loads(mensaje.body)
        assert cuerpo["tipo_mensaje"] == TIPO_MENSAJE_INYECCION
        assert cuerpo["tipo_emergencia"] == "incendio"
        assert cuerpo["prioridad"] == "alta"
        assert cuerpo["id_emergencia"] == construir_id_emergencia(
            "incendio_alta",
        )

    @pytest.mark.asyncio
    async def test_seguimiento_creado_queda_en_envio(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        seguimiento = await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        assert seguimiento.estado == EstadoSeguimiento.ENVIADO
        # El supervisor recibió la transición PREPARADO + ENVIADO.
        assert seguimiento in agente_simulado.llamadas_seguimientos

    @pytest.mark.asyncio
    async def test_evento_request_se_registra_en_log(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        tipos = [e["tipo"] for e in agente_simulado.llamadas_eventos]
        assert "request" in tipos


# ─── Validaciones de error ─────────────────────────────────────────────────

class TestValidacionesError:
    """``inyectar_a_grupo`` rechaza grupos y escenarios desconocidos."""

    @pytest.mark.asyncio
    async def test_grupo_desconocido_devuelve_none(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        resultado = await behaviour.inyectar_a_grupo(
            id_grupo="grupo_que_no_existe",
        )
        assert resultado is None
        assert behaviour.send.await_count == 0

    @pytest.mark.asyncio
    async def test_escenario_desconocido_devuelve_none(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        resultado = await behaviour.inyectar_a_grupo(
            id_grupo="fenix",
            clave_escenario="incendio_imposible_999",
        )
        assert resultado is None
        assert behaviour.send.await_count == 0


# ─── Modo automático y round-robin ─────────────────────────────────────────

class TestModoAutomatico:
    """En modo automático, cada disparo elige un grupo distinto."""

    @pytest.mark.asyncio
    async def test_run_en_modo_manual_no_inyecta(
        self, agente_simulado,
    ):
        # Por defecto el agente_simulado tiene automatica=False.
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()
        await behaviour.run()
        assert behaviour.send.await_count == 0

    @pytest.mark.asyncio
    async def test_round_robin_recorre_los_grupos(
        self, agente_simulado,
    ):
        # Activar modo automático y reducir el catálogo a una clave
        # para que el escenario sea predecible.
        agente_simulado.config_supervisor["inyeccion"]["automatica"] = True
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        await behaviour.run()
        await behaviour.run()
        # Dos disparos: dos mensajes, uno a cada grupo.
        destinatarios = [
            llamada.args[0].to
            for llamada in behaviour.send.await_args_list
        ]
        assert set(destinatarios) == {
            "centralita_fenix@localhost",
            "centralita_olivar42@localhost",
        }

    @pytest.mark.asyncio
    async def test_run_sin_grupos_no_inyecta(
        self, agente_simulado,
    ):
        agente_simulado.grupos = []
        agente_simulado.config_supervisor["inyeccion"]["automatica"] = True
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()
        await behaviour.run()
        assert behaviour.send.await_count == 0


# ─── Idempotencia de inyecciones (hallazgo H5) ─────────────────────────────

class TestIdempotenciaInyeccion:
    """H5 · Una segunda inyección del mismo escenario activo no se reenvía.

    El identificador de emergencia se deriva de la clave del
    escenario con un algoritmo determinista (UUID v5), así que dos
    inyecciones consecutivas del mismo escenario producen el mismo
    identificador. Si la primera sigue en un estado no terminal
    (PREPARADO, ENVIADO o ACEPTADO), no se reenvía el mensaje al
    grupo: sería una notificación duplicada. Sí se deja un aviso
    en el registro para que el profesor pueda detectarlo.

    Escenarios cubiertos:

    - ``test_segunda_inyeccion_misma_clave_no_reenvia_al_grupo``:
      dos llamadas seguidas con la misma clave de escenario al
      mismo grupo producen un único mensaje XMPP y un único
      seguimiento (la segunda llamada devuelve el mismo objeto
      que la primera). Aparece un aviso con la palabra
      "duplicada" en el registro.
    - ``test_reinyeccion_tras_estado_terminal_si_se_permite``: si
      el seguimiento previo está cerrado (estado RESUELTO), una
      segunda inyección sí se procesa y envía otro mensaje. El
      escenario está acabado y puede repetirse legítimamente.
    """

    @pytest.mark.asyncio
    async def test_segunda_inyeccion_misma_clave_no_reenvia_al_grupo(
        self, agente_simulado,
    ):
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        primera = await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        assert primera is not None
        assert behaviour.send.await_count == 1

        # Segunda inyección con la misma clave: id_emergencia idéntico,
        # primer seguimiento aún en estado no terminal (ENVIADO).
        segunda = await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        # El behaviour devuelve el seguimiento existente en lugar de
        # crear otro. No se ha enviado un nuevo mensaje.
        assert segunda is primera
        assert behaviour.send.await_count == 1
        warns = [
            ev for ev in agente_simulado.llamadas_eventos
            if ev["tipo"] == "warn" and "duplicada" in ev["detalle"]
        ]
        assert len(warns) == 1

    @pytest.mark.asyncio
    async def test_reinyeccion_tras_estado_terminal_si_se_permite(
        self, agente_simulado,
    ):
        """Cuando el seguimiento previo está cerrado, sí se permite."""
        behaviour = _construir_behaviour(agente_simulado)
        await behaviour.on_start()

        primera = await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        # Marcamos el seguimiento como RESUELTO (terminal).
        primera.estado = EstadoSeguimiento.RESUELTO

        await behaviour.inyectar_a_grupo(
            id_grupo="fenix", clave_escenario="incendio_alta",
        )
        # Sí se reenvía: dos mensajes en total, no un duplicado
        # ignorado. (El segundo machaca el seguimiento previo, lo cual
        # es lo razonable cuando el primero ya está cerrado.)
        assert behaviour.send.await_count == 2
