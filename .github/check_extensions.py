"""Compare extension pins with the public Cloud SQL support tables."""

import re
import sys
from pathlib import Path


def rows(table):
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        if len(cells) == 2:
            yield tuple(" ".join(re.sub(r"<[^>]*>", "", cell).split()) for cell in cells)


def supported(html, major):
    tables = list(re.findall(r"<table\b[^>]*>(.*?)</table>", html, re.I | re.S))
    postgis, plv8, vector = [], [], []
    for table in tables:
        for key, value in rows(table):
            if "PostGIS extension" in table and key == f"PostgreSQL {major}":
                postgis.append(value)
            elif key == "plv8":
                plv8.extend(re.findall(r"Cloud SQL for PostgreSQL uses version (\d+\.\d+\.\d+)", value))
            elif key == "pgvector":
                rules = re.findall(
                    r"PostgreSQL versions? (\d+)( and later)? supports? (?:up to )?version (\d+\.\d+\.\d+)",
                    value,
                )
                for pg, later, version in rules:
                    if major == int(pg) or (later and major > int(pg)):
                        vector.append(version)
    for name, values in (("PostGIS", postgis), ("PLV8", plv8), ("pgvector", vector)):
        if len(values) != 1 or not re.fullmatch(r"\d+\.\d+\.\d+", values[0]):
            raise ValueError(f"Cannot determine {name} support for PostgreSQL {major}")
        yield name, values[0]


def differences(pins, html):
    for line in pins.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        pg, *versions = line.split()
        major = int(pg.split(".")[0])
        for version, (name, expected) in zip(versions, supported(html, major), strict=True):
            if version != expected:
                yield f"| {pg} | {name} | {version} | {expected} |"


if __name__ == "__main__":
    changes = list(differences(Path("versions.txt").read_text(), sys.stdin.read()))
    if changes:
        print("## Cloud SQL extension versions need review\n")
        print("| PostgreSQL | Extension | Image | Cloud SQL |")
        print("| --- | --- | --- | --- |")
        print(*changes, sep="\n")
        print("\nReview release compatibility and source checksums before changing pins.")
        sys.exit(1)
    print("All extension versions match the Cloud SQL table.")
