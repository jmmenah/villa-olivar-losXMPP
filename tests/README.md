# Prueba de conexión XMPP

Script que verifica que el servidor XMPP es alcanzable y que un agente SPADE
puede registrarse y conectarse correctamente.

## Requisitos previos

### 1. Dependencias Python

Asegurarse de tener instaladas las dependencias del proyecto:

```bash
pip install spade pyyaml
```

### 2. Servidor XMPP en funcionamiento

Según el perfil que se quiera probar, es necesario tener disponible el
servidor XMPP correspondiente.

#### Perfil `local` (localhost:5222)

Se necesita un servidor XMPP corriendo en la máquina local. La opción
recomendada es **Prosody**, que se instala así:

- **macOS** (con Homebrew):

  ```bash
  brew install prosody
  brew services start prosody
  ```

- **Ubuntu / Debian**:

  ```bash
  sudo apt install prosody
  sudo systemctl start prosody
  ```

- **Docker** (alternativa multiplataforma):

  ```bash
  docker run -d --name prosody \
    -p 5222:5222 \
    -e DOMAIN=localhost \
    -e ALLOW_REGISTRATION=true \
    prosody/prosody
  ```

> **Importante:** El servidor local debe tener habilitado el registro
> automático de usuarios (`allow_registration = true` en la configuración
> de Prosody) para que el agente de prueba pueda auto-registrarse.

#### Perfil `servidor` (sinbad2.ujaen.es:8022)

No requiere instalación local. Solo es necesario:

- Estar conectado a la **red de la Universidad de Jaén** (o a la VPN de la
  UJA si se trabaja desde fuera del campus).
- Que el servidor `sinbad2.ujaen.es` esté encendido y con el servicio XMPP
  activo en el puerto **8022**.

## Ejecución

Ejecutar desde la **raíz del proyecto** (donde está `config.yaml`):

```bash
# Probar solo la conexión local
python -m tests.test_conexion_xmpp local

# Probar solo la conexión al servidor de la asignatura
python -m tests.test_conexion_xmpp servidor

# Probar ambos perfiles (opción por defecto)
python -m tests.test_conexion_xmpp
```

## Qué comprueba la prueba

Para cada perfil seleccionado se ejecutan dos pasos:

| Paso | Descripción | Qué verifica |
|------|-------------|--------------|
| **1. Alcanzabilidad de red** | Abre una conexión TCP al puerto del servidor | Que el servidor está encendido, el puerto no está bloqueado por firewall y el nombre de host se resuelve |
| **2. Conexión SPADE** | Crea un agente temporal, lo registra y lo conecta | Que el protocolo XMPP funciona, que el auto-registro está habilitado y que el agente se mantiene vivo |

## Interpretación de resultados

### Prueba superada

```
[INFO] ============================================================
[INFO] Probando perfil: local (localhost:5222)
[INFO] ============================================================
[INFO] [Paso 1] Verificando alcanzabilidad del puerto...
[INFO]   OK: Puerto 5222 abierto en localhost
[INFO] [Paso 2] Conectando agente SPADE de prueba...
[INFO]   Intentando conectar agente: prueba_conexion@localhost (puerto 5222)
[INFO]   ¡Conexión exitosa! El agente prueba_conexion@localhost está vivo.
[INFO]   Agente prueba_conexion@localhost detenido correctamente.
[INFO]   RESULTADO: Perfil 'local' → CORRECTO
```

### Prueba fallida: servidor no alcanzable

```
[WARNING]   No se pudo conectar a localhost:5222 — [Errno 61] Connection refused
[ERROR]   FALLO: El servidor localhost:5222 no es alcanzable.
[ERROR]   Posibles causas:
[ERROR]     - El servidor XMPP no está arrancado
[ERROR]     - El firewall bloquea el puerto 5222
[ERROR]     - El nombre de host 'localhost' no se resuelve
```

**Solución:** Arrancar el servidor XMPP local (ver sección de requisitos
previos).

### Prueba fallida: agente no se conecta

```
[INFO]   OK: Puerto 5222 abierto en localhost
[ERROR]   El agente prueba_conexion@localhost no está vivo tras el arranque.
[ERROR]   RESULTADO: Perfil 'local' → FALLO
```

**Posibles causas:**
- El servidor XMPP no tiene habilitado el registro automático de usuarios.
- El servidor rechaza la conexión por alguna política de seguridad.
- Problema de compatibilidad con la versión de SPADE o aioxmpp.

## Resolución de problemas frecuentes

| Problema | Causa probable | Solución |
|----------|---------------|----------|
| `Connection refused` en local | Prosody no está arrancado | `brew services start prosody` o `sudo systemctl start prosody` |
| `Connection refused` en servidor | No hay acceso a la red UJA | Conectarse a la VPN de la Universidad de Jaén |
| `Timeout` en servidor | Firewall o servidor apagado | Verificar con el profesor que `sinbad2.ujaen.es` está activo |
| El agente no se registra | Auto-registro deshabilitado | Añadir `allow_registration = true` en la configuración de Prosody |
| Error de SSL/TLS | `verificar_seguridad` activado | En `config.yaml`, comprobar que `verificar_seguridad: false` para desarrollo |
