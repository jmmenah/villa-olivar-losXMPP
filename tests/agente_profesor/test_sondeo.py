"""Tests del ``SondeoEstadoBehaviour``.

Verifican que cada disparo emite un mensaje ``query-ref`` por cada
combinación (grupo, rol) y que ``procesar_estado_agente_recibido``
asienta en ``estados_agentes`` los datos del rol consultado.
"""
from __future__ import annotations

import json
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from agente_profesor.comportamientos.sondeo import (
    ROLES_POR_DEFECTO,
    SondeoEstadoBehaviour,
    procesar_estado_agente_recibido,
)


def _construir_sondeo(agente, period: float = 15.0) -> SondeoEstadoBehaviour:
    behaviour = SondeoEstadoBehaviour(period=period)
    behaviour.agent = agente
    behaviour.send = AsyncMock()
    return behaviour


# ─── Disparo periódico ─────────────────────────────────────────────────────

class TestDisparoPeriodico:
    """Cada disparo emite un mensaje por (grupo, rol)."""

    @pytest.mark.asyncio
    async def test_envia_un_mensaje_por_rol_y_grupo(
        self, agente_simulado,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()

        # 2 grupos × 5 roles por defecto = 10 mensajes.
        esperados = len(agente_simulado.grupos) * len(ROLES_POR_DEFECTO)
        assert sondeo.send.await_count == esperados

    @pytest.mark.asyncio
    async def test_jid_destino_sigue_la_convencion(
        self, agente_simulado,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()

        destinatarios = {
            llamada.args[0].to
            for llamada in sondeo.send.await_args_list
        }
        # bomberos_fenix@localhost, sanitario_fenix@localhost, etc.
        assert "bomberos_fenix@localhost" in destinatarios
        assert "centralita_olivar42@localhost" in destinatarios

    @pytest.mark.asyncio
    async def test_consulta_se_registra_en_consultas_en_curso(
        self, agente_simulado,
    ):
        sondeo = _construir_sondeo(agente_simulado)
        await sondeo.on_start()
        await sondeo.run()

        assert len(agente_simulado.consultas_en_curso) > 0
        # Cada consulta tiene rol, grupo y jid_destino.
        primera = next(iter(agente_simulado.consultas_en_curso.values()))
        assert "rol" in primera
        assert "grupo" in primera
        assert "jid_destino" in primera


# ─── Procesado de respuestas ──────────────────────────────────────────────

class TestProcesarEstado:
    """``procesar_estado_agente_recibido`` actualiza la tabla."""

    def test_estado_valido_se_almacena(self, agente_simulado):
        # Inserta una consulta abierta como si el sondeo la hubiera
        # disparado.
        agente_simulado.consultas_en_curso["sondeo-123"] = {
            "rol": "bomberos",
            "grupo": "fenix",
            "jid_destino": "bomberos_fenix@localhost",
            "instante_envio": datetime.now(),
        }
        cuerpo = json.dumps({
            "tipo_mensaje": "estado_agente",
            "agente": "bomberos_fenix@localhost",
            "estado": "ocupado",
            "emergencia_actual": "id-99",
            "detalle": "Camión en escena",
        })
        consumido = procesar_estado_agente_recibido(
            agente_simulado, "sondeo-123", cuerpo,
        )
        assert consumido is True
        clave = ("fenix", "bomberos")
        assert clave in agente_simulado.estados_agentes
        registro = agente_simulado.estados_agentes[clave]
        assert registro["estado"] == "ocupado"
        assert registro["latencia_ms"] >= 0

    def test_conversation_id_no_abierto_devuelve_falso(
        self, agente_simulado,
    ):
        consumido = procesar_estado_agente_recibido(
            agente_simulado, "no-existe", "{}",
        )
        assert consumido is False

    def test_estado_invalido_consume_pero_no_almacena(
        self, agente_simulado,
    ):
        agente_simulado.consultas_en_curso["sondeo-x"] = {
            "rol": "bomberos",
            "grupo": "fenix",
            "jid_destino": "bomberos_fenix@localhost",
            "instante_envio": datetime.now(),
        }
        consumido = procesar_estado_agente_recibido(
            agente_simulado, "sondeo-x", "{esto no es json válido",
        )
        # La consulta se consumió (era nuestra) pero el estado es
        # inválido → no se asienta.
        assert consumido is True
        assert ("fenix", "bomberos") not in agente_simulado.estados_agentes


# ─── Notificación SSE al panel ─────────────────────────────────────────────

class TestNotificacionSSE:
    """``procesar_estado_agente_recibido`` empuja un evento SSE.

    Sin esta notificación, la pestaña "Estados de agentes" sólo se
    actualiza al recargar la página: ``registrar_evento`` emite "log"
    pero el frontend no re-renderiza la tabla de estados al recibirlo.
    """

    def test_estado_valido_emite_evento_estado_agente(
        self, agente_simulado, monkeypatch,
    ):
        """El evento SSE lleva `tipo == "estado_agente"` y la entrada."""
        eventos_capturados: list[tuple[str, dict]] = []

        def _captura(tipo: str, datos: dict) -> None:
            eventos_capturados.append((tipo, datos))

        monkeypatch.setattr(
            "agente_profesor.comportamientos.sondeo.notificar_sse",
            _captura,
        )

        agente_simulado.consultas_en_curso["sondeo-sse"] = {
            "rol": "bomberos",
            "grupo": "fenix",
            "jid_destino": "bomberos_fenix@localhost",
            "instante_envio": datetime.now(),
        }
        cuerpo = json.dumps({
            "tipo_mensaje": "estado_agente",
            "agente": "bomberos_fenix@localhost",
            "estado": "ocupado",
            "emergencia_actual": "EM-01",
            "detalle": "Camión B-12 en escena",
        })
        procesar_estado_agente_recibido(
            agente_simulado, "sondeo-sse", cuerpo,
        )

        # Exactamente una notificación SSE de tipo `estado_agente`,
        # con todos los campos que la pestaña necesita.
        notificaciones = [
            datos for tipo, datos in eventos_capturados
            if tipo == "estado_agente"
        ]
        assert len(notificaciones) == 1
        entrada = notificaciones[0]
        assert entrada["grupo"] == "fenix"
        assert entrada["rol"] == "bomberos"
        assert entrada["estado"] == "ocupado"
        assert entrada["emergencia_actual"] == "EM-01"
        assert entrada["jid"] == "bomberos_fenix@localhost"
        assert entrada["latencia_ms"] >= 0
        # Y queda asentada en estados_agentes igual que antes.
        assert ("fenix", "bomberos") in agente_simulado.estados_agentes

    def test_estado_invalido_no_emite_evento_estado_agente(
        self, agente_simulado, monkeypatch,
    ):
        """Si el cuerpo no parsea, NO se emite la notificación SSE."""
        eventos_capturados: list[str] = []
        monkeypatch.setattr(
            "agente_profesor.comportamientos.sondeo.notificar_sse",
            lambda tipo, datos: eventos_capturados.append(tipo),
        )

        agente_simulado.consultas_en_curso["sondeo-malo"] = {
            "rol": "bomberos",
            "grupo": "fenix",
            "jid_destino": "bomberos_fenix@localhost",
            "instante_envio": datetime.now(),
        }
        procesar_estado_agente_recibido(
            agente_simulado, "sondeo-malo", "{json malformado",
        )

        assert "estado_agente" not in eventos_capturados


# ─── Caducidad de consultas (hallazgo H1) ──────────────────────────────────

class TestPurgaConsultasCaducadas:
    """H1 · Las consultas sin respuesta no se acumulan en memoria.

    Si un agente del grupo nunca responde a un sondeo, su entrada
    queda olvidada en ``consultas_en_curso``. Antes del arreglo,
    ese diccionario crecía sin límite con el tiempo de ejecución
    (problema clásico de fuga de memoria). Tras el arreglo, cada
    ciclo del sondeo elimina las entradas cuya antigüedad supera
    ``period × FACTOR_CADUCIDAD_CONSULTA``.

    Escenarios cubiertos:

    - ``test_consultas_viejas_se_purgan_en_proximo_run``: con un
      período de 10 segundos y una consulta inyectada con marca
      de envío de hace 40 segundos, el siguiente ciclo la elimina
      y registra un aviso que menciona el rol y el grupo del
      agente que no respondió. Una consulta hermana reciente
      (recién enviada) sobrevive intacta.
    - ``test_consultas_recientes_no_se_purgan``: una consulta
      dentro del plazo (recién enviada) sobrevive al ciclo de
      limpieza. Esta prueba evita falsos positivos: la poda no
      debe tocar consultas dentro del plazo razonable de
      respuesta.
    """

    @pytest.mark.asyncio
    async def test_consultas_viejas_se_purgan_en_proximo_run(
        self, agente_simulado,
    ):
        from datetime import timedelta as _timedelta

        sondeo = _construir_sondeo(agente_simulado, period=10.0)
        await sondeo.on_start()

        # Inyectamos una consulta "vieja" (40 s atrás) y otra reciente.
        agente_simulado.consultas_en_curso["sondeo-vieja"] = {
            "rol": "bomberos",
            "grupo": "fenix",
            "jid_destino": "bomberos_fenix@localhost",
            "instante_envio": datetime.now() - _timedelta(seconds=40),
        }
        agente_simulado.consultas_en_curso["sondeo-reciente"] = {
            "rol": "policia",
            "grupo": "fenix",
            "jid_destino": "policia_fenix@localhost",
            "instante_envio": datetime.now(),
        }

        await sondeo.run()

        assert "sondeo-vieja" not in agente_simulado.consultas_en_curso
        assert "sondeo-reciente" in agente_simulado.consultas_en_curso
        # La purga deja un evento warn con el rol/grupo del caducado.
        warns = [
            ev for ev in agente_simulado.llamadas_eventos
            if ev["tipo"] == "warn" and "Consulta caducada" in ev["detalle"]
        ]
        assert len(warns) == 1
        assert "bomberos_fenix" in warns[0]["detalle"]

    @pytest.mark.asyncio
    async def test_consultas_recientes_no_se_purgan(
        self, agente_simulado,
    ):
        sondeo = _construir_sondeo(agente_simulado, period=10.0)
        await sondeo.on_start()

        agente_simulado.consultas_en_curso["sondeo-1"] = {
            "rol": "bomberos",
            "grupo": "fenix",
            "jid_destino": "bomberos_fenix@localhost",
            "instante_envio": datetime.now(),
        }

        await sondeo.run()
        # No se elimina la consulta reciente; sigue presente además
        # de las nuevas que dispara el sondeo en el run.
        assert "sondeo-1" in agente_simulado.consultas_en_curso
