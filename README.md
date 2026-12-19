# PostgreSQL with PostGIS, PLV8 and pgvector

Development and CI images for Linux AMD64 and ARM64. Pick the PostgreSQL major
that matches your Cloud SQL instance. Existing users of `:main` stay on 16.
Use a digest if you need to reproduce a specific build.

| PostgreSQL tags | PostGIS | PLV8 | pgvector |
| --- | --- | --- | --- |
| `11` | 3.2.5 | 3.2.3 | 0.5.1 |
| `13`, `14`, `15`, `16`, `17`, `18` | 3.6.4 | 3.2.3 | 0.8.7 |

[versions.txt](versions.txt) lists the exact PostgreSQL patch tags used for
builds and tests. The initial pins use deployed Cloud SQL versions where
available. Extension pins follow the
[Cloud SQL extension table](https://docs.cloud.google.com/sql/docs/postgres/extensions).
An existing database may still have older catalog versions. Check with
`SELECT extname, extversion FROM pg_extension;`.

PostgreSQL 9.6 is excluded because Cloud SQL doesn't offer pgvector for it.
These images use community PostgreSQL binaries. They don't include Google's
extended support fixes, roles, or service restrictions. Keep legacy releases and
PLV8 workloads isolated and run only trusted SQL and JavaScript.

## Tags and releases

| Example | When it moves |
| --- | --- |
| `:main` | Every successful PostgreSQL 16 publication |
| `:16` | Every successful build of that major |
| `:16.15` | Rebuilds of that exact PostgreSQL patch |
| `:16-2026.12.18.1` | Set once by the release workflow |

[GitHub Releases](https://github.com/sesamecare/postgres-postgis-plv8/releases)
use the UTC date and a daily sequence number. Each release lists the available
images, exact versions, Linux architectures, pull commands and manifest digests.
The attached `images.json` records the same digests for automation. For an exact
rollback, pull `ghcr.io/sesamecare/postgres-postgis-plv8@sha256:…` using the
digest from the release. Back up data before switching images. Rolling back
an image does not undo database or extension migrations.

## Run locally

```sh
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
docker run --rm -d --name pg --cap-drop ALL -e POSTGRES_PASSWORD \
  -p 127.0.0.1:5432:5432 ghcr.io/sesamecare/postgres-postgis-plv8:14
```

On Apple silicon, replace `docker` with `container` and let it select ARM64.
After the server is ready, enable the extensions in each database that needs
them. Application migrations can do this too.

```sh
docker exec -i pg psql -U postgres -v ON_ERROR_STOP=1 <<'SQL'
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS plv8;
CREATE EXTENSION IF NOT EXISTS vector;
SQL
```

The [official PostgreSQL entrypoint](https://hub.docker.com/_/postgres)
handles initialization, passwords and init scripts. The container starts as
the OS user `postgres`, including during initialization. The initial SQL role
still has database superuser privileges. Bind mounts must already be writable
by the container's `postgres` user. Mount data at `/var/lib/postgresql/data`
through 17 and `/var/lib/postgresql` on 18. Use a separate volume per major
and migrate data explicitly when changing majors.

## Build and test

Run from the repository root with Docker BuildKit or Apple Container.
The default build targets PostgreSQL 16. Choose another major by changing
`major` in this example.

```sh
major=14
pg=$(awk -F '[. ]' -v major="$major" '$1 == major {print $1 "." $2}' versions.txt)

docker build --build-arg POSTGRES_VERSION="$pg" -t "pg-local:$major" .
bash smoke-test.sh "pg-local:$major" "$pg"

container build --cpus 4 --memory 6G --build-arg POSTGRES_VERSION="$pg" -t "pg-local:$major" .
CONTAINER_RUNTIME=container bash smoke-test.sh "pg-local:$major" "$pg"
```

The first build compiles V8 11.5. Reuse the builder cache across majors.
`--build-arg JOBS=2` controls compilation parallelism. Reduce it to 1 if
memory is limited. Changing it recompiles V8. CI builds with `JOBS=4` and
keeps the compiled V8 in the `buildcache-v8-amd64` and `buildcache-v8-arm64`
tags, which are build caches and not runnable images. The smoke test starts a fresh database with all Linux
capabilities dropped, checks the OS user and server process, and exercises
all three extensions over TCP.

To test a same-major upgrade locally, pass a previous image as the third
argument after building the candidate. For example, with the Docker build
above, run this once a previous major tag is available.

```sh
docker pull "ghcr.io/sesamecare/postgres-postgis-plv8:$major"
bash smoke-test.sh "pg-local:$major" "$pg" "ghcr.io/sesamecare/postgres-postgis-plv8:$major"
```

The test creates a disposable volume and writes geometry, JSONB, a vector and
a PLV8 function using the old image. It stops that server, mounts the same
volume on the candidate, updates the extensions and checks the saved data.
On Apple Container a separate helper prepares a writable directory in the
empty volume. Both database servers run as `postgres`.

## CI and publication

Pull requests run fresh and upgrade tests on native AMD64 and ARM64 runners.
The upgrade baseline is the last published major tag. On first publication,
PostgreSQL 16 on AMD64 falls back to the old `:main` image. Other new majors
or architectures test a restart with the candidate until a baseline exists.

Pushes to `main`, Monday rebuilds and manual runs on `main` publish to GHCR.
Each major publishes as soon as **both** of its architectures pass. A failure
leaves that major out of the release and the workflow reports the failure.
Successful majors can still publish. A shared V8 build failure blocks all
images that need it.

The final job combines verified manifests into a GitHub Release. It skips
rebuilds when the PostgreSQL and extension versions, image build inputs and
installed package versions match the previous release. Changing only a build
timestamp or the revision label can refresh a rolling tag without creating a
release. Dated tags are never reassigned by this workflow.

## Maintenance

The [daily update workflow](.github/workflows/update-postgres.yaml) checks
[Google's Cloud SQL version table](https://docs.cloud.google.com/sql/docs/postgres/db-versions)
and opens or refreshes one PR for newer patches. It updates `versions.txt`
and keeps the Dockerfile default in sync. It never downgrades a pin, adds a
major, or changes an extension. Google can publish versions after they reach
individual instances. The check uses public data and needs no GCP credentials.

- Review the PR and approve the image workflow if GitHub prompts you. Check
  that both architectures build and pass before merging. If Google announces
  a release ahead of its Bookworm image or PGDG headers, rerun CI once
  both are available.
- To add a major, update `versions.txt` and the table above after checking
  Cloud SQL extension compatibility.
- For new extension releases, verify the upstream archives and update
  `checksums.sha256`. For PLV8, also check the upstream `deps/v8-cmake`
  revision and the Dockerfile checksum. Review the PostgreSQL 11 and 18 compatibility
  fixes in `build-extensions.sh` when changing PLV8.
- The [weekly extension check](.github/workflows/check-extensions.yaml)
  compares all three pins per major with Google's support tables. Differences
  fail the check and appear in the run summary. Missing or ambiguous data
  also fails the check. Review the changes before updating source hashes.
  This workflow is read-only and can also be run manually.
