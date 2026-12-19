# syntax=docker/dockerfile:1
ARG POSTGRES_VERSION=16.15
FROM postgres:${POSTGRES_VERSION}-bookworm AS base

# PLV8 3.2.3's v8-cmake submodule. Share this expensive build across PG majors.
# The digest pin keeps the V8 cache valid when Debian republishes the tag.
FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c AS v8
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential cmake python3 python3-jinja2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /v8
ADD --checksum=sha256:d3396a4cb6f468e15375a90c490178bdae7ffab2680a95f95791258d5fd119c2 \
    https://codeload.github.com/bnoordhuis/v8-cmake/tar.gz/90d6634d820af06f14c642a9ef3a7bfa7ab4667a /tmp/v8.tar.gz
ARG JOBS=2
RUN tar -xzf /tmp/v8.tar.gz --strip-components=1 \
    && cmake -S . -B build -Denable-fPIC=ON -DCMAKE_BUILD_TYPE=Release \
    && cmake --build build --parallel "$JOBS" \
    && mkdir -p /out/build /out/v8 \
    && cp build/*.a /out/build/ \
    && cp -r v8/include /out/v8/ \
    && cp README.md LICENSE /out/ \
    && cp v8/LICENSE* /out/v8/

FROM base AS extensions
ARG POSTGRES_VERSION
# Use PGDG for PostgreSQL headers, then Debian for the same GIS libraries as runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
        "postgresql-server-dev-$PG_MAJOR=$POSTGRES_VERSION-*" \
    && rm -f /etc/apt/sources.list.d/pgdg.* \
    && apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates curl libgdal-dev libgeos-dev \
        libjson-c-dev libpcre2-dev libproj-dev libprotobuf-c-dev libsfcgal-dev \
        libxml2-dev pkg-config protobuf-c-compiler \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY versions.txt checksums.sha256 build-extensions.sh ./
ARG JOBS=2
RUN bash build-extensions.sh "$POSTGRES_VERSION" "$JOBS"
COPY --from=v8 /out/ plv8/deps/v8-cmake/
# Skip PLV8's timestamp-based V8 rebuild after copying the static libraries.
RUN cd plv8 \
    && make -o deps/v8-cmake/build/libv8_libbase.a with_llvm=no install DESTDIR=/out \
    && strip "/out$(pg_config --pkglibdir)"/plv8-*.so \
    && install -Dm644 COPYRIGHT /out/usr/share/doc/plv8/COPYRIGHT \
    && install -Dm644 deps/v8-cmake/LICENSE /out/usr/share/doc/v8-cmake/LICENSE \
    && install -Dm644 -t /out/usr/share/doc/v8 deps/v8-cmake/v8/LICENSE*

FROM base AS runtime
LABEL org.opencontainers.image.source="https://github.com/sesamecare/postgres-postgis-plv8"
RUN rm -f /etc/apt/sources.list.d/pgdg.* \
    && apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libgdal32 libgeos-c1v5 libjson-c5 libpcre2-8-0 \
        libproj25 libprotobuf-c1 libsfcgal1 libstdc++6 libxml2 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=extensions /out/ /
USER postgres
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
    CMD pg_isready -h 127.0.0.1 -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"
