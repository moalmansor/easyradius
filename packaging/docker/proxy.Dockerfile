# The web server with the pages of the interface.
FROM caddy:2.11.9
COPY out/bundle/web /srv/web
ENV ER_WEB_ROOT=/srv/web
CMD ["caddy", "run", "--watch", "--config", "/etc/easyradius/web/Caddyfile"]
