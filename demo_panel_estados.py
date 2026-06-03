"""Demo en vivo de la pestaña "Estados de agentes" del panel del supervisor.

Levanta el dashboard web sin XMPP y, en segundo plano, simula ciclos
de sondeo de estados: en cada ciclo elige un (grupo, rol), abre la
consulta correspondiente en ``consultas_en_curso`` y entrega un
``EstadoAgente`` válido al procesador del receptor. La pestaña
"Estados de agentes" debería reflejar el nuevo dato sin recargar la
página, gracias al evento SSE ``state`` que se empuja al final de
cada ciclo.

Sirve como verificación visual de los tests de integración y como
banco para reproducir manualmente el síntoma reportado por los
grupos.

Uso::

    python demo_panel_estados.py                # 5 s entre eventos
    python demo_panel_estados.py --intervalo 2  # más rápido
    python demo_panel_estados.py --duracion 60  # corte automático

Abre http://localhost:10100/supervisor en el navegador para observar.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import signal
import sys
import uuid
import webbrowser
from collections import deque
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from aiohttp import web

from agente_profesor.comportamientos.sondeo import (
    procesar_estado_agente_recibido,
)
from agente_profesor.web.handlers import (
    notificar_sse,
    registrar_rutas,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("demo_panel_estados")


# ─── Constantes simbólicas ──────────────────────────────────────────────────

PUERTO_DEFECTO = 10100
INTERVALO_DEFECTO_S = 5.0
DURACION_DEFECTO_S = 0.0  # 0 = indefinido
RETARDO_APERTURA_NAVEGADOR_S = 0.6

# Cinco roles canónicos del sondeo (coincide con ROLES_POR_DEFECTO).
ROLES = ("centralita", "bomberos", "sanitario", "policia", "municipal")

# Estados posibles que se rotan para que el profesor vea cambios.
ESTADOS_POSIBLES = ("libre", "ocupado", "en_escena", "actuando")

# Identificadores de emergencia ficticios para alimentar el campo
# `emergencia_actual` cuando el estado deja de ser "libre".
IDS_EMERGENCIA_DEMO = (
    "EM-DEMO-101", "EM-DEMO-102", "EM-DEMO-103", "EM-DEMO-104",
)

DETALLES_POR_ESTADO = {
    "libre": "Sin actuación en curso.",
    "ocupado": "Asignado al incidente, preparando salida.",
    "en_escena": "Llegada confirmada al lugar del incidente.",
    "actuando": "Aplicando protocolo correspondiente.",
}


# ─── Construcción del agente simulado ──────────────────────────────────────

def construir_agente_simulado() -> SimpleNamespace:
    """Construye el namespace mínimo que consume el panel.

    Replica la API pública que esperan ``handler_state`` y
    ``procesar_estado_agente_recibido``: ``estados_agentes``,
    ``consultas_en_curso``, ``seguimientos``, ``log_eventos``,
    ``grupos``, ``modo``, ``es_agente_vivo`` y ``registrar_evento``.
    """
    grupos = [
        {
            "id": "fenix",
            "nombre": "Equipo Fénix",
            "jid_centralita": "centralita_fenix@localhost",
            "descripcion": "Grupo de demostración A.",
        },
        {
            "id": "olivar42",
            "nombre": "Equipo Olivar 42",
            "jid_centralita": "centralita_olivar42@localhost",
            "descripcion": "Grupo de demostración B.",
        },
    ]
    log_eventos: deque = deque(maxlen=200)

    def registrar_evento(tipo: str, origen: str, detalle: str) -> None:
        evento = {
            "ts": datetime.now().strftime("%H:%M:%S"),
            "tipo": tipo, "de": origen, "detalle": detalle,
        }
        log_eventos.appendleft(evento)
        notificar_sse("log", evento)

    agente = SimpleNamespace(
        jid="profesor_emergencias@(demo)",
        modo="activo",
        es_agente_vivo=True,
        grupos=grupos,
        seguimientos={},
        log_eventos=log_eventos,
        timeouts={
            "agree_segundos": 5,
            "informe_segundos": 180,
            "consulta_estado_segundos": 2,
        },
        estados_agentes={},
        consultas_en_curso={},
        almacen=None,
        ruta_db="",
        registrar_evento=registrar_evento,
        registrar_seguimiento=lambda seg: None,
    )
    return agente


# ─── Bucle de simulación de sondeos ────────────────────────────────────────

async def bucle_demo(
    agente: SimpleNamespace,
    intervalo_s: float,
    duracion_s: float,
    evento_parada: asyncio.Event,
) -> None:
    """Empuja periódicamente nuevos ``EstadoAgente`` al panel.

    En cada ciclo:
      1. Selecciona un (grupo, rol) de forma aleatoria.
      2. Decide un estado para él (con sesgo a transiciones realistas).
      3. Registra una consulta en ``consultas_en_curso`` con un
         ``conversation_id`` recién generado, simulando el ``query-ref``
         que habría enviado el ``SondeoEstadoBehaviour``.
      4. Llama a ``procesar_estado_agente_recibido`` con el cuerpo
         serializado, igual que haría el receptor real.
      5. Empuja un evento SSE ``state`` con el snapshot completo, para
         que el frontend refresque la pestaña sin recargar la página.
    """
    aleatorio = random.Random()
    instante_inicio = datetime.now()
    contador = 0
    while not evento_parada.is_set():
        contador += 1
        grupo = aleatorio.choice(agente.grupos)
        id_grupo = grupo["id"]
        rol = aleatorio.choice(ROLES)
        estado_seleccionado = _proximo_estado(
            agente.estados_agentes.get((id_grupo, rol), {}),
            aleatorio,
        )
        emergencia_actual = (
            aleatorio.choice(IDS_EMERGENCIA_DEMO)
            if estado_seleccionado != "libre"
            else None
        )

        cid = f"sondeo-demo-{uuid.uuid4()}"
        agente.consultas_en_curso[cid] = {
            "rol": rol,
            "grupo": id_grupo,
            "jid_destino": f"{rol}_{id_grupo}@localhost",
            "instante_envio": datetime.now(),
        }
        agente.registrar_evento(
            "query", "sondeo-demo",
            f"query-ref → {rol}_{id_grupo}@localhost (cid {cid[-6:]})",
        )

        # Simulamos un pequeño retardo de red entre la consulta y la
        # respuesta para que las latencias de la pestaña no salgan a 0
        # y se vean cambios visibles en el panel.
        await asyncio.sleep(min(0.3, intervalo_s / 4))

        cuerpo = json.dumps({
            "tipo_mensaje": "estado_agente",
            "agente": f"{rol}_{id_grupo}@localhost",
            "estado": estado_seleccionado,
            "emergencia_actual": emergencia_actual,
            "detalle": DETALLES_POR_ESTADO[estado_seleccionado],
        })
        # `procesar_estado_agente_recibido` ya empuja por sí mismo el
        # evento SSE "estado_agente" hacia el panel; la demo no necesita
        # añadir nada extra para que la pestaña se refresque en vivo.
        procesar_estado_agente_recibido(agente, cid, cuerpo)
        logger.info(
            "Tick %d: %s_%s → %s%s",
            contador, rol, id_grupo, estado_seleccionado,
            f" (em={emergencia_actual})" if emergencia_actual else "",
        )

        if duracion_s > 0:
            transcurrido = (
                datetime.now() - instante_inicio
            ).total_seconds()
            if transcurrido >= duracion_s:
                logger.info(
                    "Duración %.1fs alcanzada — deteniendo bucle.",
                    duracion_s,
                )
                evento_parada.set()
                break

        try:
            await asyncio.wait_for(
                evento_parada.wait(), timeout=intervalo_s,
            )
        except asyncio.TimeoutError:
            continue


def _proximo_estado(
    registro_actual: dict, aleatorio: random.Random,
) -> str:
    """Elige el próximo estado con un sesgo a transiciones razonables.

    Si no hay registro previo, empieza por "libre". Desde "libre"
    suele pasar a "ocupado"; desde "ocupado" a "en_escena", etc.
    Hay una pequeña probabilidad de salto aleatorio para que el
    profesor pueda ver cambios fuera de la cadena lineal.
    """
    estado_previo = registro_actual.get("estado", "")
    if not estado_previo:
        resultado = "libre"
    else:
        if aleatorio.random() < 0.2:
            resultado = aleatorio.choice(ESTADOS_POSIBLES)
        else:
            cadena = ("libre", "ocupado", "en_escena", "actuando", "libre")
            try:
                indice = cadena.index(estado_previo)
                resultado = cadena[(indice + 1) % len(cadena)]
            except ValueError:
                resultado = "libre"
    return resultado


# ─── Servidor web ──────────────────────────────────────────────────────────

async def arrancar_demo(
    puerto: int, intervalo_s: float, duracion_s: float,
    abrir_navegador: bool,
) -> None:
    """Arranca el dashboard y el bucle de simulación."""
    agente = construir_agente_simulado()

    app = web.Application()
    registrar_rutas(app)
    app["agente"] = agente
    app["modo"] = "activo"

    runner = web.AppRunner(app)
    await runner.setup()
    sitio = web.TCPSite(runner, "0.0.0.0", puerto)
    await sitio.start()

    url = f"http://localhost:{puerto}/supervisor"
    logger.info(
        "Demo lista en %s (intervalo: %.1fs, duración: %s)",
        url, intervalo_s,
        f"{duracion_s:.0f}s" if duracion_s > 0 else "indefinida",
    )

    evento_parada = asyncio.Event()
    bucle = asyncio.get_running_loop()
    if sys.platform != "win32":
        bucle.add_signal_handler(signal.SIGINT, evento_parada.set)
        bucle.add_signal_handler(signal.SIGTERM, evento_parada.set)
    else:
        signal.signal(
            signal.SIGINT,
            lambda *_: bucle.call_soon_threadsafe(evento_parada.set),
        )

    if abrir_navegador:
        bucle.call_later(
            RETARDO_APERTURA_NAVEGADOR_S, lambda: webbrowser.open(url),
        )

    tarea_demo = asyncio.create_task(
        bucle_demo(agente, intervalo_s, duracion_s, evento_parada),
    )

    await evento_parada.wait()
    tarea_demo.cancel()
    try:
        await tarea_demo
    except asyncio.CancelledError:
        pass
    await runner.cleanup()
    logger.info("Demo finalizada.")


# ─── CLI ───────────────────────────────────────────────────────────────────

def parsear_argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Demo en vivo de la pestaña 'Estados de agentes' del "
            "panel del supervisor del profesor."
        ),
    )
    parser.add_argument(
        "--puerto", type=int, default=PUERTO_DEFECTO,
        help=f"Puerto del dashboard (default: {PUERTO_DEFECTO})",
    )
    parser.add_argument(
        "--intervalo", type=float, default=INTERVALO_DEFECTO_S,
        help=(
            "Segundos entre eventos de sondeo simulados "
            f"(default: {INTERVALO_DEFECTO_S})"
        ),
    )
    parser.add_argument(
        "--duracion", type=float, default=DURACION_DEFECTO_S,
        help=(
            "Duración total en segundos (0 = indefinida; default: "
            f"{DURACION_DEFECTO_S})"
        ),
    )
    parser.add_argument(
        "--no-abrir-navegador", action="store_true",
        help="No abrir el navegador automáticamente.",
    )
    return parser.parse_args()


def main() -> None:
    args = parsear_argumentos()
    try:
        asyncio.run(
            arrancar_demo(
                puerto=args.puerto,
                intervalo_s=args.intervalo,
                duracion_s=args.duracion,
                abrir_navegador=not args.no_abrir_navegador,
            ),
        )
    except KeyboardInterrupt:
        logger.info("Demo interrumpida por el usuario.")


if __name__ == "__main__":
    main()
