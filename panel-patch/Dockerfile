# Pelican panel + eruin dual-origin patch (LAN http://192.168.0.3:8090 and tailnet https://eruinserver.your-tailnet.ts.net:8445).
# Build: docker compose build panel   (PANEL_IMAGE in ../.env pins the upstream digest)
ARG PANEL_IMAGE
FROM ${PANEL_IMAGE}
USER root
COPY app.patch caddy.patch check-callsites.sh /tmp/eruin-patch/
RUN set -eu; \
    sh /tmp/eruin-patch/check-callsites.sh before; \
    cd /var/www/html; git apply --check /tmp/eruin-patch/app.patch; git apply /tmp/eruin-patch/app.patch; \
    for f in $(sed -n 's#^+++ b/##p' /tmp/eruin-patch/app.patch); do chown root:www-data "$f"; chmod 770 "$f"; done; \
    chown root:www-data app/Support; chmod 770 app/Support; \
    cd /etc/caddy; git apply --check /tmp/eruin-patch/caddy.patch; git apply /tmp/eruin-patch/caddy.patch; \
    sh /tmp/eruin-patch/check-callsites.sh after; \
    rm -rf /tmp/eruin-patch
USER www-data
