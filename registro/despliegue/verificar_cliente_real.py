# -*- coding: utf-8 -*-
"""
Verificación §6.5 del plan: agente real (Centralita) usando ClienteRegistro.

Cubre los criterios pendientes de §7 que dependen del cliente del registro
lado agente:
  - Una Centralita simulada se da de alta con token persistido.
  - Mantiene heartbeats periódicos y aparece en el descubrimiento.
  - Se da de baja correctamente al apagarse.
  - Reinicio con .runtime/tokens/ intacto: el agente recupera el control
    de su entrada (la baja del segundo arranque tiene éxito porque usa
    el mismo token persistido).
  - Reinicio con .runtime/tokens/ borrado: el agente intenta darse de
    alta con un token nuevo y recibe 409 Conflict porque el id sigue
    vigente; tiene que esperar al TTL o llamar a un reset administrativo.

Uso:
    python registro/despliegue/verificar_cliente_real.py [URL_BASE]

URL_BASE por defecto: http://sinbad2.ujaen.es:8020
"""
from __future__ import annotations

import asyncio
import shutil
import sys
import tempfile
from pathlib import Path

# Permitir ejecutar el script desde la raíz del proyecto sin instalar el
# paquete; añadir VillaOlivar/ al PYTHONPATH si no está.
RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

# Importes después del ajuste de path.
from descubrimiento.cliente_registro import (  # noqa: E402
    ClienteRegistro,
    ErrorRegistro,
)


URL_BASE_DEFECTO: str = "http://sinbad2.ujaen.es:8020"
PROYECTO: str = "villa-olivar"
GRUPO: str = "gtest"
ROL: str = "centralita"
URL_A2A_SIMULADA: str = "http://192.168.1.99:8110"
URL_AGENT_CARD_SIMULADA: str = "http://192.168.1.99:8110/.well-known/agent.json"


def imprimir(prefijo: str, mensaje: str) -> None:
    print(f"  [{prefijo}] {mensaje}", flush=True)


async def fase_alta_y_heartbeat(
    url_base: str, directorio_tokens: Path
) -> None:
    """Alta del agente, dos heartbeats verificables y comprobación en /agentes."""
    imprimir("fase 1", f"alta + heartbeats con tokens en {directorio_tokens}")

    cliente = ClienteRegistro(
        base_url=url_base,
        proyecto=PROYECTO,
        nombre_agente="centralita",
        directorio_tokens=directorio_tokens,
        heartbeat_segundos=2,    # acelerado para la prueba
        timeout_segundos=5,
    )
    try:
        registro = await cliente.alta(
            grupo=GRUPO,
            rol=ROL,
            url_a2a=URL_A2A_SIMULADA,
            url_agent_card=URL_AGENT_CARD_SIMULADA,
        )
        assert registro["id"] == f"{GRUPO}.{ROL}", registro
        imprimir("ok", f"alta correcta — id devuelto: {registro['id']}")

        # Verificar que aparece en el descubrimiento por categoría.
        descubierto = await cliente.descubrir(rol=ROL)
        ids = [a["id"] for a in descubierto]
        assert f"{GRUPO}.{ROL}" in ids, f"no aparece en descubrimiento: {ids}"
        imprimir("ok", f"GET /agentes/{ROL} muestra el agente — {len(ids)} entrada(s)")

        # Dos heartbeats explícitos para confirmar la cabecera Authorization.
        await cliente.heartbeat()
        await cliente.heartbeat()
        imprimir("ok", "dos heartbeats con Authorization Bearer enviados")

        # Comprobar que el fichero del token se ha creado con permisos 0600.
        ruta_token = directorio_tokens / "centralita.token"
        assert ruta_token.is_file(), "no se creó el fichero de token"
        modo = ruta_token.stat().st_mode & 0o777
        assert modo == 0o600, f"permisos del token: {oct(modo)} (esperaba 0o600)"
        imprimir("ok", f"token persistido en {ruta_token} con permisos 0o600")

        # Baja explícita.
        await cliente.baja()
        imprimir("ok", "baja explícita completada")

        # Tras la baja no debe aparecer.
        descubierto_post = await cliente.descubrir(rol=ROL)
        post_ids = [a["id"] for a in descubierto_post]
        assert f"{GRUPO}.{ROL}" not in post_ids, post_ids
        imprimir("ok", "tras la baja el agente ya no aparece en /agentes/centralita")
    finally:
        await cliente.aclose()


async def fase_reinicio_token_intacto(
    url_base: str, directorio_tokens: Path
) -> None:
    """
    Tras la baja anterior, el id está libre. Un re-alta con el MISMO token
    persistido debe funcionar (201) y la baja con ese token también.
    """
    imprimir("fase 2", "reinicio con .runtime/tokens/ intacto")

    cliente = ClienteRegistro(
        base_url=url_base,
        proyecto=PROYECTO,
        nombre_agente="centralita",
        directorio_tokens=directorio_tokens,
        timeout_segundos=5,
    )
    try:
        await cliente.alta(
            grupo=GRUPO,
            rol=ROL,
            url_a2a=URL_A2A_SIMULADA,
            url_agent_card=URL_AGENT_CARD_SIMULADA,
        )
        imprimir("ok", "re-alta tras reinicio: 201 (id libre, token reusado)")

        await cliente.heartbeat()
        imprimir("ok", "heartbeat con el token persistido: 204")

        await cliente.baja()
        imprimir("ok", "baja con el token persistido: 204")
    finally:
        await cliente.aclose()


async def fase_reinicio_token_borrado(
    url_base: str,
    directorio_tokens: Path,
    directorio_tokens_perdido: Path,
) -> None:
    """
    Si el alumno borra .runtime/tokens/ y vuelve a arrancar el agente
    DESPUÉS del alta anterior pero ANTES del TTL, debe recibir 409
    porque el id sigue ocupado y el nuevo token no le da control.
    """
    imprimir("fase 3", "reinicio con tokens borrados antes del TTL")

    # Damos de alta con el token original.
    cliente_legitimo = ClienteRegistro(
        url_base, PROYECTO, "centralita",
        directorio_tokens=directorio_tokens, timeout_segundos=5,
    )
    try:
        await cliente_legitimo.alta(
            grupo=GRUPO,
            rol=ROL,
            url_a2a=URL_A2A_SIMULADA,
            url_agent_card=URL_AGENT_CARD_SIMULADA,
        )
        imprimir("ok", "alta del agente legítimo")

        # Simulamos que el alumno borra .runtime/tokens/ y reinicia.
        cliente_huerfano = ClienteRegistro(
            url_base, PROYECTO, "centralita",
            directorio_tokens=directorio_tokens_perdido, timeout_segundos=5,
        )
        try:
            error_capturado: ErrorRegistro | None = None
            try:
                await cliente_huerfano.alta(
                    grupo=GRUPO,
                    rol=ROL,
                    url_a2a=URL_A2A_SIMULADA,
                    url_agent_card=URL_AGENT_CARD_SIMULADA,
                )
            except ErrorRegistro as error:
                error_capturado = error
            assert error_capturado is not None, "se esperaba ErrorRegistro (409)"
            assert "409" in str(error_capturado), str(error_capturado)
            imprimir("ok", f"reintento con tokens borrados: 409 ({error_capturado})")
        finally:
            await cliente_huerfano.aclose()
    finally:
        # Limpieza: damos de baja con el token original para no dejar basura.
        await cliente_legitimo.baja()
        await cliente_legitimo.aclose()
        imprimir("ok", "limpieza: baja del agente legítimo")


async def reset_proyecto(url_base: str) -> None:
    """Limpia el catálogo del proyecto en el servidor."""
    import httpx
    async with httpx.AsyncClient(base_url=url_base, timeout=5) as http:
        respuesta = await http.post(f"/admin/proyectos/{PROYECTO}/reset")
        if respuesta.status_code != 204:
            raise SystemExit(
                f"No se pudo hacer reset previo: {respuesta.status_code}"
            )


async def principal(url_base: str) -> None:
    print(f"=== verificar_cliente_real.py contra {url_base} ===\n")

    # Reset para empezar con catálogo vacío.
    await reset_proyecto(url_base)
    imprimir("setup", f"reset previo de proyecto {PROYECTO}")

    # Usamos directorios temporales para no contaminar el .runtime/ del
    # proyecto durante la prueba.
    base_temporal = Path(tempfile.mkdtemp(prefix="vcr-tokens-"))
    tokens = base_temporal / "principal"
    tokens_perdidos = base_temporal / "perdidos"
    try:
        await fase_alta_y_heartbeat(url_base, tokens)
        print()
        await fase_reinicio_token_intacto(url_base, tokens)
        print()
        await fase_reinicio_token_borrado(url_base, tokens, tokens_perdidos)
    finally:
        shutil.rmtree(base_temporal, ignore_errors=True)
        await reset_proyecto(url_base)
        imprimir("teardown", "limpieza final del proyecto")

    print("\n✓ Las tres fases completadas con éxito.")


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else URL_BASE_DEFECTO
    asyncio.run(principal(url))
