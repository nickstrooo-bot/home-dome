# Home Dome as a container image. The whole project is Python
# standard library only, so the slim base is all it needs.
FROM python:3.12-slim

WORKDIR /opt/home-dome
COPY . /opt/home-dome
RUN rm -rf /opt/home-dome/data /opt/home-dome/REVIEW-CARD.txt \
           /opt/home-dome/deploy/generated \
    && mkdir -p /opt/home-dome/data \
    && chmod +x /opt/home-dome/docker/entrypoint.sh

# The household's diary (database, alerts, reports) lives here;
# the compose file mounts a named volume over it so the data
# survives the container and never leaves the machine.
VOLUME ["/opt/home-dome/data"]
EXPOSE 53/udp 53/tcp
ENTRYPOINT ["/opt/home-dome/docker/entrypoint.sh"]
