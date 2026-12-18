"""Read Google's Cloud SQL version table from stdin and advance existing pins."""

import re
import sys
from pathlib import Path


def cloud_sql_versions(html):
    versions = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        if len(cells) < 2:
            continue
        name, version = (re.sub(r"<[^>]*>", "", cell).strip() for cell in cells[:2])
        match = re.fullmatch(r"PostgreSQL ([0-9]+)(?:\s+\(default\))?", name)
        if not match:
            continue
        major = match[1]
        if not re.fullmatch(rf"{major}\.[0-9]+", version) or major in versions:
            raise ValueError(f"Unexpected Cloud SQL version for PostgreSQL {major}")
        versions[major] = version
    return versions


def update(pins, dockerfile, html):
    available = cloud_sql_versions(html)
    targets = {}
    for line in pins.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        current = line.split()[0]
        major, minor = current.split(".")
        targets[current] = current
        if major not in available:
            raise ValueError(f"Cloud SQL table missing PostgreSQL {major}")
        candidate = available[major]
        # An instance can already be ahead of Google's published table.
        if int(candidate.split(".")[1]) > int(minor):
            targets[current] = candidate

    default = re.search(r"^ARG POSTGRES_VERSION=([0-9]+\.[0-9]+)$", dockerfile, re.M)
    if not default or default[1] not in targets:
        raise ValueError("Dockerfile default must be pinned in versions.txt")
    for current, candidate in targets.items():
        if current == candidate:
            continue
        pins = re.sub(rf"^{re.escape(current)}(?=\s)", candidate, pins, flags=re.M)
        if current == default[1]:
            dockerfile = dockerfile.replace(default[0], f"ARG POSTGRES_VERSION={candidate}")
        print(f"PostgreSQL {current} → {candidate}")
    return pins, dockerfile


if __name__ == "__main__":
    pins = Path("versions.txt")
    dockerfile = Path("Dockerfile")
    new_pins, new_dockerfile = update(pins.read_text(), dockerfile.read_text(), sys.stdin.read())
    if new_pins != pins.read_text():
        pins.write_text(new_pins)
        dockerfile.write_text(new_dockerfile)
