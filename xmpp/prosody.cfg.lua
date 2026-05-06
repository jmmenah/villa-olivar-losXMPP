-- =============================================================================
-- Prosody XMPP — Configuración local para Villa Olivar (Nivel 2)
-- =============================================================================
-- Este fichero configura un servidor Prosody XMPP para desarrollo local.
-- Se monta automáticamente en el contenedor Docker definido en
-- docker-compose.yml. NO es necesario modificarlo salvo que se quiera
-- ajustar algún comportamiento avanzado.
--
-- Características habilitadas:
--   - Registro automático de cuentas (in-band registration): los agentes
--     SPADE pueden crear sus propias cuentas al conectarse por primera vez.
--   - Salas MUC (Multi-User Chat) en conference.localhost: permite el
--     descubrimiento entre agentes mediante salas compartidas por rol.
--   - STARTTLS opcional con certificado self-signed: el cifrado obligatorio
--     queda desactivado, pero el servidor sí ofrece STARTTLS para que
--     slixmpp ≥ 1.12 acepte SASL PLAIN/SCRAM (ver bloque "Seguridad").

-- ─── Modo de ejecución ───────────────────────────────────────────────────────
-- En el contenedor Docker el proceso debe permanecer en primer plano para
-- que Docker lo gestione correctamente; si Prosody se demoniza, el
-- contenedor cree que el proceso ha terminado y se reinicia en bucle.
daemonize = false

-- ─── Administradores ─────────────────────────────────────────────────────────
-- En desarrollo local no se necesitan cuentas de administrador.
admins = {}

-- ─── Módulos globales ────────────────────────────────────────────────────────
-- Estos módulos se cargan para todos los hosts virtuales.
modules_enabled = {
    -- Módulos base de Prosody
    "roster";           -- Gestión de listas de contactos
    "saslauth";         -- Autenticación SASL
    "tls";              -- STARTTLS (necesario para slixmpp ≥ 1.12)
    "disco";            -- Descubrimiento de servicios (XEP-0030)
    "posix";            -- Integración con sistemas POSIX (señales, PID)
    "register";         -- Registro de cuentas desde el cliente (in-band)
    "ping";             -- Respuesta a pings XMPP (XEP-0199)
    "pep";              -- Eventos personales (XEP-0163)
    "version";          -- Información de versión del servidor
    "uptime";           -- Tiempo de actividad del servidor
    "time";             -- Hora del servidor
    "presence";         -- Gestión de presencia
}

-- ─── Registro automático de cuentas ──────────────────────────────────────────
-- Permite que los agentes SPADE creen sus cuentas al conectarse.
-- En un servidor de producción esto debería estar deshabilitado.
allow_registration = true

-- ─── Seguridad ───────────────────────────────────────────────────────────────
-- Para desarrollo local se desactiva el cifrado OBLIGATORIO, pero sí se
-- ofrece STARTTLS opcional. slixmpp ≥ 1.12 (cliente XMPP de SPADE) rechaza
-- los mecanismos SASL PLAIN y SCRAM-SHA-1 sobre TCP plano; con STARTTLS
-- disponible, el cliente negocia un canal cifrado y los acepta sin
-- necesidad de parches en el lado Python.
c2s_require_encryption = false
s2s_require_encryption = false
allow_unencrypted_plain_auth = true

-- ─── Certificado TLS para STARTTLS ───────────────────────────────────────────
-- El certificado self-signed se genera en el entrypoint del contenedor
-- (ver docker-compose.yml). Prosody 0.11 también lo detectaría
-- automáticamente desde /etc/prosody/certs, pero lo declaramos explícito
-- para que la configuración sea reproducible y autodocumentada.
ssl = {
    certificate = "/etc/prosody/certs/localhost.crt";
    key = "/etc/prosody/certs/localhost.key";
}

-- ─── Autenticación ───────────────────────────────────────────────────────────
-- Se usa autenticación interna en texto plano (adecuada para desarrollo local).
authentication = "internal_plain"

-- ─── Almacenamiento ──────────────────────────────────────────────────────────
-- Almacenamiento interno por defecto (ficheros en /var/lib/prosody).
storage = "internal"

-- ─── Interfaz de escucha ─────────────────────────────────────────────────────
-- Escuchar en todas las interfaces para que sea accesible desde el host Docker.
interfaces = { "*" }

-- ─── Host virtual: localhost ─────────────────────────────────────────────────
-- Este es el dominio XMPP que usan los agentes en el perfil local.
-- Los JIDs tendrán la forma: centralita_migrupo@localhost
VirtualHost "localhost"

-- ─── Componente MUC: conference.localhost ────────────────────────────────────
-- Salas de chat multiusuario (Multi-User Chat) para el descubrimiento
-- entre agentes. Cada rol tiene su sala: centralitas@conference.localhost,
-- bomberos@conference.localhost, etc.
Component "conference.localhost" "muc"
    modules_enabled = {}

    -- Cualquier usuario puede crear salas (los agentes las crean al unirse)
    restrict_room_creation = false

    -- ─── Supervisor único en cada sala recién creada ──────────────────────
    -- Solo el JID indicado aquí recibe afiliación 'admin' al entrar en
    -- cualquier sala MUC recién creada. Esa afiliación es persistente y
    -- la asigna Prosody (no el cliente), por lo que un alumno no puede
    -- obtenerla modificando código Python: garantiza que el "agente del
    -- profesor" sea único en la sala y no pueda ser suplantado por otro
    -- agente con el mismo nick.
    --
    -- En el servidor de la asignatura el JID equivalente sería:
    --   "profesor_emergencias@sinbad2.ujaen.es"
    -- (basta con tener registrada esa cuenta; la directiva equivalente se
    -- aplicará en su prosody.cfg cuando se publique el escenario real).
    muc_room_default_admins = { "profesor_emergencias@localhost" }

    -- Desactivar el bloqueo de salas recién creadas. Sin esto, Prosody
    -- deja la sala en estado "locked" hasta que el dueño envíe el
    -- formulario de configuración (cosa que SPADE no hace), impidiendo
    -- que otros agentes se unan y que la sala aparezca en disco#items.
    muc_room_locking = false

    -- Las salas son públicas (descubribles mediante disco#items)
    muc_room_default_public = true

    -- Las salas persisten entre reinicios del servidor
    muc_room_default_persistent = true

    -- Las salas están abiertas a cualquier usuario (no requieren invitación)
    muc_room_default_members_only = false

    -- Sin moderación: todos los participantes pueden enviar mensajes
    muc_room_default_moderated = false

    -- Los usuarios pueden cambiar el asunto de la sala
    muc_room_default_changesubject = true

    -- Historial breve al unirse (últimos 10 mensajes)
    muc_room_default_history_length = 10
