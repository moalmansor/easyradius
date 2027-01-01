# The official FreeRADIUS image exists only for x86-64, so this one uses the packages that we build
# (packaging/freeradius/build.sh). The build context is the folder with the .deb files for Ubuntu 24.04.
FROM ubuntu:26.04
COPY *.deb /tmp/packages/
RUN apt-get update \
	&& apt-get install -y --no-install-recommends /tmp/packages/*.deb \
	&& rm -rf /tmp/packages /var/lib/apt/lists/*
