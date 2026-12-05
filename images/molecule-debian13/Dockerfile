FROM geerlingguy/docker-debian13-ansible@sha256:a996a4cb381681aff4ab032047b2509fa4a18500e0937b13056d3b14af0b3f21

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y dist-upgrade \
    && apt-get clean
