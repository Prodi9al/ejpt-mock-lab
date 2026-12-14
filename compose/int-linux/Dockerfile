FROM python:3.12-slim-bookworm

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    openssh-server sudo vsftpd iproute2 curl \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir flask==3.1.0 gunicorn==23.0.0

RUN mkdir -p /var/run/sshd /var/run/vsftpd/empty /srv/ftp/pub /opt/asset-api /var/backups \
    && useradd -m -s /bin/bash devuser \
    && echo "devuser ALL=(root) NOPASSWD: /usr/bin/tar" > /etc/sudoers.d/devuser \
    && chmod 0440 /etc/sudoers.d/devuser

COPY vsftpd.conf /etc/vsftpd.conf
COPY api.py /opt/asset-api/api.py
COPY exports /opt/asset-api/exports
COPY entrypoint.sh /entrypoint.sh
RUN chmod 0755 /entrypoint.sh

EXPOSE 21 22 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=3 CMD curl -fsS http://127.0.0.1:8080/health >/dev/null || exit 1
ENTRYPOINT ["/entrypoint.sh"]
