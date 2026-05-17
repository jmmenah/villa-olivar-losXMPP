"""Tests del supervisor contra los escenarios privados (modo examen).

Esta batería complementa
:mod:`tests.agente_profesor.test_supervisor_contra_escenarios_publicos`
verificando las propiedades **específicas** del catálogo de examen:
tolerancia del cargador, propagación de ``procedencia_escenario =
"examen"`` al seguimiento, visibilidad del modo examen en el panel y
las cinco categorías del §2 del documento de hitos de evaluación
(latencia, completitud, precisión, malformadas, negociación).

El módulo se divide en dos bloques:

**Bloque A — catálogo sintético en `tmp_path/examen/`.** Escribimos
mini-catálogos a la carta para aislar comportamientos del cargador
y del supervisor sin depender del catálogo real versionado en
`agente_profesor/escenarios/examen/`. Cubre los aspectos
estructurales (tolerancia, modos del banner, recarga).

**Bloque B — catálogo de examen real local del profesor.** Cuando
la carpeta `agente_profesor/escenarios/examen/` contiene las 53
pruebas no anunciadas del §2, verifica la integración real: que se
cargan todas, que la distribución por categoría es la esperada y
que el supervisor responde correctamente al menos a uno
representativo de cada categoría. Estos tests se omiten
automáticamente fuera del modo examen (carpeta vacía → no hay
catálogo que probar).
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from textwrap import dedent
from typing import Any

import httpx
import pytest

from agente_profesor.dominio import (
    Escenario,
    PROCEDENCIA_EXAMEN,
)
from agente_profesor.escenarios.cargador import CargadorEscenarios
from agente_profesor.seguimientos import EstadoSeguimiento
from agente_profesor.web.coherencia_colaborativa import (
    COHERENCIA_UNIFORME,
)
from agente_profesor.web.handlers import _construir_estado
from tests.agente_profesor._helpers_supervisor import (
    cerrar_supervisor,
    construir_supervisor,
    gestor_para_colaborativo,
    gestor_para_escenario,
    grupo_simulado,
    roles_en_traza,
)


# ═══════════════════════════════════════════════════════════════════════════
#  Bloque A — catálogo sintético en `tmp_path/examen/`
# ═══════════════════════════════════════════════════════════════════════════

# Cuerpos YAML mínimos pero contractualmente válidos. Los escribe
# cada test al `tmp_path/{publicos,examen}/` que necesite.

YAML_EXAMEN_INDIVIDUAL = dedent("""\
    id: "examen-sintetico-incendio"
    hito_evaluado: "H3-E50"
    descripcion: "Incendio sintético para verificar el modo examen."
    alerta_emergencia:
      texto: "Incendio sintético en el laboratorio docente"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta"]
      roles_requeridos: ["bomberos"]
      acciones_requeridas: ["extinguir_incendio"]
    coordinacion_requerida: "individual"
""")


YAML_EXAMEN_COLABORATIVO = dedent("""\
    id: "examen-sintetico-cooperacion"
    hito_evaluado: "H5-E50"
    descripcion: "Cooperación sintética entre dos grupos."
    alerta_emergencia:
      texto: "Operativo colaborativo entre dos Centralitas"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta"]
      roles_requeridos: ["centralita"]
    coordinacion_requerida:
      modalidad: "colaborativa"
      grupos_minimos: 2
      ventana_segundos: 1
""")


YAML_PUBLICO_PEGADIZO = dedent("""\
    id: "publico-sintetico-incendio"
    hito_evaluado: "H1-E50"
    descripcion: "Escenario público mínimo para coexistir con examen."
    alerta_emergencia:
      texto: "Incendio público de calibración"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta"]
      roles_requeridos: ["bomberos"]
    coordinacion_requerida: "individual"
""")


YAML_EXAMEN_INVALIDO_SIN_HITO = dedent("""\
    id: "examen-roto"
    descripcion: "Le falta el campo hito_evaluado."
    alerta_emergencia:
      texto: "Texto de prueba"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta"]
    coordinacion_requerida: "individual"
""")


def _preparar_catalogo(
    raiz: Path,
    *,
    publicos: dict[str, str] | None = None,
    examen: dict[str, str] | None = None,
) -> CargadorEscenarios:
    """Materializa un mini-catálogo en `raiz/` y devuelve un cargador cargado.

    Args:
        raiz: directorio temporal del test.
        publicos: dict ``{nombre_fichero.yaml: contenido_yaml}`` que se
            escribe a ``raiz/publicos/``. Si es ``None``, no se crea
            la carpeta.
        examen: igual para ``raiz/examen/``.
    """
    if publicos is not None:
        (raiz / "publicos").mkdir(exist_ok=True)
        for nombre, contenido in publicos.items():
            (raiz / "publicos" / nombre).write_text(
                contenido, encoding="utf-8",
            )
    if examen is not None:
        (raiz / "examen").mkdir(exist_ok=True)
        for nombre, contenido in examen.items():
            (raiz / "examen" / nombre).write_text(
                contenido, encoding="utf-8",
            )
    cargador = CargadorEscenarios(raiz_directorio=raiz)
    cargador.cargar_publicos()
    cargador.cargar_examen()
    return cargador


# ─── Tolerancia del cargador de examen ─────────────────────────────────────

@pytest.mark.hito_3
class TestCargadorExamenTolerante:
    """`cargar_examen` aplica la política tolerante del §8.5."""

    def test_catalogo_vacio_no_es_error(self, tmp_path) -> None:
        cargador = _preparar_catalogo(tmp_path, publicos={}, examen={})
        assert cargador.escenarios_examen == []

    def test_un_yaml_invalido_no_aborta_el_resto(self, tmp_path) -> None:
        cargador = _preparar_catalogo(
            tmp_path,
            publicos={},
            examen={
                "h3_e50_bueno.yaml": YAML_EXAMEN_INDIVIDUAL,
                "h3_e51_roto.yaml": YAML_EXAMEN_INVALIDO_SIN_HITO,
            },
        )
        # El YAML roto se descarta; el válido se conserva.
        assert len(cargador.escenarios_examen) == 1
        assert cargador.escenarios_examen[0].id == (
            "examen-sintetico-incendio"
        )

    def test_publicos_y_examen_se_distinguen_por_procedencia(
        self, tmp_path,
    ) -> None:
        cargador = _preparar_catalogo(
            tmp_path,
            publicos={"h1_e50_publico.yaml": YAML_PUBLICO_PEGADIZO},
            examen={"h3_e50_examen.yaml": YAML_EXAMEN_INDIVIDUAL},
        )
        publicos_proc = {
            e.procedencia for e in cargador.escenarios_publicos
        }
        examen_proc = {
            e.procedencia for e in cargador.escenarios_examen
        }
        assert publicos_proc == {"publico"}
        assert examen_proc == {PROCEDENCIA_EXAMEN}

    def test_recargar_recoge_yaml_agregado_tras_arranque(
        self, tmp_path,
    ) -> None:
        cargador = _preparar_catalogo(tmp_path, examen={})
        assert cargador.escenarios_examen == []
        # El profesor copia un YAML al directorio tras el arranque.
        (tmp_path / "examen" / "h3_e50_nuevo.yaml").write_text(
            YAML_EXAMEN_INDIVIDUAL, encoding="utf-8",
        )
        cargador.recargar()
        assert len(cargador.escenarios_examen) == 1


# ─── Propagación de procedencia y comportamiento individual ────────────────

@pytest.mark.hito_3
class TestPropagacionProcedenciaExamen:
    """`procedencia_escenario == "examen"` se propaga al seguimiento."""

    async def test_inyeccion_individual_propaga_procedencia(
        self, tmp_path,
    ) -> None:
        cargador = _preparar_catalogo(
            tmp_path,
            examen={"h3_e50_individual.yaml": YAML_EXAMEN_INDIVIDUAL},
        )
        escenario = cargador.escenarios_examen[0]
        gestor = gestor_para_escenario(escenario, "correcta")
        grupo = grupo_simulado("fenix")
        supervisor = construir_supervisor(
            tmp_path, gestor, [grupo], cargador=cargador,
        )
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.RESUELTO
        assert seguimiento.procedencia_escenario == PROCEDENCIA_EXAMEN
        assert seguimiento.hito_evaluado == "H3-E50"

    async def test_inyeccion_colaborativa_propaga_procedencia(
        self, tmp_path,
    ) -> None:
        cargador = _preparar_catalogo(
            tmp_path,
            examen={"h5_e50_colab.yaml": YAML_EXAMEN_COLABORATIVO},
        )
        escenario = cargador.escenarios_examen[0]
        grupos = [grupo_simulado("fenix"), grupo_simulado("ave")]
        gestor = gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "correcta"},
        )
        supervisor = construir_supervisor(
            tmp_path, gestor, grupos, cargador=cargador,
        )
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
        finally:
            await cerrar_supervisor(supervisor)

        for s in seguimientos:
            assert s.procedencia_escenario == PROCEDENCIA_EXAMEN
            assert s.es_colaborativo is True


# ─── Cinco caminos terminales con escenario de examen ──────────────────────

@pytest.mark.hito_3
class TestComportamientosEscenarioExamen:
    """Mismas cinco respuestas que en `publicos`, sobre escenario de examen.

    Verifica que el supervisor maneja los cinco caminos terminales
    de igual forma cuando el escenario procede del catálogo de
    examen — no hay caminos especiales en función de la procedencia.
    """

    async def _seguimiento_con_comportamiento(
        self, tmp_path, comportamiento: str,
    ):
        cargador = _preparar_catalogo(
            tmp_path,
            examen={"h3_e50_individual.yaml": YAML_EXAMEN_INDIVIDUAL},
        )
        escenario = cargador.escenarios_examen[0]
        gestor = gestor_para_escenario(escenario, comportamiento)
        grupo = grupo_simulado("fenix")
        supervisor = construir_supervisor(
            tmp_path, gestor, [grupo], cargador=cargador,
        )
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await cerrar_supervisor(supervisor)
        return seguimiento

    async def test_correcta_es_resuelto(self, tmp_path) -> None:
        s = await self._seguimiento_con_comportamiento(
            tmp_path, "correcta",
        )
        assert s.estado == EstadoSeguimiento.RESUELTO
        assert "bomberos" in roles_en_traza(s)

    async def test_traza_vacia_es_incompleto(self, tmp_path) -> None:
        s = await self._seguimiento_con_comportamiento(
            tmp_path, "traza_vacia",
        )
        assert s.estado == EstadoSeguimiento.INCOMPLETO

    async def test_rechazada_es_rechazado(self, tmp_path) -> None:
        s = await self._seguimiento_con_comportamiento(
            tmp_path, "rechazada",
        )
        assert s.estado == EstadoSeguimiento.RECHAZADO

    async def test_fallida_500_es_fallido(self, tmp_path) -> None:
        s = await self._seguimiento_con_comportamiento(
            tmp_path, "fallida_500",
        )
        assert s.estado == EstadoSeguimiento.FALLIDO

    async def test_informe_invalido_es_fallido_con_informe(
        self, tmp_path,
    ) -> None:
        s = await self._seguimiento_con_comportamiento(
            tmp_path, "informe_invalido",
        )
        assert s.estado == EstadoSeguimiento.FALLIDO
        assert s.informe is not None
        assert "id_emergencia" not in s.informe


# ─── Visibilidad del modo examen en el panel ───────────────────────────────

@pytest.mark.hito_3
class TestModoExamenEnPanel:
    """El campo `examen` del JSON del panel refleja el catálogo cargado."""

    def test_examen_inactivo_si_carpeta_vacia(self, tmp_path) -> None:
        cargador = _preparar_catalogo(tmp_path, examen={})
        supervisor = construir_supervisor(
            tmp_path,
            lambda r: httpx.Response(200, json={}),
            [],
            cargador=cargador,
        )
        try:
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            import asyncio
            asyncio.get_event_loop().run_until_complete(
                cerrar_supervisor(supervisor),
            )
        assert estado["examen"] == {
            "activo": False, "total": 0, "publicos": 0,
        }

    def test_examen_activo_si_hay_yaml_validos(self, tmp_path) -> None:
        cargador = _preparar_catalogo(
            tmp_path,
            examen={
                "h3_e50_a.yaml": YAML_EXAMEN_INDIVIDUAL,
                "h5_e50_b.yaml": YAML_EXAMEN_COLABORATIVO,
            },
        )
        supervisor = construir_supervisor(
            tmp_path,
            lambda r: httpx.Response(200, json={}),
            [],
            cargador=cargador,
        )
        try:
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            import asyncio
            asyncio.get_event_loop().run_until_complete(
                cerrar_supervisor(supervisor),
            )
        assert estado["examen"] == {
            "activo": True, "total": 2, "publicos": 0,
        }

    async def test_seguimiento_examen_aparece_en_la_lista_del_panel(
        self, tmp_path,
    ) -> None:
        cargador = _preparar_catalogo(
            tmp_path,
            examen={"h3_e50_individual.yaml": YAML_EXAMEN_INDIVIDUAL},
        )
        escenario = cargador.escenarios_examen[0]
        gestor = gestor_para_escenario(escenario, "correcta")
        grupo = grupo_simulado("fenix")
        supervisor = construir_supervisor(
            tmp_path, gestor, [grupo], cargador=cargador,
        )
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
            supervisor.registrar_seguimiento(seguimiento)
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            await cerrar_supervisor(supervisor)

        assert len(estado["seguimientos"]) == 1
        registro_panel = estado["seguimientos"][0]
        assert registro_panel["procedencia_escenario"] == (
            PROCEDENCIA_EXAMEN
        )
        assert registro_panel["hito_evaluado"] == "H3-E50"


# ═══════════════════════════════════════════════════════════════════════════
#  Bloque B — catálogo de examen real local del profesor
# ═══════════════════════════════════════════════════════════════════════════

# El cargador del proyecto apunta por defecto a
# `agente_profesor/escenarios/` (publicos versionados + examen
# gitignored). Las pruebas de este bloque cargan ese catálogo
# directamente y se omiten si la carpeta examen está vacía
# (situación habitual fuera de la sesión del examen).

@pytest.fixture(scope="session")
def cargador_real() -> CargadorEscenarios:
    """Cargador que apunta al directorio canónico del proyecto."""
    cargador = CargadorEscenarios()
    cargador.cargar_publicos()
    cargador.cargar_examen()
    return cargador


def _categoria_de(id_escenario: str) -> str:
    """Devuelve la categoría §2 a la que pertenece el id (por prefijo)."""
    if id_escenario.startswith("examen-lat-"):
        return "latencia"
    if id_escenario.startswith("examen-comp-"):
        return "completitud"
    if id_escenario.startswith("examen-prec-"):
        return "precision"
    if id_escenario.startswith("examen-mal-"):
        return "malformadas"
    if id_escenario.startswith("examen-neg-"):
        return "negociacion"
    return "otro"


# IDs representativos por categoría — uno por cada bloque del §2.
# El test se omite automáticamente si el catálogo de examen está
# vacío en local (carpeta sin los YAML del profesor).
ID_REPRESENTATIVO_POR_CATEGORIA = {
    "latencia":    "examen-lat-01-incendio-minimo",
    "completitud": "examen-comp-01-campos-obligatorios-completos",
    "precision":   "examen-prec-01-incendio-cocina-prioridad-baja",
    "malformadas": "examen-mal-01-texto-relleno",
    "negociacion": "examen-neg-01-cfp-bomberos-doble-unidad",
}


@pytest.mark.hito_3
class TestCatalogoExamenRealLocal:
    """Verifica el catálogo de examen materializado en local (53 YAML).

    Estos tests se **omiten automáticamente** si el catálogo no
    está presente — el flujo operativo normal (sin sesión de
    examen abierta) tiene la carpeta `escenarios/examen/` vacía y
    no hay nada que probar.
    """

    def test_se_cargan_los_53_escenarios_del_documento_de_hitos(
        self, cargador_real,
    ) -> None:
        examen = cargador_real.escenarios_examen
        if len(examen) == 0:
            pytest.skip(
                "Catálogo de examen vacío en local; no hay nada que "
                "verificar fuera de la sesión del examen."
            )
        assert len(examen) == 53, (
            f"se esperaban las 53 pruebas no anunciadas del §2; "
            f"encontradas {len(examen)}"
        )

    def test_distribucion_por_categoria_del_documento_de_hitos(
        self, cargador_real,
    ) -> None:
        examen = cargador_real.escenarios_examen
        if len(examen) == 0:
            pytest.skip("Catálogo de examen vacío en local.")
        cuentas = Counter(_categoria_de(e.id) for e in examen)
        # Las cantidades canónicas del documento de hitos §2:
        assert cuentas == {
            "latencia": 20,
            "completitud": 15,
            "precision": 10,
            "malformadas": 5,
            "negociacion": 3,
        }

    @pytest.mark.parametrize(
        "categoria,id_escenario",
        sorted(ID_REPRESENTATIVO_POR_CATEGORIA.items()),
    )
    async def test_respuesta_correcta_por_categoria_es_resuelto(
        self, tmp_path, cargador_real, categoria, id_escenario,
    ) -> None:
        if len(cargador_real.escenarios_examen) == 0:
            pytest.skip("Catálogo de examen vacío en local.")
        escenario = next(
            (e for e in cargador_real.escenarios_examen
             if e.id == id_escenario),
            None,
        )
        if escenario is None:
            pytest.skip(
                f"Escenario {id_escenario!r} de la categoría "
                f"{categoria!r} no encontrado en el catálogo local "
                "(posible variación del corpus del examen)."
            )

        gestor = gestor_para_escenario(escenario, "correcta")
        grupo = grupo_simulado("fenix")
        supervisor = construir_supervisor(
            tmp_path, gestor, [grupo], cargador=cargador_real,
        )
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.RESUELTO
        assert seguimiento.procedencia_escenario == PROCEDENCIA_EXAMEN
        # La traza debe cubrir los roles del criterio del escenario.
        roles_requeridos = {
            r.value for r in escenario.criterio_aceptacion.roles_requeridos
        }
        assert roles_en_traza(seguimiento) >= roles_requeridos

    @pytest.mark.parametrize(
        "categoria,id_escenario",
        sorted(ID_REPRESENTATIVO_POR_CATEGORIA.items()),
    )
    async def test_centralita_rechaza_por_categoria_es_rechazado(
        self, tmp_path, cargador_real, categoria, id_escenario,
    ) -> None:
        if len(cargador_real.escenarios_examen) == 0:
            pytest.skip("Catálogo de examen vacío en local.")
        escenario = next(
            (e for e in cargador_real.escenarios_examen
             if e.id == id_escenario),
            None,
        )
        if escenario is None:
            pytest.skip(
                f"Escenario {id_escenario!r} no encontrado en local."
            )

        gestor = gestor_para_escenario(escenario, "rechazada")
        grupo = grupo_simulado("fenix")
        supervisor = construir_supervisor(
            tmp_path, gestor, [grupo], cargador=cargador_real,
        )
        try:
            seguimiento = (
                await supervisor.orquestador_inyeccion
                .inyectar_individual(escenario=escenario, grupo=grupo)
            )
        finally:
            await cerrar_supervisor(supervisor)

        assert seguimiento.estado == EstadoSeguimiento.RECHAZADO
        assert seguimiento.procedencia_escenario == PROCEDENCIA_EXAMEN

    async def test_lote_examen_colaborativo_uniforme_se_expone_en_panel(
        self, tmp_path,
    ) -> None:
        """Cobertura de §2.6/§2.9: lote colaborativo con procedencia=examen.

        El catálogo de examen real local no contiene colaborativos
        por diseño (las 53 pruebas no anunciadas son todas
        individuales), así que esta verificación se hace con un
        catálogo sintético en `tmp_path` para asegurar que la
        métrica colaborativa del panel también funciona con
        procedencia=examen.
        """
        cargador = _preparar_catalogo(
            tmp_path,
            examen={"h5_e50_colab.yaml": YAML_EXAMEN_COLABORATIVO},
        )
        escenario = cargador.escenarios_examen[0]
        grupos = [grupo_simulado("fenix"), grupo_simulado("ave")]
        gestor = gestor_para_colaborativo(
            escenario, {"fenix": "correcta", "ave": "correcta"},
        )
        supervisor = construir_supervisor(
            tmp_path, gestor, grupos, cargador=cargador,
        )
        try:
            seguimientos = (
                await supervisor.orquestador_inyeccion
                .inyectar_colaborativo(escenario=escenario, grupos=grupos)
            )
            for s in seguimientos:
                supervisor.registrar_seguimiento(s)
            estado = _construir_estado(supervisor, modo_app="activo")
        finally:
            await cerrar_supervisor(supervisor)

        lotes = estado["lotes_colaborativos"]
        assert len(lotes) == 1
        assert lotes[0]["coherencia"] == COHERENCIA_UNIFORME
        assert lotes[0]["escenario_id"] == "examen-sintetico-cooperacion"
        # Ambos seguimientos del lote tienen procedencia=examen.
        for seguimiento_dict in estado["seguimientos"]:
            assert seguimiento_dict["procedencia_escenario"] == (
                PROCEDENCIA_EXAMEN
            )
