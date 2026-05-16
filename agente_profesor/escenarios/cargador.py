"""Cargador del catálogo de escenarios del supervisor.

Recorre los dos subdirectorios estables del catálogo
(``agente_profesor/escenarios/publicos/`` y
``agente_profesor/escenarios/examen/``), valida cada YAML contra
:mod:`agente_profesor.escenarios.validacion` y mantiene en memoria
las dos colecciones que el supervisor consume:

- :attr:`CargadorEscenarios.escenarios_publicos` — siempre
  disponibles; los visualiza el alumno en el panel.
- :attr:`CargadorEscenarios.escenarios_examen` — solo presentes
  los días en que el profesor copia ficheros a la carpeta
  ``examen/``; si la carpeta está vacía o ausente, la pestaña
  *Modo examen* del diálogo *"Probar escenario"* no aparece.

Política de errores (plan §8.5):

- En el catálogo **público**, cualquier escenario inválido es
  motivo para que :meth:`CargadorEscenarios.cargar_publicos`
  lance :class:`CatalogoPublicoInvalido`. El cliente A2A
  (``profesor_main.py --modo activo``) debe traducir esa
  excepción en un mensaje de error y abortar el arranque, para
  evitar que una sesión real comience con catálogo roto.
- En el catálogo **de examen**, los escenarios inválidos se
  **descartan individualmente** y se registran como problemas en
  :attr:`ResultadoCarga.problemas`, pero el resto del catálogo se
  carga con normalidad. La sesión del examen no puede romperse
  por culpa de un único YAML defectuoso.

El método :meth:`recargar` permite que el panel invoque el
botón *"Recargar catálogos"* sin reiniciar el supervisor (plan
§7.5 y §8.3).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import yaml

from agente_profesor.dominio import (
    Escenario,
    PROCEDENCIA_EXAMEN,
    PROCEDENCIA_PUBLICA,
)
from agente_profesor.escenarios.validacion import (
    ProblemaValidacion,
    ResultadoValidacion,
    validar_escenario,
    validar_unicidad_de_ids,
)


logger = logging.getLogger(__name__)


# ─── Constantes simbólicas ──────────────────────────────────────────────────

# Subcarpetas estables del catálogo dentro de
# ``agente_profesor/escenarios/``. La estructura es fija por
# convención del plan §8.1 (no se externaliza a config_profesor.yaml
# para no multiplicar configuraciones operativas).
NOMBRE_DIRECTORIO_PUBLICOS: str = "publicos"
NOMBRE_DIRECTORIO_EXAMEN: str = "examen"

# Extensión que el cargador considera "fichero de escenario".
EXTENSION_ESCENARIO: str = ".yaml"


# ─── Excepciones y resultados ───────────────────────────────────────────────

class CatalogoPublicoInvalido(Exception):
    """El catálogo público contiene al menos un escenario inválido.

    El cliente del supervisor (modo activo) debe atrapar esta
    excepción para abortar el arranque y mostrar al profesor los
    problemas detectados. Los detalles vienen en el atributo
    :attr:`problemas`.
    """

    def __init__(
        self, problemas: list[ProblemaValidacion],
    ) -> None:
        self.problemas = problemas
        resumen = (
            f"{len(problemas)} problema(s) crítico(s) en el catálogo público; "
            "ver lista de problemas en `.problemas`"
        )
        super().__init__(resumen)


@dataclass
class ResultadoCarga:
    """Resultado de :meth:`CargadorEscenarios.cargar_examen` y otros."""

    escenarios: list[Escenario] = field(default_factory=list)
    problemas: list[ProblemaValidacion] = field(default_factory=list)


# ─── Cargador principal ─────────────────────────────────────────────────────

class CargadorEscenarios:
    """Recorre el directorio de escenarios y mantiene los dos catálogos.

    Inyectable con una ruta raíz personalizada para los tests
    (``raiz_directorio``). Por defecto apunta a
    ``agente_profesor/escenarios/`` relativo al CWD donde se lanza
    el supervisor.
    """

    def __init__(
        self,
        raiz_directorio: Path | str | None = None,
    ) -> None:
        """Construye el cargador.

        Args:
            raiz_directorio: Directorio que contiene las dos
                subcarpetas ``publicos/`` y ``examen/``. Si es
                ``None``, se usa la ubicación canónica del
                proyecto. Los tests pasan un ``tmp_path`` para
                aislarse del repositorio real.
        """
        if raiz_directorio is None:
            raiz_directorio = (
                Path(__file__).resolve().parent
            )
        self._raiz = Path(raiz_directorio)
        self._escenarios_publicos: list[Escenario] = []
        self._escenarios_examen: list[Escenario] = []

    @property
    def raiz(self) -> Path:
        """Ruta raíz donde el cargador busca los subdirectorios."""
        return self._raiz

    @property
    def escenarios_publicos(self) -> list[Escenario]:
        """Catálogo público cargado en la última invocación."""
        return list(self._escenarios_publicos)

    @property
    def escenarios_examen(self) -> list[Escenario]:
        """Catálogo de examen cargado en la última invocación."""
        return list(self._escenarios_examen)

    @property
    def todos(self) -> list[Escenario]:
        """Concatenación de ambos catálogos en orden público + examen."""
        return [*self._escenarios_publicos, *self._escenarios_examen]

    def cargar_publicos(self) -> list[Escenario]:
        """Carga el catálogo público y rechaza cualquier escenario inválido.

        Raises:
            CatalogoPublicoInvalido: si algún YAML del directorio
                ``publicos/`` viola las reglas de coherencia o si
                hay un ``id`` duplicado dentro del catálogo.

        Returns:
            Lista de :class:`Escenario` cargados, en orden de
            descubrimiento.
        """
        ruta_publicos = self._raiz / NOMBRE_DIRECTORIO_PUBLICOS
        resultado = self._cargar_subdirectorio(
            ruta_publicos, procedencia=PROCEDENCIA_PUBLICA,
        )
        if resultado.problemas:
            criticos = [p for p in resultado.problemas if p.critico]
            if criticos:
                raise CatalogoPublicoInvalido(criticos)
            for aviso in resultado.problemas:
                logger.warning(
                    "Catálogo público — aviso en '%s': %s",
                    aviso.fichero, aviso.mensaje,
                )
        self._escenarios_publicos = list(resultado.escenarios)
        return list(self._escenarios_publicos)

    def cargar_examen(self) -> ResultadoCarga:
        """Carga el catálogo de examen tolerando errores individuales.

        Returns:
            :class:`ResultadoCarga` con los escenarios válidos y la
            lista de :class:`ProblemaValidacion` detectados (que
            incluye los YAML descartados).
        """
        ruta_examen = self._raiz / NOMBRE_DIRECTORIO_EXAMEN
        resultado = self._cargar_subdirectorio(
            ruta_examen, procedencia=PROCEDENCIA_EXAMEN,
        )
        self._escenarios_examen = list(resultado.escenarios)
        if resultado.problemas:
            criticos = [p for p in resultado.problemas if p.critico]
            for problema in criticos:
                logger.warning(
                    "Catálogo de examen — '%s' descartado: %s",
                    problema.fichero, problema.mensaje,
                )
        return resultado

    def recargar(self) -> tuple[list[Escenario], ResultadoCarga]:
        """Vuelve a escanear ambas carpetas; uso del botón *Recargar*.

        Returns:
            Tupla ``(publicos, resultado_examen)``. La carga del
            público lanza :class:`CatalogoPublicoInvalido` si
            aparece algún error crítico nuevo, igual que en el
            arranque.
        """
        publicos = self.cargar_publicos()
        examen = self.cargar_examen()
        return publicos, examen

    # ─── Auxiliares privadas ────────────────────────────────────────────────

    def _cargar_subdirectorio(
        self, ruta: Path, *, procedencia: str,
    ) -> ResultadoCarga:
        """Carga todos los YAML de un subdirectorio y los valida."""
        resultado = ResultadoCarga()
        if not ruta.is_dir():
            return resultado

        for fichero in sorted(ruta.iterdir()):
            if not fichero.is_file():
                continue
            if fichero.suffix.lower() != EXTENSION_ESCENARIO:
                continue

            resultado_fichero = _cargar_y_validar_fichero(
                fichero, procedencia=procedencia,
            )
            resultado.problemas.extend(resultado_fichero.problemas)
            if (
                resultado_fichero.escenario is not None
                and not resultado_fichero.tiene_errores
            ):
                resultado.escenarios.append(resultado_fichero.escenario)

        # Validación cruzada del subdirectorio: unicidad de id.
        resultado.problemas.extend(
            validar_unicidad_de_ids(resultado.escenarios),
        )
        # Si la validación cruzada introdujo errores críticos,
        # eliminamos los escenarios cuyos ids estén marcados como
        # duplicados (el primero gana, los siguientes se descartan).
        if any(p.critico for p in resultado.problemas):
            ids_vistos: set[str] = set()
            sin_duplicados: list[Escenario] = []
            for escenario in resultado.escenarios:
                if escenario.id in ids_vistos:
                    continue
                ids_vistos.add(escenario.id)
                sin_duplicados.append(escenario)
            resultado.escenarios = sin_duplicados

        return resultado


def _cargar_y_validar_fichero(
    fichero: Path, *, procedencia: str,
) -> ResultadoValidacion:
    """Carga un único YAML y aplica :func:`validar_escenario`."""
    resultado = ResultadoValidacion()
    try:
        with fichero.open("r", encoding="utf-8") as stream:
            datos = yaml.safe_load(stream)
    except (yaml.YAMLError, OSError) as error:
        resultado.problemas.append(ProblemaValidacion(
            fichero=str(fichero),
            mensaje=f"no se pudo cargar el YAML: {error}",
            critico=True,
        ))
        return resultado

    if not isinstance(datos, dict):
        resultado.problemas.append(ProblemaValidacion(
            fichero=str(fichero),
            mensaje=(
                "el YAML no contiene un diccionario en la raíz; "
                "se esperaba un escenario con campos id, "
                "hito_evaluado, descripcion, alerta_emergencia, "
                "criterio_aceptacion y coordinacion_requerida"
            ),
            critico=True,
        ))
        return resultado

    return validar_escenario(
        datos, ruta_fichero=str(fichero), procedencia=procedencia,
    )
