# Migración del contenedor en `sinbad2.ujaen.es`

> Runbook específico para migrar el contenedor actual (sólo Prosody) al
> nuevo contenedor combinado (Prosody + Registro REST) en `sinbad2.ujaen.es`.
>
> Estado de partida (lo que ya tienes):
> - `/opt/repo/` con el clon completo del repositorio (incluye
>   `/opt/repo/registro/` con el `Dockerfile` y todo el código).
> - `/opt/prosody-docker/` con el `docker-compose.yml` actual, los
>   directorios `prosody/`, `certs/` y el volumen `prosody-sma-data`.
>
> Estado al terminar:
> - El mismo `/opt/prosody-docker/` apuntando a la imagen combinada.
> - Un fichero nuevo: `/opt/prosody-docker/prosody/proyectos.yaml`.
> - El servicio sirve XMPP en `:8022` (igual que antes) y registro REST en
>   `:8020` (nuevo).
>
> Tiempo estimado: 10 minutos. Sin downtime apreciable salvo el `docker
> compose down`/`up` (≈ 5 segundos).

---

## 0. Acceso

```bash
ssh sinbad2.ujaen.es
```

A partir de aquí todos los comandos se ejecutan **en el servidor**.

---

## 1. Backup del estado actual

Antes de tocar nada, salvaguarda lo que cambia. Si algo va mal puedes
volver atrás con un `cp` y un `docker compose up -d`.

```bash
cd /opt/prosody-docker
cp docker-compose.yml docker-compose.yml.bak.$(date +%Y%m%d_%H%M)
ls -la docker-compose.yml.bak.*
```

Esperado: aparece el fichero de backup con la fecha del día.

---

## 2. Actualizar el código del registro en `/opt/repo`

```bash
cd /opt/repo
git pull
ls registro/Dockerfile registro/proyectos.yaml registro/s6
```

Esperado: el `git pull` no devuelve errores; los tres paths existen
(el último es un directorio, `ls` muestra su contenido).

---

## 3. Construir la imagen combinada

```bash
cd /opt/repo/registro
docker build -t ssmmaa/xmpp-registro:0.1 .
```

La primera build descarga `prosodyim/prosody:0.12` (que ya tendrás en
caché), s6-overlay (~1 MB) e instala Python 3.12 + dependencias del
registro. Tarda 1-3 minutos.

Verificar:

```bash
docker images ssmmaa/xmpp-registro
```

Esperado: aparece la imagen con tag `nivel3`.

---

## 4. Desplegar `proyectos.yaml`

```bash
cp /opt/repo/registro/proyectos.yaml /opt/prosody-docker/prosody/proyectos.yaml
ls -la /opt/prosody-docker/prosody/proyectos.yaml
cat /opt/prosody-docker/prosody/proyectos.yaml | head -20
```

Esperado: el fichero existe y muestra el bloque `villa-olivar` con sus
cinco categorías. Este es el catálogo del registro; editar este fichero +
reiniciar el contenedor = añadir o cambiar proyectos.

---

## 5. Editar el `docker-compose.yml`

Sólo dos cambios respecto al actual: la línea de la imagen y el puerto
XMPP. Reemplaza el contenido por el del repo:

```bash
cp /opt/repo/registro/despliegue/docker-compose.servidor.yml \
   /opt/prosody-docker/docker-compose.yml
diff /opt/prosody-docker/docker-compose.yml.bak.* \
     /opt/prosody-docker/docker-compose.yml
```

Esperado: el `diff` enseña sólo las líneas que cambian:
- `image: prosodyim/prosody:0.12` → `image: ssmmaa/xmpp-registro:0.1`.
- `"80222:5222"` → `"8022:5222"` (corrige el typo del puerto).
- Añade `- ./prosody/proyectos.yaml:/etc/registro/proyectos.yaml:ro`.

> ⚠️ Si el `diff` enseña diferencias inesperadas (por ejemplo, `modules-extra`
> con otro path, otra ruta de certs, etc.), **NO sigas adelante**. Edita el
> nuevo compose para preservar lo que tu setup necesite y vuelve a comparar.

---

## 6. Recrear el contenedor

```bash
cd /opt/prosody-docker
docker compose down
docker compose up -d
```

El `down` para el contenedor antiguo. El `up -d` lo recrea con la imagen
combinada y los nuevos bind mounts. El volumen `prosody-sma-data`
**se conserva** (Docker no lo borra salvo `down -v`).

---

## 7. Inspección de logs

```bash
docker compose logs --tail=80 prosody
```

En los logs deben aparecer **cuatro hitos**, en este orden:

1. `[verificar-proyectos-yaml] OK: /etc/registro/proyectos.yaml presente.`
   — la oneshot de s6 confirma que el catálogo está bien montado.
2. (Sólo en arranques sin `localhost.crt`) `[generar-cert-prosody]
   Generando certificado self-signed (10 años)...`
   Nota: tus certs externos (`prosody.crt`, `prosody.key`) los gestiona
   `prosody.cfg.lua` directamente; el self-signed sólo se crea como
   localhost.crt y queda sin uso. **Es inofensivo**, sólo ruido en logs.
3. Línea de Prosody con `Activated service 'c2s' on [*]:5222`.
4. Línea JSON con `evento: proyectos_cargados` y `proyectos: ["villa-olivar"]`.

Si la oneshot de verificación falla y el contenedor cae, revisar:

```bash
ls -l /opt/prosody-docker/prosody/proyectos.yaml
docker compose logs prosody | grep -E '(verificar|ERROR)'
```

---

## 8. Verificación funcional

### 8.1. Salud (desde el propio servidor o desde el aula)

```bash
curl -s http://sinbad2.ujaen.es:8020/health | python3 -m json.tool
```

Esperado: JSON con `status: "ok"`, `proyectos_hospedados: ["villa-olivar"]`,
y conteo a 0 en cada categoría.

### 8.2. XMPP sigue respondiendo

```bash
nc -zv sinbad2.ujaen.es 8022
```

Esperado: `succeeded!`.

### 8.3. Suite end-to-end

Desde una máquina del aula o tu portátil con Internet:

```bash
bash /opt/repo/registro/despliegue/verificar_servicio.sh \
     http://sinbad2.ujaen.es:8020
```

Esperado: la última línea es `Verificación completada: 23/23 pasos OK`.

---

## 9. Lista de comprobación final

- [ ] `docker compose ps` enseña `prosody-sma` en estado `Up`.
- [ ] `docker volume ls | grep prosody-sma-data` muestra el volumen
      conservado del despliegue anterior.
- [ ] `curl http://sinbad2.ujaen.es:8020/health` devuelve 200.
- [ ] `nc -zv sinbad2.ujaen.es 8022` devuelve `succeeded`.
- [ ] El script `verificar_servicio.sh` termina con `23/23 pasos OK`.
- [ ] Los logs del arranque muestran los cuatro hitos del paso 7.

Si los seis se cumplen, la migración está completa.

---

## 10. Rollback

Si algo va mal y necesitas volver al contenedor sólo-Prosody mientras
diagnosticas:

```bash
cd /opt/prosody-docker
docker compose down
cp docker-compose.yml.bak.<fecha> docker-compose.yml   # fichero del paso 1
docker compose up -d
docker compose logs --tail=20 prosody
```

El registro REST queda inaccesible pero XMPP sigue dando servicio. El
volumen `prosody-sma-data` no se ha tocado, así que las cuentas in-band
y el `mod_storage` siguen como estaban.

Una vez resuelto el problema, repetir desde el paso 5 (editar compose).

---

## 11. Operativa rutinaria tras la migración

| Tarea | Fichero a editar | Acción |
|-------|------------------|--------|
| Añadir un proyecto nuevo | `/opt/prosody-docker/prosody/proyectos.yaml` | `cd /opt/prosody-docker && docker compose restart prosody` |
| Cambiar dominio XMPP / módulos / TLS | `/opt/prosody-docker/prosody/prosody.cfg.lua` | `cd /opt/prosody-docker && docker compose restart prosody` |
| Renovar certificados TLS | `/opt/prosody-docker/certs/prosody.{crt,key}` | `cd /opt/prosody-docker && docker compose restart prosody` |
| Subir versión del servicio | `cd /opt/repo && git pull && cd registro && docker build -t ssmmaa/xmpp-registro:0.1 . && cd /opt/prosody-docker && docker compose up -d` |
| Reset administrativo del catálogo | `curl -X POST http://sinbad2.ujaen.es:8020/admin/proyectos/villa-olivar/reset` | (sin reinicio) |
| Reinicio limpio en contingencia (§15·5) | — | `cd /opt/prosody-docker && docker compose down && docker compose up -d` |
