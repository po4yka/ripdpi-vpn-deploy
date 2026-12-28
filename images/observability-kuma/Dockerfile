FROM --platform=$BUILDPLATFORM golang:1.27.5-bookworm@sha256:d4287285014a0f2664e06158c254c19ac707abbdc2120e66cf6a5b6b6d29ed8f AS healthcheck
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src
COPY healthcheck.go ./
RUN CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -p 4 -trimpath -ldflags="-s -w" -o /healthcheck healthcheck.go

FROM louislam/uptime-kuma:2.5.13-slim-rootless@sha256:fcd08ebd043fbd3ab05a5d58d908d64fe72d05afab67aa0616aa7e623c4bd227
USER root
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
COPY domutils-adapter ./domutils-adapter
COPY unavailable-client ./unavailable-client
RUN cp -a node_modules/@louislam/sqlite3/lib/binding /tmp/sqlite3-binding \
    && npm ci --omit=dev --omit=optional --ignore-scripts --no-audit --no-fund \
    && rm -rf node_modules/@louislam/sqlite3/lib/binding \
    && mv /tmp/sqlite3-binding node_modules/@louislam/sqlite3/lib/binding \
    && apt-get update \
    && apt-get install --no-install-recommends -y \
       apt=2.6.2 \
       bsdutils=1:2.38.1-5+deb12u4 \
       libapt-pkg6.0=2.6.2 \
       libblkid1=2.38.1-5+deb12u4 \
       libbrotli1=1.0.9-2+deb12u1 \
       libc-bin=2.36-9+deb12u15 \
       libc6=2.36-9+deb12u15 \
       libexpat1=2.5.0-1+deb12u6 \
       libmount1=2.38.1-5+deb12u4 \
       libpam-modules=1.5.2-6+deb12u3 \
       libpam-modules-bin=1.5.2-6+deb12u3 \
       libpam-runtime=1.5.2-6+deb12u3 \
       libpam0g=1.5.2-6+deb12u3 \
       libsmartcols1=2.38.1-5+deb12u4 \
       libssl3=3.0.22-1~deb12u2 \
       libuuid1=2.38.1-5+deb12u4 \
       libzstd1=1.5.4+dfsg2-5+deb12u1 \
       login=1:4.13.1+dfsg1-0+deb12u1 \
       mount=2.38.1-5+deb12u4 \
       nscd=2.36-9+deb12u15 \
       openssl=3.0.22-1~deb12u2 \
       passwd=1:4.13.1+dfsg1-0+deb12u1 \
       util-linux=2.38.1-5+deb12u4 \
       util-linux-extra=2.38.1-5+deb12u4 \
       zlib1g=1:1.2.13.dfsg-1+deb12u1 \
    && apt-get purge -y apprise python3 python3.11 libpython3-stdlib libpython3.11-stdlib python3-jwt sqlite3 libsqlite3-0 \
    && rm -rf /var/lib/apt/lists/* /root/.npm \
       /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx \
       /usr/bin/cloudflared
COPY --from=healthcheck /healthcheck /app/extra/healthcheck
USER 1000:1000
