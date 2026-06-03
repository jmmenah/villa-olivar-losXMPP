"""Comprobación end-to-end del endpoint SSE del panel del supervisor.

Verifica, contra un supervisor ya arrancado en local, los puntos
exactos donde puede originarse el aviso *"Conexión con el supervisor
perdida"* del banner del panel:

1. ``GET /supervisor/api/stream`` responde 200 con
   ``Content-Type: text/event-stream``.
2. El primer evento que llega es ``event: state`` con un cuerpo JSON
   válido que incluye ``supervisor.es_vivo``.
3. Mientras la conexión sigue abierta y nadie publica eventos, el
   servidor emite comentarios ``: keepalive`` periódicos (cada
   ``KEEPALIVE_SSE_SEGUNDOS`` segundos, definidos en handlers.py).

El script imprime cada paso con una marca temporal para que sea
trivial ver cuál falla. Su utilidad es **diagnóstica**: si el banner
aparece y este script termina con todos los pasos en OK, sabemos
que la infraestructura SSE está sana y el banner viene de una
carrera en el momento del cierre (cubierta por los guards de
``conectarSSE`` / ``onerror`` en supervisor.js).

Uso::

    # Arrancar el supervisor en modo consulta en otra terminal
    python profesor_main.py --modo consulta --no-abrir-navegador

    # Lanzar el diagnóstico
    python herramientas/diagnostico_sse.py

    # Con otro puerto / host
    python herramientas/diagnostico_sse.py --url http://localhost:8000

El código de salida es 0 si todos los pasos pasan, 1 en caso
contrario.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from typing import Optional
from urllib.parse import urlparse


# Tiempo total de observación. Debe superar
# ``KEEPALIVE_SSE_SEGUNDOS`` (15 s en la configuración por defecto)
# para que veamos al menos un keepalive sin necesidad de inyectar
# eventos sintéticos.
SEGUNDOS_OBSERVACION_DEFECTO = 18

# Sufijo del endpoint que sirve el SSE.
RUTA_STREAM = "/supervisor/api/stream"

# Tamaño del buffer de lectura por iteración. Lo suficientemente
# pequeño para que veamos los chunks tal y como llegan.
TAMANO_BUFFER = 4096


def _ahora() -> str:
    """Marca temporal HH:MM:SS.mmm para el log del diagnóstico."""
    ahora = time.time()
    estructura = time.localtime(ahora)
    milisegundos = int((ahora - int(ahora)) * 1000)
    texto = time.strftime("%H:%M:%S", estructura)
    resultado = f"{texto}.{milisegundos:03d}"
    return resultado


def _log(nivel: str, mensaje: str) -> None:
    """Línea de log con marca temporal y prefijo de nivel uniformes."""
    print(f"[{_ahora()}] {nivel:7s} {mensaje}", flush=True)


def conectar(url: str, segundos_observacion: int) -> int:
    """Realiza el diagnóstico contra ``url`` y devuelve el código exit.

    Implementación sin dependencias externas (sólo ``socket``) para
    poder lanzarse en cualquier entorno donde corra el supervisor,
    sin requerir ``httpx``/``aiohttp``.
    """
    componentes = urlparse(url)
    host = componentes.hostname or "localhost"
    puerto = componentes.port or 80
    ruta = (componentes.path.rstrip("/") + RUTA_STREAM) or RUTA_STREAM

    _log("INFO", f"Conectando a {host}:{puerto}{ruta}")

    pasos_ok = 0
    pasos_total = 4
    sock: Optional[socket.socket] = None

    try:
        sock = socket.create_connection((host, puerto), timeout=5)
        sock.settimeout(segundos_observacion + 2)

        peticion = (
            f"GET {ruta} HTTP/1.1\r\n"
            f"Host: {host}:{puerto}\r\n"
            "Accept: text/event-stream\r\n"
            "Connection: keep-alive\r\n"
            "\r\n"
        )
        sock.sendall(peticion.encode("utf-8"))
        _log("INFO", "Petición GET enviada — esperando cabeceras")

        bruto = b""
        fin_cabeceras = -1
        # Leemos hasta encontrar el separador de cabecera/cuerpo. La
        # cabecera de aiohttp es pequeña, así que un único read suele
        # bastar; aun así, hacemos un bucle defensivo.
        while fin_cabeceras < 0:
            chunk = sock.recv(TAMANO_BUFFER)
            if not chunk:
                _log("ERROR", "El servidor cerró antes de cabeceras")
                return 1
            bruto += chunk
            fin_cabeceras = bruto.find(b"\r\n\r\n")

        cabeceras = bruto[:fin_cabeceras].decode("utf-8", "replace")
        linea_estado = cabeceras.splitlines()[0]
        if "200" in linea_estado:
            pasos_ok += 1
            _log("OK", f"Paso 1/4 — {linea_estado}")
        else:
            _log("FAIL", f"Paso 1/4 — esperaba 200, recibí {linea_estado}")
            return 1

        # ── Paso 2: Content-Type correcto ────────────────────────
        cabeceras_lower = cabeceras.lower()
        if "content-type: text/event-stream" in cabeceras_lower:
            pasos_ok += 1
            _log("OK", "Paso 2/4 — Content-Type: text/event-stream")
        else:
            _log(
                "FAIL",
                "Paso 2/4 — Content-Type no es text/event-stream",
            )
            return 1

        # ── Paso 3: primer evento es 'state' con cuerpo válido ───
        cuerpo = bruto[fin_cabeceras + 4:]
        marca_inicio = time.time()
        while (
            b"\n\n" not in cuerpo
            and time.time() - marca_inicio < segundos_observacion
        ):
            chunk = sock.recv(TAMANO_BUFFER)
            if not chunk:
                break
            cuerpo += chunk

        primer_bloque = cuerpo.split(b"\n\n", 1)[0].decode("utf-8")
        es_state = "event: state" in primer_bloque
        try:
            json_str = primer_bloque.split("data:", 1)[1].strip()
            payload = json.loads(json_str)
            es_vivo = payload.get("supervisor", {}).get("es_vivo")
            modo = payload.get("supervisor", {}).get("modo")
        except (IndexError, ValueError):
            payload = None
            es_vivo = None
            modo = None

        if es_state and payload is not None:
            pasos_ok += 1
            _log(
                "OK",
                f"Paso 3/4 — primer evento 'state' "
                f"(modo={modo!r}, es_vivo={es_vivo})",
            )
        else:
            _log("FAIL", "Paso 3/4 — primer evento no es state o JSON inválido")
            _log("DEBUG", f"  bloque recibido: {primer_bloque!r}")
            return 1

        # ── Paso 4: keepalive periódico ──────────────────────────
        _log(
            "INFO",
            f"Esperando keepalive ({segundos_observacion} s)…",
        )
        objetivo = marca_inicio + segundos_observacion
        keepalive_visto = b": keepalive" in cuerpo
        while not keepalive_visto and time.time() < objetivo:
            restante = max(1, int(objetivo - time.time()))
            sock.settimeout(restante)
            try:
                chunk = sock.recv(TAMANO_BUFFER)
            except socket.timeout:
                break
            if not chunk:
                break
            cuerpo += chunk
            if b": keepalive" in cuerpo:
                keepalive_visto = True

        if keepalive_visto:
            pasos_ok += 1
            _log("OK", "Paso 4/4 — keepalive recibido")
        else:
            _log(
                "WARN",
                "Paso 4/4 — no se recibió keepalive en el plazo. "
                "El servidor podría tener KEEPALIVE_SSE_SEGUNDOS "
                "demasiado alto, o algún proxy intermedio cierra "
                "conexiones idle. El banner se justificaría en este "
                "caso.",
            )

    except (socket.timeout, ConnectionError, OSError) as error:
        _log("ERROR", f"Fallo de socket: {error}")
        return 1
    finally:
        if sock is not None:
            sock.close()

    _log(
        "INFO",
        f"Diagnóstico terminado — {pasos_ok}/{pasos_total} pasos OK.",
    )
    codigo_salida = 0 if pasos_ok == pasos_total else 1
    return codigo_salida


def main() -> None:
    """Punto de entrada del script."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--url",
        default="http://localhost:8000",
        help=(
            "URL base del supervisor (default: http://localhost:8000)"
        ),
    )
    parser.add_argument(
        "--segundos",
        type=int,
        default=SEGUNDOS_OBSERVACION_DEFECTO,
        help=(
            "Segundos a observar el stream "
            f"(default: {SEGUNDOS_OBSERVACION_DEFECTO})"
        ),
    )
    args = parser.parse_args()
    sys.exit(conectar(args.url, args.segundos))


if __name__ == "__main__":
    main()
