"""Cliente A2A que la batería de pruebas del profesor invoca.

Este paquete contiene el cliente A2A asíncrono que el lanzador
`coordinador_main.py` y los tests de `tests/profesor/integracion/`
usan internamente para interactuar con la Centralita del grupo
evaluado: descubrir agentes en el registro central, leer Agent
Cards, enviar Tasks y consultar su estado.

El nombre del paquete (`cliente_pruebas`) describe su rol en el
proyecto —cliente operado por la batería de pruebas—; la clase
pública (`ClienteCoordinador`) describe a quién representa: el
coordinador del profesor que ejecuta la evaluación.

Es idéntico al `cliente_pruebas/` de la rama hermana
`examen-alumno`, donde se publica para que el grupo pueda
ejecutar la misma batería contra su propio sistema antes del
examen.

Las pruebas unitarias del cliente viven en
`tests/profesor/cliente_pruebas/` y se ejecutan con mocks puros
(`httpx.MockTransport`), sin conectar contra ningún sistema real.
"""

from cliente_pruebas.cliente import (
    ClienteCoordinador,
    GrupoDescubierto,
    NOMBRE_PROYECTO_POR_DEFECTO,
    RespuestaTask,
    agrupar_descriptores_por_grupo,
)

__all__ = [
    "ClienteCoordinador",
    "GrupoDescubierto",
    "NOMBRE_PROYECTO_POR_DEFECTO",
    "RespuestaTask",
    "agrupar_descriptores_por_grupo",
]
