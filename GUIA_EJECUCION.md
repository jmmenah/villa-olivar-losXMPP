# Guía de Ejecución y Pruebas — Sistema de Emergencias Villa Olivar (Nivel 1)

Este documento detalla los requisitos previos, el proceso de instalación y las instrucciones para ejecutar tanto el sistema multiagente principal como la batería de pruebas automatizadas.

## 1. Requisitos Previos

Antes de ejecutar el proyecto, asegúrate de tener instalado el siguiente software:
* **Python:** Versión 3.10 o superior.
* **Servidor XMPP:** * Para desarrollo local: Un servidor XMPP instalado y en ejecución (como Prosody o ejabberd) configurado con el dominio `localhost`.
  * Para ejecución remota: Conexión a internet para conectar al servidor del laboratorio (`sinbad2.ujaen.es`).

## 2. Instalación y Preparación del Entorno

Es una buena práctica utilizar un entorno virtual para aislar las dependencias del proyecto.

1. **Abre un terminal** en el directorio raíz del proyecto (`villa-olivar-nivel1`).
2. **Crea el entorno virtual:**
   ```bash
   python -m venv .venv
   ```
3. **Activa el entorno virtual:**
   * En **Windows** (PowerShell/CMD):
     ```bash
     .\.venv\Scripts\activate
     ```
   * En **Linux / macOS**:
     ```bash
     source .venv/bin/activate
     ```
4. **Instala las dependencias:**
   Asegúrate de que el entorno virtual esté activo (debe aparecer `(.venv)` en tu terminal) e instala las librerías necesarias ejecutando:
   ```bash
   pip install -r requirements.txt
   ```

## 3. Configuración del Sistema

Toda la configuración de red y credenciales se centraliza en el archivo `config.yaml`. No es necesario modificar el código fuente para cambiar de entorno.

1. Abre `config.yaml`.
2. Busca la variable `perfil_xmpp_activo`.
3. Establece el valor según dónde vayas a ejecutar los agentes:
   * `"local"`: Para ejecutar contra tu servidor Prosody/ejabberd en tu propio ordenador.
   * `"servidor"`: Para conectar al servidor de la UJA (`sinbad2.ujaen.es`).

## 4. Ejecución del Sistema Principal

Para iniciar la simulación y arrancar todos los agentes definidos en la configuración:

1. Asegúrate de tener el entorno virtual activado.
2. Ejecuta el archivo principal:
   ```bash
   python main.py
   ```
3. **Comportamiento esperado:** Verás en la consola los registros (logs) indicando que los agentes se están conectando. Tras unos 5 segundos de espera, el sistema inyectará automáticamente una alerta de emergencia (ej. "INCENDIO EN SECTOR 7") y los agentes comenzarán a coordinarse.
4. Para detener la ejecución de forma limpia, pulsa `Ctrl + C` en la terminal.

## 5. Ejecución de los Tests Automatizados

El proyecto incluye una suite de pruebas automatizadas utilizando `pytest` en la carpeta `/tests/`.

Para ejecutar las pruebas:

* **Ejecutar TODOS los tests:**
  ```bash
  pytest tests/
  ```

* **Ejecutar un archivo de test específico:**
  Si solo quieres comprobar la lógica de un agente concreto (por ejemplo, el bombero), puedes llamar directamente a su archivo de pruebas:
  ```bash
  pytest tests/test_logica_bomberos.py
  ```

* **Ejecutar tests con mayor nivel de detalle (Verbose):**
  Para ver exactamente qué prueba está pasando o fallando con más información en consola:
  ```bash
  pytest -v tests/
  ```