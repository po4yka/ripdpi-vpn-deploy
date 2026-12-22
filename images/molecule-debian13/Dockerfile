FROM geerlingguy/docker-debian13-ansible@sha256:8c2ffbd54a202e5e94e391796354fc1b0d0cfa0c13ad3bc95bc1755efd653135

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y dist-upgrade \
    && apt-get clean
