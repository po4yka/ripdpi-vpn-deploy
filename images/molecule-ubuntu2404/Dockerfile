FROM geerlingguy/docker-ubuntu2404-ansible@sha256:178626f57e1bb38adcf5c16f86c2c6cc48ad104defdac2d1b1fdd2d0fc09e80d

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y dist-upgrade \
    && apt-get clean
