"""Pruebas de que el supervisor no abre el navegador por su cuenta.

La apertura automática la gestiona en exclusiva ``profesor_main``
(``programar_apertura_navegador``), combinando la preferencia del
YAML con el flag CLI ``--no-abrir-navegador``. El supervisor no
debe invocar ``webbrowser.open`` aunque ``config.web.abrir_navegador``
sea ``true``; si lo hiciera, en modo activo se abrirían dos
pestañas (una desde el supervisor y otra desde el lanzador).
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from agente_profesor.agente_supervisor import SupervisorEmergencias
from tests.agente_profesor._helpers_supervisor import (
    construir_supervisor, cerrar_supervisor,
)


@pytest.mark.asyncio
async def test_supervisor_no_invoca_webbrowser_aunque_yaml_lo_pida(
    tmp_path: Path, monkeypatch,
) -> None:
    """Aunque ``web.abrir_navegador: true``, el supervisor no abre nada.

    Construimos el supervisor con un cargador vacío y arrancamos el
    servidor web; mockeamos ``webbrowser.open`` antes para detectar
    cualquier invocación. La aserción comprueba que el contador
    queda en 0, lo que fija el contrato: la apertura es
    responsabilidad exclusiva del lanzador.
    """
    aperturas: list[str] = []

    import webbrowser  # noqa: WPS433 — import local intencional

    monkeypatch.setattr(
        webbrowser, "open",
        lambda url, *args, **kwargs: aperturas.append(url) or True,
    )

    supervisor = construir_supervisor(
        tmp_path,
        lambda _req: httpx.Response(200, json={}),
        grupos=[],
    )
    # Forzamos ``abrir_navegador: True`` en el config, que es el
    # caso peligroso: en la versión anterior el supervisor habría
    # abierto el navegador aquí.
    supervisor.config_supervisor["web"]["abrir_navegador"] = True
    # Usamos un puerto efímero para no chocar con nada en CI.
    supervisor.config_supervisor["web"]["puerto"] = 0
    supervisor.config_supervisor["web"]["host"] = "127.0.0.1"

    try:
        await supervisor._arrancar_servidor_web()  # noqa: SLF001
    finally:
        await cerrar_supervisor(supervisor)

    assert aperturas == [], (
        "El supervisor abrió el navegador por su cuenta; eso provoca "
        "dos pestañas en modo activo porque el lanzador también lo hace."
    )
