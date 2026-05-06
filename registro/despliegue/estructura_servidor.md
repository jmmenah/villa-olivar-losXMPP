# Estructura de directorios en `sinbad2.ujaen.es` tras el despliegue

> Documento de referencia. Describe **qué hay y dónde** en el servidor
> tras ejecutar el runbook de [`desplegar.md`](desplegar.md).
>
> Punto de partida real: `/opt/repo` ya existe en `sinbad2.ujaen.es` y
> contiene el clon del repositorio de la asignatura. La imagen Prosody en
> uso era `prosodyim/prosody:0.12`. Tras el despliegue la imagen pasa a
> ser `ssmmaa/xmpp-registro:0.1` (construida sobre la
> misma `prosodyim/prosody:0.12`), y el `docker-compose.yml` apunta a la
> nueva.

---

## 1. Vista general

```
/opt/repo/                              # Clon del repo de la asignatura
├── docker-compose.yml                  # Lo que el cliente Docker lee
├── docker-compose.yml.bak.<fecha>      # Backup del compose anterior (sólo Prosody)
├── prosody/
│   └── prosody.cfg.lua                 # ← FICHERO VIVO: config de Prosody
├── registro/                           # Carpeta del servicio REST (paquete Python + Docker + s6)
│   ├── Dockerfile
│   ├── proyectos.yaml                  # ← FICHERO VIVO: catálogo multi-proyecto
│   ├── app.py modelos.py almacen.py proyectos.py __init__.py
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── s6/                             # Definiciones de servicio s6-overlay
│   ├── tests/                          # Suite pytest (no se hornea en la imagen)
│   └── despliegue/
│       ├── docker-compose.servidor.yml # plantilla copiada a /opt/repo/docker-compose.yml
│       ├── desplegar.md
│       ├── estructura_servidor.md      # ← este fichero
│       └── verificar_servicio.sh
├── doc/                                # Documentación del proyecto (no se monta)
└── (resto del repo: agentes/, agent_cards/, etc.)

[gestionado por Docker, fuera de /opt/repo]
└── /var/lib/docker/volumes/
    └── ssmmaa-prosody-data/_data/      # Volumen con datos persistentes XMPP
```

Tres zonas con responsabilidades distintas:

- **`/opt/repo/`** — el clon completo del repositorio. Contiene el código
  fuente, el `Dockerfile`, las plantillas y los **dos ficheros vivos**
  (`xmpp/prosody.cfg.lua` y `registro/proyectos.yaml`) que el contenedor
  monta como bind mounts.
- **`/opt/repo/docker-compose.yml`** — el compose efectivo. Una copia (o
  enlace) de `registro/despliegue/docker-compose.servidor.yml` adaptado a
  las rutas del repo. Es lo que ejecuta `docker compose`.
- **Volumen Docker** — datos persistentes de Prosody (cuentas in-band,
  `mod_storage`, certificados regenerados). Lo gestiona Docker en
  `/var/lib/docker/volumes/`; **no se manipula a mano**.

---

## 2. Ficheros vivos del contenedor

Estos son los **únicos dos ficheros del repo** que el contenedor lee en
cada arranque. Editarlos + reiniciar = cambio aplicado:

| Fichero del host | Montado dentro del contenedor en | Editor toca para... |
|------------------|-----------------------------------|---------------------|
| `/opt/repo/prosody/prosody.cfg.lua` | `/etc/prosody/prosody.cfg.lua` (`:ro`) | Cambiar dominio XMPP, módulos, MUC, configuración TLS. |
| `/opt/repo/registro/proyectos.yaml` | `/etc/registro/proyectos.yaml` (`:ro`) | Añadir un proyecto nuevo o ajustar el catálogo de categorías. |

> ⚠️ **Aviso git.** Editar estos ficheros modifica entradas tracked del
> repo. Si quieres operar sin ensuciar `git status`, marca el fichero como
> "sin cambios" mientras dure la sesión:
> `git update-index --skip-worktree <fichero>` (revertible con
> `--no-skip-worktree`).

### 2.1. `docker-compose.yml`

Copiado o enlazado desde `registro/despliegue/docker-compose.servidor.yml`.
Define el servicio `prosody` con la imagen
`ssmmaa/xmpp-registro:0.1` y los dos bind mounts a los
ficheros vivos. Comandos útiles desde `/opt/repo`:

```bash
docker compose up -d
docker compose down
docker compose logs -f prosody
docker compose restart prosody
docker compose ps
```

---

## 3. Estado dentro del contenedor

Para diagnóstico (no se toca a mano salvo emergencia). Entrar con:

```bash
docker compose exec prosody sh
```

Y encontrarás:

```
/                                               (rootfs del contenedor)
├── etc/
│   ├── prosody/
│   │   ├── prosody.cfg.lua    ← bind mount de /opt/repo/prosody/prosody.cfg.lua
│   │   ├── certs/
│   │   │   ├── localhost.crt  ← generado por la oneshot s6
│   │   │   └── localhost.key
│   │   └── conf.d/            (de la imagen base prosodyim/prosody:0.12)
│   ├── registro/
│   │   └── proyectos.yaml     ← bind mount de /opt/repo/registro/proyectos.yaml
│   └── s6-overlay/s6-rc.d/
│       ├── verificar-proyectos-yaml/
│       ├── generar-cert-prosody/
│       ├── prosody/
│       ├── registro/
│       └── user/contents.d/   (cuatro ficheros vacíos que activan los servicios)
├── opt/
│   └── registro/
│       ├── .venv/             (Python 3.12 + fastapi + uvicorn + pydantic + pyyaml)
│       └── registro/          (paquete Python con app.py, almacen.py, ...)
├── var/
│   └── lib/
│       └── prosody/           ← volumen Docker ssmmaa-prosody-data
└── run/
    └── service/               (gestionado por s6-overlay; estado de los longruns)
        ├── prosody/
        └── registro/
```

**Lo que persiste entre arranques del contenedor:**
- `/var/lib/prosody/` — sólo gracias al volumen Docker `ssmmaa-prosody-data`.
- `/etc/prosody/certs/` — la oneshot `generar-cert-prosody` regenera el
  certificado si no existe; con el volumen, sólo se genera la primera vez.

**Lo que NO persiste (por diseño, decisión §10 de la discusión):**
- El catálogo del registro (en memoria del proceso uvicorn). Tras un
  reinicio, los agentes vuelven a darse de alta usando su token persistido
  en `.runtime/tokens/` del lado cliente.

---

## 4. Volumen Docker

Lo gestiona Docker; está fuera de `/opt/repo`. Comandos útiles:

```bash
docker volume ls | grep ssmmaa
docker volume inspect ssmmaa-prosody-data
```

Ruta física típica en Linux:

```
/var/lib/docker/volumes/ssmmaa-prosody-data/_data/
├── localhost/                  (cuentas, mensajes, MUC, …)
└── ...
```

**Cuándo borrarlo:**
- Cambio del dominio de Prosody (las cuentas antiguas dejan de tener sentido).
- Regeneración del certificado self-signed.
- Reset total entre cursos académicos.

**Cómo borrarlo (operación destructiva):**

```bash
cd /opt/repo
docker compose down -v        # -v elimina el volumen ssmmaa-prosody-data
docker compose up -d          # recrea desde cero
```

---

## 5. Resumen — qué editar para qué tarea

| Tarea operativa | Fichero a editar | Acción tras editar |
|-----------------|------------------|---------------------|
| Añadir un proyecto nuevo | `/opt/repo/registro/proyectos.yaml` | `docker compose restart prosody` |
| Cambiar dominio XMPP, MUC, TLS | `/opt/repo/prosody/prosody.cfg.lua` | `docker compose restart prosody` |
| Cambiar puertos públicos | `/opt/repo/docker-compose.yml` | `docker compose down && docker compose up -d` |
| Subir versión del servicio | `cd /opt/repo && git pull` + `cd registro && docker build -t ssmmaa/xmpp-registro:0.1 .` + `docker compose up -d` |
| Reset completo del catálogo de un proyecto | `curl -X POST .../admin/proyectos/<X>/reset` | (sin reinicio) |
| Reinicio limpio en contingencia (§15·5) | — | `cd /opt/repo && docker compose down && docker compose up -d` |
| Vaciar también XMPP (cuentas y certs) | — | `docker compose down -v && docker compose up -d` (destructivo) |
| Volver al contenedor anterior (sólo Prosody) | `mv docker-compose.yml.bak.<fecha> docker-compose.yml` | `docker compose down && docker compose up -d` |
