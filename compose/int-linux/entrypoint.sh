#!/usr/bin/env bash
set -euo pipefail

echo "devuser:${INT_DEV_PASS}" | chpasswd

cat <<TXT > /srv/ftp/pub/README.txt
Internal Asset Staging Server (10.10.20.20)
- Asset API listening on port 8080
- Legacy shadow backup archived in /pub/shadow_backup.txt
TXT

echo "devuser:${INT_DEV_HASH}:19900:0:99999:7:::" > /srv/ftp/pub/shadow_backup.txt
chmod 0644 /srv/ftp/pub/README.txt /srv/ftp/pub/shadow_backup.txt

echo "${FLAG_INT_USER}" > /home/devuser/flag_int_user.txt
chown devuser:devuser /home/devuser/flag_int_user.txt
chmod 0644 /home/devuser/flag_int_user.txt

cat <<WIN > /var/backups/win_migration.txt
# Windows Server Migration Account (10.10.20.30)
username=${WIN_SVC_USER}
password=${WIN_SVC_PASS}
WIN
chown root:devuser /var/backups/win_migration.txt
chmod 0644 /var/backups/win_migration.txt

echo "${FLAG_INT_ROOT}" > /root/flag_int_root.txt
chmod 0600 /root/flag_int_root.txt

/usr/sbin/sshd
/usr/sbin/vsftpd /etc/vsftpd.conf &

unset INT_DEV_PASS INT_DEV_HASH WIN_SVC_PASS FLAG_INT_USER FLAG_INT_ROOT
exec su -s /bin/sh nobody -c "gunicorn -w 2 -b 0.0.0.0:8080 --chdir /opt/asset-api api:app"
