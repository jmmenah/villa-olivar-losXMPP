# Guia de verificacion del Nivel 3

## Documento de verificacion para el profesor

**Grupo:** _[nombre del grupo]_
**Miembros:** _[nombres completos y correos]_
**Hito maximo:** _[1-6]_
**Fecha:** _[fecha de entrega]_

---

## Seccion A — Pruebas automatizadas

### A.1. Arrancar Ollama

```bash
# Arrancar el contenedor de Ollama
docker compose up -d ollama

# Verificar que responde
curl http://localhost:11434
# Salida esperada: Ollama is running

# Descargar el modelo (si no esta descargado)
docker exec ollama-villa-olivar ollama pull llama3.2:3b
```

### A.2. Ejecutar las pruebas

```bash
# Activar el entorno virtual
source venv-nivel3/bin/activate

# Ejecutar todas las pruebas
pytest tests/ -v --timeout=120

# O ejecutar por categorias:

# 1. Pruebas de logica pura (sin red ni LLM)
pytest tests/test_logica_*.py tests/test_ontologia.py -v

# 2. Pruebas de Agent Cards (sin servidor)
pytest tests/test_agent_cards.py -v

# 3. Pruebas de agentes A2A (requieren Ollama)
pytest tests/test_agente_a2a.py -v --timeout=60

# 4. Pruebas de integracion (requieren todos los agentes activos)
pytest tests/test_integracion_a2a.py -v --timeout=120

# 5. Pruebas de negociacion (requieren todos los agentes activos)
pytest tests/test_negociacion_a2a.py -v --timeout=120

# 6. Pruebas de interoperabilidad (requieren agentes de otros grupos)
pytest tests/test_interoperabilidad.py -v --timeout=120
```

### A.3. Salida esperada

_[Pegar aqui la salida de `pytest tests/ -v` correspondiente al hito alcanzado. Tambien se debe incluir el fichero `resultado_tests_nivel3.txt` en la raiz del repositorio.]_

```
=== Ejemplo de salida esperada para el Hito 1 ===

tests/test_logica_centralita.py::test_... PASSED
tests/test_logica_bomberos.py::test_... PASSED
tests/test_ontologia.py::test_... PASSED
tests/test_agent_cards.py::test_agent_card_centralita_valida PASSED
tests/test_agente_a2a.py::test_servidor_a2a_responde PASSED
tests/test_agente_a2a.py::test_task_send_devuelve_completed PASSED
tests/test_herramientas_adk.py::test_functiontools_integradas PASSED

======= X passed in Y.ZZs =======
```

---

## Seccion B — Ejecucion de prueba del sistema

### B.1. Arrancar los cinco agentes A2A

```bash
# Terminal 1: Asegurarse de que Ollama esta activo
docker compose up -d ollama

# Terminal 2: Arrancar todos los agentes
source venv-nivel3/bin/activate
python main.py
```

**Salida esperada del lanzador:**

```
[INFO] Cargando configuracion desde config.yaml...
[INFO] Perfil A2A activo: local (localhost, puerto base: 80XX)
[INFO] Arrancando agente centralita en http://localhost:80X0 ...
[INFO] Arrancando agente bomberos en http://localhost:80X1 ...
[INFO] Arrancando agente sanitario en http://localhost:80X2 ...
[INFO] Arrancando agente policia en http://localhost:80X3 ...
[INFO] Arrancando agente municipal en http://localhost:80X4 ...
[INFO] Todos los agentes A2A activos. Esperando peticiones...
```

_[Sustituir 80XX por los puertos asignados al grupo.]_

### B.2. Verificar que las Agent Cards son accesibles

```bash
# Verificar cada Agent Card
for port in 80X0 80X1 80X2 80X3 80X4; do
  echo "=== Puerto $port ==="
  curl -s http://localhost:$port/.well-known/agent.json | python -m json.tool
  echo
done
```

**Salida esperada (ejemplo para Centralita):**

```json
{
    "name": "centralita_villa_olivar",
    "description": "Centralita 112 del sistema de emergencias de Villa Olivar...",
    "url": "http://localhost:80X0",
    "version": "1.0.0",
    "capabilities": {
        "streaming": true,
        "pushNotifications": false
    },
    "skills": [
        {
            "id": "clasificar_emergencia",
            "name": "Clasificacion de emergencias",
            "description": "..."
        }
    ]
}
```

### B.3. Enviar un escenario de emergencia con `curl`

```bash
# Enviar un escenario de emergencia a la Centralita
curl -X POST http://localhost:80X0/ \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tasks/send",
    "params": {
      "id": "test-emergencia-001",
      "message": {
        "role": "user",
        "parts": [
          {
            "type": "text",
            "text": "{\"tipo_mensaje\": \"alerta_emergencia\", \"id_emergencia\": \"INC-2026-001\", \"tipo_emergencia\": \"incendio\", \"ubicacion\": {\"direccion\": \"Calle Mayor 15, Villa Olivar\", \"coordenadas\": {\"latitud\": 37.77, \"longitud\": -3.79}}, \"prioridad\": \"alta\", \"descripcion\": \"Incendio en edificio de viviendas, tercera planta. Humo visible desde la calle.\", \"marca_temporal\": \"2026-04-12T10:30:00Z\"}"
          }
        ]
      }
    },
    "id": "1"
  }'
```

### B.4. Traza de ejemplo

_[Pegar aqui la salida real del sistema al procesar el escenario de emergencia. Debe mostrar la coordinacion entre los agentes: la Centralita clasifica, despacha a los especialistas via A2A, y devuelve el InformeResolucion.]_

_[Se puede utilizar como referencia el fichero `ejemplos/traza_ejecucion_nivel3.txt`.]_

---

## Seccion C — Informacion del grupo

### C.1. Puerto base asignado

| Dato | Valor |
|------|-------|
| Puerto base | _[80XX]_ |
| Centralita | _[80X0]_ |
| Bomberos | _[80X1]_ |
| Sanitario | _[80X2]_ |
| Policia | _[80X3]_ |
| Municipal | _[80X4]_ |

### C.2. Modelo LLM utilizado

| Dato | Valor |
|------|-------|
| Modelo local | _[ej: llama3.2:3b]_ |
| Modelo servidor | _[ej: llama3:8b]_ |
| RAM disponible | _[ej: 16 GB]_ |

### C.3. Hito alcanzado

| Hito | Descripcion | Alcanzado |
|------|-------------|-----------|
| 1 | Infraestructura A2A y primer agente desplegado | [ ] |
| 2 | Tres agentes A2A con comunicacion | [ ] |
| 3 | Cinco agentes A2A con coordinacion completa | [ ] |
| 4 | Contract Net sobre A2A y respuesta al coordinador | [ ] |
| 5 | Interoperabilidad entre grupos y escenarios de cascada | [ ] |
| 6 | Excelencia: sistema robusto con evaluacion automatica | [ ] |

---

*Guia de verificacion del Nivel 3 — Proyecto Villa Olivar — Sistemas Multiagente — Universidad de Jaen*
