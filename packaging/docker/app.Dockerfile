# The web application, the background jobs and the set-up steps. Build packaging/bundle/build.sh first.
# PostgreSQL's image is the base, because backups need exactly the database tools of that version.
FROM postgres:18.7
RUN groupadd --gid 990 easyradius \
	&& useradd --uid 990 --gid 990 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin easyradius \
	&& install -d -m 0711 /etc/easyradius && install -d -m 0700 /var/backups/easyradius
COPY out/bundle /opt/easyradius/current
RUN ln -s /opt/easyradius/current/packaging/easyradius.sh /usr/local/bin/easyradius
COPY packaging/docker/app.sh /usr/local/bin/easyradius-container
ENV ER_IN_DOCKER=1
EXPOSE 8000
ENTRYPOINT ["easyradius-container"]
