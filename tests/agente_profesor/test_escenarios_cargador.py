"""Tests unitarios del cargador del catálogo de escenarios.

Verifican :class:`CargadorEscenarios` operando sobre un directorio
temporal (``tmp_path``) en lugar del directorio real del proyecto.
Cada test prepara un mini-catálogo escribiendo ficheros YAML en
``tmp_path/publicos/`` o ``tmp_path/examen/``, invoca al cargador
e inspecciona el resultado.
"""

from pathlib import Path
from textwrap import dedent

import pytest

from agente_profesor.dominio import PROCEDENCIA_EXAMEN, PROCEDENCIA_PUBLICA
from agente_profesor.escenarios.cargador import (
    CargadorEscenarios,
    CatalogoPublicoInvalido,
)


YAML_VALIDO = dedent("""\
    id: "h3-e5-incendio"
    hito_evaluado: "H3-E5"
    descripcion: "Incendio con víctima"
    alerta_emergencia:
      texto: "Incendio en la calle Mayor 14 con un vecino atrapado"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta", "parcial"]
      roles_requeridos: ["bomberos"]
    coordinacion_requerida: "individual"
""")


YAML_OTRO_VALIDO = dedent("""\
    id: "h1-e2-inundacion"
    hito_evaluado: "H1-E2"
    descripcion: "Inundación en sótano"
    alerta_emergencia:
      texto: "Inundación en el sótano del edificio municipal"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta"]
    coordinacion_requerida: "individual"
""")


YAML_INVALIDO_SIN_HITO = dedent("""\
    id: "h3-e5-malo"
    descripcion: "Falta hito_evaluado"
    alerta_emergencia:
      texto: "Incendio cualquiera"
    criterio_aceptacion:
      estados_finales_aceptables: ["resuelta"]
    coordinacion_requerida: "individual"
""")


def _preparar_directorios(tmp_path: Path) -> tuple[Path, Path]:
    """Crea las dos subcarpetas del catálogo dentro de tmp_path."""
    publicos = tmp_path / "publicos"
    examen = tmp_path / "examen"
    publicos.mkdir()
    examen.mkdir()
    return publicos, examen


def _escribir_yaml(directorio: Path, nombre: str, contenido: str) -> None:
    (directorio / nombre).write_text(contenido, encoding="utf-8")


@pytest.mark.hito_3
class TestCargadorCatalogoPublico:
    """Verifica `cargar_publicos()`."""

    def test_carga_un_escenario_valido(self, tmp_path: Path) -> None:
        publicos, _ = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "h3_e5_incendio.yaml", YAML_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        cargados = cargador.cargar_publicos()
        assert len(cargados) == 1
        assert cargados[0].id == "h3-e5-incendio"
        assert cargados[0].procedencia == PROCEDENCIA_PUBLICA

    def test_carga_varios_escenarios_en_orden_lexicografico(
        self, tmp_path: Path,
    ) -> None:
        publicos, _ = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "h3_e5_incendio.yaml", YAML_VALIDO)
        _escribir_yaml(publicos, "h1_e2_inundacion.yaml", YAML_OTRO_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        cargados = cargador.cargar_publicos()
        ids_en_orden = [escenario.id for escenario in cargados]
        assert ids_en_orden == ["h1-e2-inundacion", "h3-e5-incendio"]

    def test_directorio_publicos_inexistente_devuelve_lista_vacia(
        self, tmp_path: Path,
    ) -> None:
        """Si no hay carpeta `publicos/`, el catálogo arranca vacío sin error."""
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        assert cargador.cargar_publicos() == []

    def test_un_yaml_invalido_aborta_la_carga_publica(
        self, tmp_path: Path,
    ) -> None:
        """El catálogo público es estricto: cualquier error bloquea el arranque."""
        publicos, _ = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "h3_e5_valido.yaml", YAML_VALIDO)
        _escribir_yaml(publicos, "h3_e5_malo.yaml", YAML_INVALIDO_SIN_HITO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        with pytest.raises(CatalogoPublicoInvalido) as exc_info:
            cargador.cargar_publicos()
        # El motivo del fallo se preserva para el operador:
        assert any(
            "hito_evaluado" in problema.mensaje
            for problema in exc_info.value.problemas
        )

    def test_ids_duplicados_aborta_la_carga_publica(self, tmp_path: Path) -> None:
        publicos, _ = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "a.yaml", YAML_VALIDO)
        _escribir_yaml(publicos, "b.yaml", YAML_VALIDO)  # mismo id que a
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        with pytest.raises(CatalogoPublicoInvalido):
            cargador.cargar_publicos()

    def test_avisos_no_criticos_no_abortan_la_carga(self, tmp_path: Path) -> None:
        """Un nombre fuera de convención solo produce un aviso."""
        publicos, _ = _preparar_directorios(tmp_path)
        # Nombre que NO empieza por 'h3_e5_': se genera aviso (no crítico).
        _escribir_yaml(publicos, "incendio_simple.yaml", YAML_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        cargados = cargador.cargar_publicos()
        # La carga debe haber pasado a pesar del aviso.
        assert len(cargados) == 1


@pytest.mark.hito_3
class TestCargadorCatalogoExamen:
    """Verifica `cargar_examen()` (tolerante a errores individuales)."""

    def test_catalogo_examen_vacio_no_lanza(self, tmp_path: Path) -> None:
        """La carpeta examen vacía es lo normal salvo el día del examen."""
        _preparar_directorios(tmp_path)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        resultado = cargador.cargar_examen()
        assert resultado.escenarios == []
        assert resultado.problemas == []

    def test_carga_escenarios_de_examen_con_procedencia_correcta(
        self, tmp_path: Path,
    ) -> None:
        _, examen = _preparar_directorios(tmp_path)
        _escribir_yaml(examen, "h3_e5_examen_1.yaml", YAML_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        resultado = cargador.cargar_examen()
        assert len(resultado.escenarios) == 1
        assert resultado.escenarios[0].procedencia == PROCEDENCIA_EXAMEN

    def test_yaml_invalido_se_descarta_sin_abortar(self, tmp_path: Path) -> None:
        """El catálogo de examen es tolerante: descarta fichero a fichero."""
        _, examen = _preparar_directorios(tmp_path)
        _escribir_yaml(examen, "h3_e5_bueno.yaml", YAML_VALIDO)
        _escribir_yaml(examen, "h3_e5_malo.yaml", YAML_INVALIDO_SIN_HITO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        resultado = cargador.cargar_examen()
        assert len(resultado.escenarios) == 1
        assert resultado.escenarios[0].id == "h3-e5-incendio"
        assert any(
            problema.critico for problema in resultado.problemas
        )

    def test_yaml_corrupto_se_descarta_sin_abortar(self, tmp_path: Path) -> None:
        """YAML mal formado: el cargador no aborta la sesión del examen."""
        _, examen = _preparar_directorios(tmp_path)
        _escribir_yaml(examen, "roto.yaml", "estoy: roto: : :\nlista:\n  - a:\n - b")
        _escribir_yaml(examen, "h3_e5_bueno.yaml", YAML_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        resultado = cargador.cargar_examen()
        assert len(resultado.escenarios) == 1


@pytest.mark.hito_3
class TestCargadorRecargar:
    """`recargar()` permite el botón *Recargar catálogos* sin reiniciar."""

    def test_recargar_recoge_los_ficheros_nuevos(self, tmp_path: Path) -> None:
        publicos, examen = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "h3_e5_publico.yaml", YAML_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        cargador.cargar_publicos()
        assert cargador.escenarios_examen == []

        # El profesor copia un YAML a examen/ y pulsa Recargar:
        _escribir_yaml(examen, "h1_e2_examen.yaml", YAML_OTRO_VALIDO)
        publicos_recargados, examen_recargado = cargador.recargar()
        assert len(publicos_recargados) == 1
        assert len(examen_recargado.escenarios) == 1

    def test_recargar_propaga_excepcion_si_publicos_se_rompe(
        self, tmp_path: Path,
    ) -> None:
        publicos, _ = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "h3_e5_valido.yaml", YAML_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        cargador.cargar_publicos()
        # Alteramos el catálogo público para introducir un error:
        _escribir_yaml(publicos, "h3_e5_malo.yaml", YAML_INVALIDO_SIN_HITO)
        with pytest.raises(CatalogoPublicoInvalido):
            cargador.recargar()


@pytest.mark.hito_3
class TestCargadorTodos:
    """`todos` combina los dos catálogos en orden."""

    def test_concatena_publicos_y_examen(self, tmp_path: Path) -> None:
        publicos, examen = _preparar_directorios(tmp_path)
        _escribir_yaml(publicos, "h3_e5_publico.yaml", YAML_VALIDO)
        _escribir_yaml(examen, "h1_e2_examen.yaml", YAML_OTRO_VALIDO)
        cargador = CargadorEscenarios(raiz_directorio=tmp_path)
        cargador.cargar_publicos()
        cargador.cargar_examen()
        todos = cargador.todos
        assert len(todos) == 2
        # Primero los públicos, luego los de examen:
        assert todos[0].procedencia == PROCEDENCIA_PUBLICA
        assert todos[1].procedencia == PROCEDENCIA_EXAMEN
