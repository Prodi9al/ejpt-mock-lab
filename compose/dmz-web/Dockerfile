FROM python:3.12-slim-bookworm

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    openssh-server sudo iproute2 iputils-ping netcat-openbsd curl \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir flask==3.1.0 gunicorn==23.0.0

RUN mkdir -p /var/run/sshd /var/www/nexus/backup /opt/nexus \
    && useradd -m -s /bin/bash opsadmin \
    && echo "opsadmin ALL=(root) NOPASSWD: /usr/bin/find" > /etc/sudoers.d/opsadmin \
    && chmod 0440 /etc/sudoers.d/opsadmin

COPY app.py /var/www/nexus/app.py
COPY entrypoint.sh /entrypoint.sh
RUN chmod 0755 /entrypoint.sh

EXPOSE 22 80
HEALTHCHECK --interval=10s --timeout=3s --retries=3 CMD curl -fsS http://127.0.0.1/health >/dev/null || exit 1
ENTRYPOINT ["/entrypoint.sh"]
