#!/usr/bin/env bash
set -euo pipefail

echo "opsadmin:${DMZ_OPS_PASS}" | chpasswd

cat <<TXT > /var/www/nexus/backup/notes.txt
# Ops Migration Note
Temporary portal login for diagnostics:
username=${WEB_PORTAL_USER}
password=${WEB_PORTAL_PASS}
Remember to disable /backup/ before prod cutover.
TXT

cat <<CONF > /opt/nexus/db.conf
# NexusOps Local Host Config
ops_user=${DMZ_OPS_USER}
ops_pass=${DMZ_OPS_PASS}
flag=${FLAG_DMZ_WEB}
CONF
chown root:www-data /opt/nexus/db.conf
chmod 0640 /opt/nexus/db.conf

echo "${FLAG_DMZ_ROOT}" > /root/flag_dmz_root.txt
chmod 0600 /root/flag_dmz_root.txt
echo "Internal asset host migrated to 10.10.20.20 (anonymous FTP staging enabled)." > /root/.internal_hint
chmod 0600 /root/.internal_hint

# Start sshd as root
/usr/sbin/sshd

# Scrub non-web secrets from env before starting web server as www-data
unset DMZ_OPS_PASS FLAG_DMZ_WEB FLAG_DMZ_ROOT
exec su -s /bin/sh www-data -c "WEB_PORTAL_USER=\"$WEB_PORTAL_USER\" WEB_PORTAL_PASS=\"$WEB_PORTAL_PASS\" gunicorn -w 2 -b 0.0.0.0:80 --chdir /var/www/nexus app:app"
