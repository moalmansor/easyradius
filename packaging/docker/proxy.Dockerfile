# The web server with the pages of the interface.
FROM caddy:2.11.9
# Updates of the system since this image was made.
RUN apk upgrade --no-cache
COPY out/bundle/web /srv/web
ENV ER_WEB_ROOT=/srv/web
CMD ["caddy", "run", "--watch", "--config", "/etc/easyradius/web/Caddyfile"]
