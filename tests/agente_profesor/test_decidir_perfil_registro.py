"""Pruebas de la decisión del perfil del registro REST.

La función ``profesor_main.decidir_perfil_registro`` combina dos
fuentes —el argumento ``--perfil-registro`` y el campo
``perfil_registro_activo`` del ``config/config.yaml``— con un orden
de precedencia, y valida que el perfil resultante esté definido en
el bloque ``perfiles_registro``.

Las pruebas fijan ese contrato: el profesor puede sobrescribir el
perfil del fichero para una ejecución concreta sin tocar el YAML, y
un perfil desconocido aborta el arranque con un mensaje claro en
lugar de intentar descubrir grupos contra un registro inexistente.
"""

import logging

import pytest

from profesor_main import decidir_perfil_registro


# Configuración de prueba con dos perfiles de registro definidos,
# análoga a la del config/config.yaml real.
CONFIG_BASE = {
    "perfiles_registro": {
        "docker": {"url_base": "http://localhost:8020"},
        "servidor": {"url_base": "http://sinbad2.ujaen.es:8020"},
    },
    "perfil_registro_activo": "docker",
}


class TestDecidirPerfilRegistro:
    """Precedencia CLI > YAML y validación contra ``perfiles_registro``."""

    def test_sin_cli_se_lee_del_yaml(self):
        """Sin ``--perfil-registro`` manda ``perfil_registro_activo``."""
        resultado = decidir_perfil_registro(CONFIG_BASE, perfil_cli=None)
        assert resultado == "docker"

    def test_cli_explicito_sobrescribe_el_yaml(self):
        """Un ``--perfil-registro`` válido gana al valor del YAML."""
        resultado = decidir_perfil_registro(
            CONFIG_BASE, perfil_cli="servidor",
        )
        assert resultado == "servidor"

    def test_perfil_cli_desconocido_aborta(self, caplog):
        """Un ``--perfil-registro`` inexistente termina con código 1.

        Además, el mensaje de error debe enumerar los perfiles
        realmente disponibles para que el profesor sepa qué escribir.
        """
        with caplog.at_level(logging.ERROR, logger="profesor_main"):
            with pytest.raises(SystemExit) as info:
                decidir_perfil_registro(CONFIG_BASE, perfil_cli="produccion")
        assert info.value.code == 1
        mensajes = " ".join(r.message for r in caplog.records)
        assert "produccion" in mensajes
        assert "docker" in mensajes and "servidor" in mensajes

    def test_perfil_yaml_desconocido_aborta(self, caplog):
        """Si el YAML fija un perfil que no existe, también se aborta."""
        config = {
            "perfiles_registro": {
                "docker": {"url_base": "http://localhost:8020"},
            },
            "perfil_registro_activo": "inexistente",
        }
        with caplog.at_level(logging.ERROR, logger="profesor_main"):
            with pytest.raises(SystemExit) as info:
                decidir_perfil_registro(config, perfil_cli=None)
        assert info.value.code == 1

    def test_sin_perfiles_definidos_aborta(self, caplog):
        """Sin bloque ``perfiles_registro`` no hay nada que validar."""
        config = {"perfil_registro_activo": "docker"}
        with caplog.at_level(logging.ERROR, logger="profesor_main"):
            with pytest.raises(SystemExit) as info:
                decidir_perfil_registro(config, perfil_cli=None)
        assert info.value.code == 1
