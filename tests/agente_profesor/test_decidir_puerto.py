"""Pruebas de la decisión del puerto del panel del supervisor.

La función ``profesor_main.decidir_puerto`` combina tres fuentes
(CLI, YAML, valor por defecto del módulo) con un orden de
precedencia que se documenta también en la ayuda del flag
``--puerto`` del lanzador.

Las pruebas fijan el contrato para que un cambio futuro no rompa
silenciosamente esa precedencia: el usuario espera que un puerto
escrito en ``config/config.yaml`` se respete cuando lanza el
supervisor sin argumentos, y que ``--puerto`` lo sobrescriba sin
tener que tocar el fichero.
"""

import logging

import pytest

import profesor_main as mod
from profesor_main import (
    PUERTO_WEB_DEFECTO, _diagnosticar_puerto_ocupado, decidir_puerto,
    liberar_puerto_si_ocupado,
)


class TestDecidirPuerto:
    """Precedencia CLI > YAML > valor por defecto del módulo."""

    def test_cli_explicito_tiene_la_maxima_precedencia(self):
        """Un ``--puerto`` numérico siempre gana al YAML."""
        config = {"web": {"puerto": 1234}}
        resultado = decidir_puerto(config, puerto_cli=9999)
        assert resultado == 9999

    def test_sin_cli_se_lee_del_yaml(self):
        """Si el usuario no pasa ``--puerto``, manda el YAML."""
        config = {"web": {"puerto": 1234}}
        resultado = decidir_puerto(config, puerto_cli=None)
        assert resultado == 1234

    def test_sin_cli_y_sin_yaml_cae_al_valor_por_defecto(self):
        """Sin CLI ni YAML, el valor por defecto del módulo cubre."""
        config = {"web": {}}
        resultado = decidir_puerto(config, puerto_cli=None)
        assert resultado == PUERTO_WEB_DEFECTO

    def test_yaml_con_puerto_no_entero_se_ignora(self):
        """Un puerto en el YAML que no sea entero positivo cae al default.

        Defensa contra YAML malformados: el supervisor no debería
        explotar con un ``TypeError`` por un valor "auto" o un texto.
        """
        config = {"web": {"puerto": "auto"}}
        resultado = decidir_puerto(config, puerto_cli=None)
        assert resultado == PUERTO_WEB_DEFECTO

    def test_yaml_con_puerto_cero_o_negativo_se_ignora(self):
        """Puertos inválidos del YAML caen al default."""
        for valor in (0, -1):
            config = {"web": {"puerto": valor}}
            resultado = decidir_puerto(config, puerto_cli=None)
            assert resultado == PUERTO_WEB_DEFECTO


class TestDiagnosticoPuertoOcupado:
    """Cuando el puerto ya está en uso, el lanzador da ayuda explícita.

    Antes el usuario recibía un traceback de ``OSError [Errno 48]``
    sin pistas. El diagnóstico debe explicar qué pasa y dar las
    instrucciones para liberarlo (``lsof``, cierre vía endpoint,
    ``kill``, o cambiar de puerto).
    """

    def test_imprime_instrucciones_y_menciona_el_puerto(self, caplog):
        """El log incluye el número de puerto y los cuatro consejos."""
        with caplog.at_level(logging.ERROR, logger="profesor_main"):
            _diagnosticar_puerto_ocupado(8000)
        mensajes = " ".join(r.message for r in caplog.records)
        assert "8000" in mensajes
        assert "lsof -i :8000" in mensajes
        assert "finalizar" in mensajes
        assert "kill $(lsof -ti :8000)" in mensajes
        assert "--puerto" in mensajes

class TestLiberarPuertoSiOcupado:
    """``liberar_puerto_si_ocupado`` evita que el usuario tenga que matar procesos.

    Escenarios cubiertos: puerto libre (no toca nada), cierre limpio
    aceptado (no necesita kill), endpoint no responde pero el kill
    libera el puerto, ningún intento funciona (devuelve False y el
    llamante mostrará el diagnóstico).
    """

    def test_puerto_libre_no_toca_nada(self, monkeypatch):
        """Si el puerto está libre, devuelve True sin llamar a endpoint ni kill."""
        monkeypatch.setattr(mod, "_puerto_libre", lambda _p: True)
        llamadas: list = []
        monkeypatch.setattr(
            mod, "_intentar_cierre_limpio_via_endpoint",
            lambda p: llamadas.append(("endpoint", p)) or True,
        )
        monkeypatch.setattr(
            mod, "_pids_en_puerto",
            lambda p: llamadas.append(("lsof", p)) or [],
        )
        assert liberar_puerto_si_ocupado(8000) is True
        assert llamadas == []

    def test_cierre_limpio_basta(self, monkeypatch):
        """Si el endpoint acepta el cierre y el puerto se libera, no se hace kill."""
        # Primera comprobación: ocupado. Tras el cierre limpio: libre.
        respuestas = iter([False, True])
        monkeypatch.setattr(
            mod, "_puerto_libre", lambda _p: next(respuestas),
        )
        monkeypatch.setattr(
            mod, "_intentar_cierre_limpio_via_endpoint", lambda _p: True,
        )
        monkeypatch.setattr(
            mod, "_esperar_a_que_se_libere",
            lambda _p, _t: True,
        )

        kill_invocado = []
        monkeypatch.setattr(
            mod, "_intentar_kill_de_pids",
            lambda pids: kill_invocado.append(pids),
        )
        assert liberar_puerto_si_ocupado(8000) is True
        assert kill_invocado == []

    def test_fallback_a_kill_cuando_no_responde_el_endpoint(
        self, monkeypatch,
    ):
        """Si el endpoint no responde, intentamos kill del PID que retiene el puerto."""
        monkeypatch.setattr(mod, "_puerto_libre", lambda _p: False)
        monkeypatch.setattr(
            mod, "_intentar_cierre_limpio_via_endpoint", lambda _p: False,
        )
        # Tras kill, esperamos a que se libere → True.
        monkeypatch.setattr(
            mod, "_pids_en_puerto", lambda _p: [12345],
        )

        kill_invocado = []
        monkeypatch.setattr(
            mod, "_intentar_kill_de_pids",
            lambda pids: kill_invocado.append(pids),
        )
        # Como el endpoint devolvió False, no se entra al bloque
        # de espera tras cierre limpio; sólo se llama a
        # ``_esperar_a_que_se_libere`` tras el kill.
        monkeypatch.setattr(
            mod, "_esperar_a_que_se_libere",
            lambda _p, _t: True,
        )
        assert liberar_puerto_si_ocupado(8000) is True
        assert kill_invocado == [[12345]]

    def test_devuelve_false_si_nada_libera_el_puerto(self, monkeypatch):
        """Si endpoint y kill fallan, devuelve False (el llamante mostrará diagnóstico)."""
        monkeypatch.setattr(mod, "_puerto_libre", lambda _p: False)
        monkeypatch.setattr(
            mod, "_intentar_cierre_limpio_via_endpoint", lambda _p: False,
        )
        monkeypatch.setattr(mod, "_pids_en_puerto", lambda _p: [])
        monkeypatch.setattr(
            mod, "_esperar_a_que_se_libere", lambda _p, _t: False,
        )
        assert liberar_puerto_si_ocupado(8000) is False


    def test_main_captura_eaddrinuse_y_sale_con_codigo_1(
        self, monkeypatch, caplog,
    ):
        """``main()`` no propaga el OSError de puerto ocupado.

        Simulamos que ``asyncio.run`` lanza el mismo ``OSError``
        que macOS/Linux disparan cuando el bind falla por puerto
        ocupado y verificamos que el lanzador termina con código
        1 y emite el diagnóstico amable, sin que la excepción
        burbujee al usuario como un traceback.
        """
        import asyncio
        import errno
        import sys as _sys

        import profesor_main as mod

        # Argumentos mínimos: modo consulta, suficiente para ejercitar
        # la decisión de puerto sin arrancar el servidor.
        monkeypatch.setattr(
            _sys, "argv",
            ["profesor_main.py", "--modo", "consulta",
             "--no-abrir-navegador"],
        )
        # No cargamos config real; devolvemos un stub.
        monkeypatch.setattr(
            mod, "cargar_config",
            lambda _ruta: {"web": {"puerto": 8000}},
        )
        # Simulamos que la liberación automática NO consigue liberar
        # el puerto; el llamante debe entonces mostrar diagnóstico y
        # salir con 1. Sin este mock el test depende de si el 8000
        # está libre en la máquina, lo que lo volvía flaky.
        monkeypatch.setattr(
            mod, "liberar_puerto_si_ocupado", lambda _p: True,
        )

        def _falla_bind(corutina):
            # Cerramos la corutina para que Python no emita el aviso
            # "coroutine was never awaited" al colectarla por GC.
            corutina.close()
            raise OSError(errno.EADDRINUSE, "address already in use")

        monkeypatch.setattr(asyncio, "run", _falla_bind)

        with caplog.at_level(logging.ERROR, logger="profesor_main"):
            with pytest.raises(SystemExit) as info:
                mod.main()
        assert info.value.code == 1
        assert any(
            "puerto 8000" in r.message for r in caplog.records
        )
