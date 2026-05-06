# Despliegue del registro en `sinbad2.ujaen.es` — runbook

> Pasos concretos a ejecutar **en el servidor**. Asume:
> - Acceso SSH con permisos Docker (confirmado por el profesor).
> - Puerto 8020 abierto en el firewall (también confirmado).
> - El repo de la asignatura ya está clonado en **`/opt/repo`** y la imagen
>   actualmente en uso es `prosodyim/prosody:0.12`. Esta nueva versión
>   sustituye a esa imagen por la combinada XMPP+Registro
>   `ssmmaa/xmpp-registro:0.1`, **construida sobre la misma
>   base** (`prosodyim/prosody:0.12`), con lo que el cambio operativo es
>   incremental: misma imagen Prosody, ahora con un proceso uvicorn al lado
>   supervisado por s6-overlay.
>
> Tiempo estimado: 10-15 minutos la primera vez.

## Resultado esperado

Tras seguir este runbook:

- `http://sinbad2.ujaen.es:8020/health` devuelve 200 OK con
  `proyectos_hospedados: ["villa-olivar"]`.
- `sinbad2.ujaen.es:8022` acepta conexiones XMPP (cliente-servidor).
- El contenedor `prosody-sinbad2` se reinicia automáticamente si cae
  (`restart: unless-stopped`).

---

## Prerrequisitos

En la máquina del profesor (donde se construyó la imagen, opcional si
construyes en remoto):

```bash
docker images | grep xmpp-registro
# debe aparecer ssmmaa/xmpp-registro:0.1
```

En `sinbad2.ujaen.es`:

```bash
docker --version       # ≥ 20.10
docker compose version # plugin v2 disponible
ss -tlnp | grep 8020   # debe estar vacío (puerto libre)
ls /opt/repo           # debe existir el clon del repo
```

---

## 1. Actualizar el repo y construir la imagen

```bash
ssh sinbad2.ujaen.es
cd /opt/repo
git pull
cd registro
docker build -t ssmmaa/xmpp-registro:0.1 .
```

Verificar:

```bash
docker images ssmmaa/xmpp-registro
```

> 📍 **Nota.** No hace falta reescribir desde cero. Como la imagen base es
> `prosodyim/prosody:0.12` (la que ya tenías), Docker reutiliza la mayoría
> de capas. La primera build descarga s6-overlay y las dependencias Python;
> las siguientes son rápidas si sólo cambia el código del registro.

---

## 2. Sustituir el `docker-compose.yml` actual

El compose actual de `/opt/repo/docker-compose.yml` (o donde lo tengas)
hace referencia a `prosodyim/prosody:0.12`. Hay que reemplazarlo por el
nuevo servicio combinado, que apunta a la imagen `ssmmaa/xmpp-registro:0.1`
y monta `proyectos.yaml` adicional.

Backup primero:

```bash
cd /opt/repo
cp docker-compose.yml docker-compose.yml.bak.$(date +%Y%m%d)
```

Sustituir por la versión del repo:

```bash
cp registro/despliegue/docker-compose.servidor.yml docker-compose.yml
```

El compose monta dos bind mounts:

```yaml
- ./prosody/prosody.cfg.lua:/etc/prosody/prosody.cfg.lua:ro
- ./registro/proyectos.yaml:/etc/registro/proyectos.yaml:ro
```

En `sinbad2` la config de Prosody vive en `/opt/repo/prosody/prosody.cfg.lua`
(misma ruta que ya usaba el compose anterior con `prosodyim/prosody:0.12`)
y el catálogo multi-proyecto en `/opt/repo/registro/proyectos.yaml`, así
que las rutas relativas del compose ya están alineadas con la realidad
del servidor — no hace falta editar nada.

---

## 3. Arrancar el contenedor

```bash
cd /opt/repo
docker compose down            # para el contenedor anterior (sólo Prosody)
docker compose up -d           # arranca el nuevo (Prosody + Registro)
```

Inspección inmediata:

```bash
docker compose logs -f --tail=60 prosody
```

En los logs deben aparecer **cuatro hitos**, en orden:

1. `[verificar-proyectos-yaml] OK: /etc/registro/proyectos.yaml presente.`
2. `[generar-cert-prosody]` (sólo en el primer arranque, si no hay cert).
3. Línea de Prosody con `Activated service 'c2s' on [*]:5222`.
4. Línea de uvicorn `Started server process` y, justo después, dos líneas
   JSON con `evento: arranque_servicio` y `evento: proyectos_cargados`.

Si la oneshot de verificación falla (el contenedor sale con código ≠ 0),
revisar que `proyectos.yaml` está en su sitio:

```bash
ls -l /opt/repo/registro/proyectos.yaml
ls -l /opt/repo/prosody/prosody.cfg.lua
docker compose logs prosody | grep -E '(verificar|ERROR)'
```

---

## 4. Verificación funcional

Desde **una máquina del aula o tu portátil con conexión a Internet**:

```bash
curl -s http://sinbad2.ujaen.es:8020/health | python3 -m json.tool
# → status: ok, proyectos_hospedados: ["villa-olivar"], ...
```

Para la verificación completa (alta, heartbeat, baja, errores 400/403/404,
reset administrativo), ejecutar el script `verificar_servicio.sh` con la
URL del servidor:

```bash
bash registro/despliegue/verificar_servicio.sh http://sinbad2.ujaen.es:8020
```

El script termina con código 0 y mensaje `23/23 pasos OK` si todos los
chequeos pasan; ≠ 0 en cuanto encuentra el primero que falla.

---

## 5. Operación rutinaria

### Añadir un proyecto nuevo

```bash
ssh sinbad2.ujaen.es
cd /opt/repo
nano registro/proyectos.yaml          # añadir el bloque del nuevo proyecto
docker compose restart prosody
docker compose logs --tail=20 prosody | grep proyectos_cargados
```

> Editar `registro/proyectos.yaml` modifica un fichero del repo. Si no
> quieres ensuciar git con cambios locales, añade el fichero a la lista de
> "supuestos sin cambios" con `git update-index --skip-worktree
> registro/proyectos.yaml` (revertible con `--no-skip-worktree`).

### Reset administrativo entre sesiones

Hasta que el agente supervisor del profesor esté implementado (decisión
§15·1 cerrada en el documento de discusión), el reset se hace con `curl`:

```bash
curl -X POST http://sinbad2.ujaen.es:8020/admin/proyectos/villa-olivar/reset
```

### Reinicio limpio del servicio

Si hay incidencia grave (decisión §15·5 — "reinicio en sesión nueva"):

```bash
cd /opt/repo
docker compose down
docker compose up -d
```

Notificar a los grupos para que reinicien sus agentes; los tokens
persistidos en `.runtime/tokens/` del lado cliente se reusan en el re-alta,
así que la recuperación es transparente.

---

## 6. Lista de comprobación final

- [ ] `docker compose ps` muestra `prosody-sinbad2` en estado `Up`.
- [ ] `docker compose logs prosody | grep -E '(c2s|Uvicorn|proyectos_cargados)'`
      enseña los tres hitos del arranque correcto.
- [ ] Desde el aula: `curl http://sinbad2.ujaen.es:8020/health` devuelve 200.
- [ ] Desde el aula: `nc -zv sinbad2.ujaen.es 8022` confirma que XMPP responde.
- [ ] El script `verificar_servicio.sh` con la URL del servidor termina con
      código 0 y mensaje `23/23 pasos OK`.

---

## 7. Rollback al estado anterior (sólo Prosody)

Si el nuevo despliegue presenta problemas y hay que volver al contenedor
sólo-Prosody mientras se diagnostica:

```bash
cd /opt/repo
docker compose down
mv docker-compose.yml docker-compose.yml.combinado
mv docker-compose.yml.bak.<fecha> docker-compose.yml
docker compose up -d
```

El registro REST queda inaccesible pero el XMPP sigue dando servicio. Una
vez resuelto, repetir el paso 2 con la versión combinada.
