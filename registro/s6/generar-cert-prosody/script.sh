#!/command/with-contenv sh
# =============================================================================
# Oneshot — genera el certificado self-signed para STARTTLS de Prosody.
# =============================================================================
# Idempotente: sólo regenera si el fichero no existe. El certificado dura 10
# años; el volumen prosody_data lo mantiene entre arranques del contenedor.
#
# Esta lógica vivía en el antiguo entrypoint.sh. Al pasar a s6-overlay, se
# convierte en una oneshot independiente que se ejecuta antes del longrun
# de Prosody (declarado como dependencia de prosody/).

if [ ! -f /etc/prosody/certs/localhost.crt ]; then
    mkdir -p /etc/prosody/certs
    echo "[generar-cert-prosody] Generando certificado self-signed (10 años)..."
    openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
        -subj "/CN=localhost" \
        -keyout /etc/prosody/certs/localhost.key \
        -out /etc/prosody/certs/localhost.crt
fi

# Asegura propietario y permisos en cada arranque (defensivo: por si el
# volumen viene de otra versión con permisos distintos).
chown -R prosody:prosody /etc/prosody/certs
chmod 644 /etc/prosody/certs/localhost.crt
chmod 640 /etc/prosody/certs/localhost.key
exit 0
