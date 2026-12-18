#!/usr/bin/env bash
set -euo pipefail

image=${1:?Usage: bash smoke-test.sh IMAGE POSTGRES_VERSION [PREVIOUS_IMAGE]}
version=${2:?Missing PostgreSQL version}
previous=${3:-}
runtime=${CONTAINER_RUNTIME:-docker}
read -r postgis plv8 vector < <(awk -v pg="$version" '$1 == pg {print $2, $3, $4}' versions.txt)

name="pg-smoke-$$-$RANDOM"
volume="$name-data"
options=(-e POSTGRES_DB=smoke)
remove_container() {
    if [[ $runtime == docker ]]; then
        docker rm -fv "$name"
    else
        "$runtime" rm -f "$name"
    fi
}
cleanup() {
    if [[ $? != 0 ]]; then "$runtime" logs "$name" >&2 || true; fi
    remove_container || true
    if [[ -n $previous ]]; then "$runtime" volume rm "$volume"; fi
}

if [[ -n $previous ]]; then
    data=/var/lib/postgresql/data
    if (( ${version%%.*} >= 18 )); then data=/var/lib/postgresql; fi
    "$runtime" volume create "$volume"
    options+=(-v "$volume:$data")
fi
trap cleanup EXIT

# Apple Container volumes start as root-owned ext4 mounts with lost+found.
if [[ -n $previous && $runtime == container ]]; then
    "$runtime" run --rm --user root --entrypoint /usr/bin/install -v "$volume:/data" \
        "$image" -d -m 700 -o postgres -g postgres /data/cluster
    options+=(-e "PGDATA=$data/cluster")
fi

start_server() {
    "$runtime" run -d --name "$name" --cap-drop ALL "${options[@]}" \
        -e POSTGRES_PASSWORD=smoke-test "$1"
    # The temporary initialization server only listens on a Unix socket.
    for attempt in {1..90}; do
        if "$runtime" exec "$name" pg_isready -q -h 127.0.0.1 -U postgres -d smoke; then
            return
        fi
        if [[ $attempt == 5 ]] && ! "$runtime" exec "$name" true; then return 1; fi
        sleep 1
    done
    echo "PostgreSQL failed to start on $1" >&2
    return 1
}

sql() {
    "$runtime" exec -i -e PGPASSWORD=smoke-test "$name" \
        psql -XqAt -h 127.0.0.1 -U postgres -d smoke -v ON_ERROR_STOP=1
}

start_server "${previous:-$image}"
sql <<'SQL'
CREATE EXTENSION postgis;
CREATE EXTENSION plv8;
CREATE EXTENSION vector;
CREATE FUNCTION double_value(n jsonb) RETURNS int AS $$ return n.value * 2; $$ LANGUAGE plv8;
CREATE TABLE persisted (point geometry, payload jsonb, embedding vector(2));
INSERT INTO persisted VALUES (ST_Point(3, 4), '{"value":21}', '[3,4]');
SQL

if [[ -n $previous ]]; then
    "$runtime" stop -t 30 "$name"
    remove_container
    start_server "$image"
    sql <<'SQL'
ALTER EXTENSION postgis UPDATE;
ALTER EXTENSION plv8 UPDATE;
ALTER EXTENSION vector UPDATE;
SQL
fi

"$runtime" exec "$name" sh -ec '
    test "$(id -un)" = postgres
    test "$(id -u)" != 0
    test "$(cat /proc/1/comm)" = postgres
    test "$(stat -c %u /proc/1)" = "$(id -u postgres)"
'

actual=$(sql <<'SQL'
SELECT split_part(current_setting('server_version'), ' ', 1),
       postgis_lib_version(), plv8_version(),
       (SELECT extversion FROM pg_extension WHERE extname = 'vector');
SELECT ST_Distance(ST_Point(0, 0), point), double_value(payload),
       '[0,0]'::vector <-> embedding FROM persisted;
SQL
)
expected="$version|$postgis|$plv8|$vector"$'\n5|42|5'
echo "$actual"
if [[ $actual != "$expected" ]]; then
    echo "Expected $expected" >&2
    exit 1
fi
