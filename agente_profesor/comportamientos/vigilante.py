"""Vigilancia de plazos del supervisor en el ciclo HTTP/A2A.

Adapta el antiguo ``VigilanteTimeoutsBehaviour`` de SPADE a la
realidad del Nivel 3 (transporte HTTP/A2A síncrono). En el Nivel 2
existían dos plazos a vigilar por seguimiento abierto:

- ``timeout_agree``: del ``request`` al ``agree``.
- ``timeout_informe``: del ``agree`` al ``inform``.

En el Nivel 3 esos dos plazos colapsan en uno solo: la **respuesta
de la `Task`** es síncrona dentro de la propia llamada
``tasks/send`` (contrato §3) y la vigilancia se reduce a marcar
como ``TIMEOUT`` los seguimientos que excedan
``cadencias.timeout_inyeccion`` (o
``cadencias.timeout_inyeccion_colaborativa`` para escenarios
multi-grupo).

La materialización completa del vigilante depende del módulo de
seguimientos, que se reescribe en la **fase F3** del plan §12
(inyección A2A con catálogo público). Hasta entonces este módulo
contiene:

- Las **constantes simbólicas** de los nuevos plazos (alineadas
  con el ``config_profesor.yaml``).
- :func:`debe_caducar_seguimiento`: función pura que decide si un
  seguimiento ha superado su plazo, fácilmente probable.
- Un esqueleto :class:`TareaVigilanciaSeguimientos` con la
  estructura del bucle ``asyncio`` listo para conectarlo al
  ``AlmacenSupervisor`` en F3. Por ahora la lista de seguimientos
  se le inyecta como argumento; en F3 vendrá del catálogo de
  seguimientos abiertos del supervisor.

El sondeo de los públicos (F2) **no necesita vigilante**: el
``timeout_consulta_estado`` se aplica en la propia llamada HTTP
del cliente (``ClienteSondeoPublicos``), y los fallos se traducen
a ``EstadoObservado.NO_RESPONDE`` sin pasar por aquí.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional, Protocol

logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Tiempo máximo (segundos) que el supervisor espera por el
# `InformeResolucion` de un escenario individual antes de marcar el
# seguimiento como `TIMEOUT`. Coincide con
# ``cadencias.timeout_inyeccion`` del ``config_profesor.yaml``.
TIMEOUT_INYECCION_SEGUNDOS_DEFECTO: float = 180.0

# Tiempo máximo (segundos) para escenarios colaborativos. Mayor que
# el individual porque la coordinación inter-grupo añade carga
# conversacional. Coincide con
# ``cadencias.timeout_inyeccion_colaborativa``.
TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO: float = 240.0

# Cadencia con la que el bucle revisa los seguimientos abiertos.
# Conservador: cada 5 s basta para detectar caducidades sin
# sobrecargar el supervisor.
CADENCIA_VIGILANCIA_SEGUNDOS_DEFECTO: float = 5.0


# ─── Modelo mínimo del seguimiento (placeholder hasta F3) ──────────────────

class SeguimientoEnCurso(Protocol):
    """Vista mínima de un seguimiento abierto que el vigilante necesita.

    En la fase F3 se reemplazará por la clase ``Seguimiento``
    completa del módulo ``agente_profesor.seguimientos``. Mientras
    tanto, el vigilante depende solo de esta interfaz mínima para
    que sus tests puedan usar dobles muy sencillos.
    """

    # Identificador del seguimiento (UUID v4 generado por el
    # supervisor en el momento de la inyección).
    id_emergencia: str

    # Instante (UTC) en que el supervisor envió el ``tasks/send``.
    instante_envio: datetime

    # ``True`` cuando el escenario inyectado es colaborativo
    # (multi-grupo); ``False`` para escenarios individuales.
    es_colaborativo: bool

    # ``True`` cuando el seguimiento ya está en estado terminal
    # (`RESUELTO`, `TIMEOUT`, `FALLIDO`, etc.). Los terminales se
    # ignoran por el vigilante.
    es_terminal: bool


# ─── Función pura de decisión ───────────────────────────────────────────────

def debe_caducar_seguimiento(
    seguimiento: SeguimientoEnCurso,
    instante_actual: datetime,
    *,
    timeout_individual_segundos: float = TIMEOUT_INYECCION_SEGUNDOS_DEFECTO,
    timeout_colaborativo_segundos: float = (
        TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO
    ),
) -> bool:
    """Decide si un seguimiento abierto ha superado su plazo.

    Función pura que el bucle del vigilante (y los tests) invocan
    para cada seguimiento. El instante actual se inyecta como
    argumento para que los tests no dependan del wall-clock.

    Args:
        seguimiento: Vista del seguimiento; se ignora si
            ``es_terminal`` es ``True``.
        instante_actual: Marca temporal (UTC) que se considera
            "ahora" para el cálculo.
        timeout_individual_segundos: Cota para escenarios
            individuales.
        timeout_colaborativo_segundos: Cota para escenarios
            colaborativos.

    Returns:
        ``True`` si el seguimiento debe transicionar a ``TIMEOUT``;
        ``False`` en cualquier otro caso (incluido si ya es
        terminal).
    """
    if seguimiento.es_terminal:
        return False
    plazo_segundos = (
        timeout_colaborativo_segundos
        if seguimiento.es_colaborativo
        else timeout_individual_segundos
    )
    limite = seguimiento.instante_envio + timedelta(seconds=plazo_segundos)
    return instante_actual >= limite


# ─── Esqueleto del bucle de vigilancia ──────────────────────────────────────

class TareaVigilanciaSeguimientos:
    """Bucle ``asyncio`` que recorre los seguimientos abiertos.

    En F2 el bucle existe pero no consume ningún seguimiento real:
    los seguimientos se materializan en F3 (inyección A2A con
    `AlertaEmergencia`). Por eso la dependencia se inyecta como
    *callable* ``fuente_de_seguimientos``: en F3 se conectará al
    almacén del supervisor; en los tests devuelve la lista que el
    test prepare.

    El callback ``al_caducar`` se invoca para cada seguimiento que
    debe caducar. En F3 transicionará el seguimiento a ``TIMEOUT``
    y notificará al panel; en F2 los tests solo verifican que se
    invoca con los seguimientos correctos.
    """

    def __init__(
        self,
        fuente_de_seguimientos,
        al_caducar,
        *,
        cadencia_segundos: float = CADENCIA_VIGILANCIA_SEGUNDOS_DEFECTO,
        timeout_individual_segundos: float = (
            TIMEOUT_INYECCION_SEGUNDOS_DEFECTO
        ),
        timeout_colaborativo_segundos: float = (
            TIMEOUT_INYECCION_COLABORATIVA_SEGUNDOS_DEFECTO
        ),
    ) -> None:
        """Construye la tarea.

        Args:
            fuente_de_seguimientos: ``Callable[[], Iterable[SeguimientoEnCurso]]``
                que devuelve la lista de seguimientos abiertos en
                cada ronda. Permite que el origen real (almacén,
                catálogo en memoria, lista del test) se inyecte
                sin acoplar el vigilante a un módulo concreto.
            al_caducar: ``Callable[[SeguimientoEnCurso], None]``
                que se invoca por cada seguimiento que ha superado
                su plazo. En F3 será la función que transicione el
                seguimiento al estado ``TIMEOUT``.
            cadencia_segundos: Intervalo entre revisiones.
            timeout_individual_segundos: Plazo para escenarios
                individuales.
            timeout_colaborativo_segundos: Plazo para escenarios
                colaborativos.
        """
        self._fuente = fuente_de_seguimientos
        self._al_caducar = al_caducar
        self._cadencia_segundos: float = cadencia_segundos
        self._timeout_individual: float = timeout_individual_segundos
        self._timeout_colaborativo: float = timeout_colaborativo_segundos
        self._tarea: Optional[asyncio.Task] = None
        self._evento_parada: asyncio.Event = asyncio.Event()

    def esta_corriendo(self) -> bool:
        """Indica si el bucle está activo."""
        return self._tarea is not None and not self._tarea.done()

    async def arrancar(self) -> None:
        """Arranca el bucle de vigilancia."""
        if self.esta_corriendo():
            return
        self._evento_parada.clear()
        self._tarea = asyncio.create_task(self._bucle_periodico())

    async def detener(self) -> None:
        """Detiene el bucle ordenadamente."""
        if not self.esta_corriendo():
            return
        self._evento_parada.set()
        if self._tarea is not None:
            try:
                await self._tarea
            except asyncio.CancelledError:
                pass
        self._tarea = None

    def ronda_revision(self, instante_actual: datetime) -> int:
        """Aplica la decisión de caducidad a los seguimientos abiertos.

        Pública para que los tests puedan ejecutarla sin orquestar
        el bucle. Devuelve el número de seguimientos que han
        caducado en esta ronda (útil para *smoke tests* y
        métricas).
        """
        caducados = 0
        for seguimiento in self._fuente():
            if debe_caducar_seguimiento(
                seguimiento, instante_actual,
                timeout_individual_segundos=self._timeout_individual,
                timeout_colaborativo_segundos=self._timeout_colaborativo,
            ):
                self._al_caducar(seguimiento)
                caducados += 1
        return caducados

    async def _bucle_periodico(self) -> None:
        """Bucle interno: cada ``cadencia`` segundos llama a la ronda."""
        bucle_activo = True
        while bucle_activo:
            try:
                await asyncio.wait_for(
                    self._evento_parada.wait(),
                    timeout=self._cadencia_segundos,
                )
                # Alguien pidió detener.
                bucle_activo = False
            except asyncio.TimeoutError:
                # Cadencia agotada: nueva ronda.
                self.ronda_revision(datetime.now(tz=None).astimezone())
