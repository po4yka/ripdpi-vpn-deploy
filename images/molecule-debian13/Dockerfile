FROM geerlingguy/docker-debian13-ansible@sha256:19bf6c5ca7e72a0273ad94170345d9c6ff4314be635f9c80f5f655f2beca23ac

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y dist-upgrade \
    && apt-get clean
