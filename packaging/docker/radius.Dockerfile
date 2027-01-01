# FreeRADIUS, together with the small helper that writes its configuration.
# ARM64: packaging/docker/freeradius-arm64.Dockerfile makes the base from our own packages.
ARG BASE=freeradius/freeradius-server:3.2.11
FROM ${BASE}
# Updates of the system since the base was made. Pebble, which Ubuntu puts into its images, is not used here.
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -q \
	&& rm -rf /usr/bin/pebble /var/lib/apt/lists/*
RUN groupadd --gid 990 easyradius \
	&& useradd --uid 990 --gid 990 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin easyradius \
	&& groupadd --system caddy
COPY out/bundle/python /opt/easyradius/current/python
ENV ER_IN_DOCKER=1 ER_AGENT_MODE=docker
EXPOSE 1812/udp 1813/udp
ENTRYPOINT ["/opt/easyradius/current/python/bin/python3", "-I", "-m", "agent.server"]
CMD []
