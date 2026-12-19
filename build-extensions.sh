#!/usr/bin/env bash
set -euo pipefail

postgres=$1
jobs=$2
read -r postgis plv8 vector < <(awk -v pg="$postgres" '$1 == pg {print $2, $3, $4}' versions.txt) || {
    echo "Unsupported PostgreSQL version $postgres. See versions.txt." >&2
    exit 1
}

fetch() {
    local dir=$1 archive=$2 url=$3
    curl --fail --location --silent --show-error --retry 3 -o "$archive" "$url"
    awk -v file="$archive" '$2 == file' checksums.sha256 | sha256sum -c -
    mkdir -p "$dir"
    tar -xzf "$archive" --strip-components=1 -C "$dir"
}

fetch postgis "postgis-$postgis.tar.gz" "https://download.osgeo.org/postgis/source/postgis-$postgis.tar.gz"
fetch pgvector "pgvector-$vector.tar.gz" "https://codeload.github.com/pgvector/pgvector/tar.gz/refs/tags/v$vector"
fetch plv8 "plv8-$plv8.tar.gz" "https://codeload.github.com/plv8/plv8/tar.gz/refs/tags/v$plv8"

case $postgres in
    11.*)
        # PG11 lacks JsonbExtractScalar. Use PLV8's JSON text conversion path.
        sed -i '/-DJSONB_DIRECT_CONVERSION/d' plv8/Makefile
        ;;
    18.*)
        # Backport PLV8 3.2.4's attribute access fix for PostgreSQL 18.
        sed -i 's/m_tupdesc->attrs\[c\]\./TupleDescAttr(m_tupdesc, c)->/g' plv8/plv8.cc
        ;;
esac

(
    cd postgis
    ./configure --with-pgconfig="$(command -v pg_config)" --with-sfcgal
    make -j"$jobs" with_llvm=no
    make with_llvm=no install DESTDIR=/out
)
install -Dm644 postgis/COPYING /out/usr/share/doc/postgis/COPYING

# Disable -march=native so the image also runs on older CPUs.
make -C pgvector -j"$jobs" with_llvm=no OPTFLAGS=""
make -C pgvector with_llvm=no OPTFLAGS="" install DESTDIR=/out
install -Dm644 pgvector/LICENSE /out/usr/share/doc/pgvector/LICENSE
