#!/usr/bin/env bash
set -euo pipefail

candidate=$1
major=${2%%.*}
arch=$3
previous="$IMAGE:$major"

# Only a missing tag is a bootstrap. Authentication, platform and network errors fail CI.
if ! output=$(docker pull "$previous" 2>&1); then
    echo "$output" >&2
    if ! grep -Eqi 'manifest unknown|manifest .* not found|: not found$' <<< "$output"; then
        exit 1
    fi
    if [[ $major == 16 && $arch == amd64 ]]; then
        previous="$IMAGE:main"
        docker pull "$previous"
    else
        echo "::notice::No previous PostgreSQL $major image. Testing persistence across a restart."
        previous=$candidate
    fi
fi
bash smoke-test.sh "$candidate" "$2" "$previous"
