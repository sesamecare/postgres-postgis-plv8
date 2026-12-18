"""Publish a dated snapshot of the verified multi-platform images for this run."""

import datetime
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def snapshots():
    tags = json.loads(output("gh", "release", "list", "--exclude-drafts", "--limit", "100",
                             "--json", "tagName"))
    return [item["tagName"] for item in tags
            if re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.[0-9]+", item["tagName"])]


def next_tag(tags, today):
    numbers = [int(tag.split(".")[-1]) for tag in tags if tag.startswith(today + ".")]
    return f"{today}.{max(numbers, default=0) + 1}"


def published(pins, directory):
    images = {}
    missing = []
    for line in pins.splitlines():
        if not line or line.startswith("#"):
            continue
        pg, postgis, plv8, vector = line.split()
        receipt = directory / f"{pg}.json"
        if not receipt.is_file():
            missing.append(pg)
            continue
        info = json.loads(receipt.read_text())
        if not re.fullmatch("sha256:[0-9a-f]{64}", info["digest"]):
            raise ValueError(f"Invalid manifest digest for {pg}")
        images[pg.split(".")[0]] = dict(
            postgres=pg, postgis=postgis, plv8=plv8, vector=vector,
            digest=info["digest"], fingerprint=info["fingerprint"],
        )
    return images, missing


def changed(images, previous):
    # Registry digests can change from timestamps alone on scheduled rebuilds.
    return [major for major, image in images.items()
            if any(previous.get(major, {}).get(k) != v for k, v in image.items() if k != "digest")]


def notes(repo, tag, images, missing, updates, history):
    lines = ["## Changes", "", "Updated PostgreSQL majors " + ", ".join(updates) + ".", ""]
    if history:
        lines.extend([history, ""])
    if missing:
        lines.extend(["**Not published in this run**  " + ", ".join(missing), ""])
    lines += [
        "## Linux AMD64 and ARM64", "",
        "| PostgreSQL | PostGIS | PLV8 | pgvector | Release tag | Manifest digest |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for major, row in images.items():
        lines.append(f"| {row['postgres']} | {row['postgis']} | {row['plv8']} | "
                     f"{row['vector']} | `{major}-{tag}` | `{row['digest']}` |")
    lines += ["", "```sh"]
    lines += [f"docker pull {repo}:{major}-{tag}" for major in images]
    lines += [
        "```", "", "## Upgrades", "",
        "Back up the database before upgrading. Reuse a data volume only within the same "
        "PostgreSQL major. Check installed extension versions in each database and run "
        "`ALTER EXTENSION … UPDATE` where needed. Use a dump and restore or `pg_upgrade` "
        "to change PostgreSQL majors.",
    ]
    return "\n".join(lines) + "\n"


def tag_manifest(repo, tag, digest):
    target = f"{repo}:{tag}"
    tools = ["docker", "buildx", "imagetools"]
    # A failed release may have left its tags behind. Never retarget one.
    result = subprocess.run([*tools, "inspect", "--raw", target], capture_output=True)
    if result.returncode == 0:
        if "sha256:" + hashlib.sha256(result.stdout).hexdigest() != digest:
            raise RuntimeError(f"Refusing to overwrite {target}")
        return
    if not re.search(rb"manifest unknown|: not found\s*$", result.stderr, re.I):
        raise RuntimeError(result.stderr.decode())
    subprocess.run([*tools, "create", "-t", target, "--metadata-file", "tag.json",
                    f"{repo}@{digest}"], check=True)
    if json.loads(Path("tag.json").read_text())["containerimage.descriptor"]["digest"] != digest:
        raise RuntimeError(f"Unexpected digest for {target}")


def main():
    repo, sha = os.environ["IMAGE"], os.environ["GITHUB_SHA"]
    images, missing = published(Path("versions.txt").read_text(), Path("published"))
    if not images:
        raise SystemExit("No verified images to release")
    tags = snapshots()
    previous = {}
    if tags:
        previous = json.loads(output("gh", "release", "download", tags[0],
                                     "--pattern", "images.json", "--output", "-"))
    updates = changed(images, previous)
    if not updates:
        print("Versions, image inputs and runtime packages are unchanged. Skipping release.")
        return

    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y.%m.%d")
    tag = next_tag(tags, today)
    history = output("git", "log", "--no-merges", "--format=- %s (%h)",
                     f"{tags[0]}..{sha}" if tags else sha, "--max-count=30")
    Path("notes.md").write_text(notes(repo, tag, images, missing, updates, history))
    Path("images.json").write_text(json.dumps(images, indent=2) + "\n")
    for major, row in images.items():
        tag_manifest(repo, f"{major}-{tag}", row["digest"])
    subprocess.run(["gh", "release", "create", tag, "--target", sha, "--title", tag,
                    "--notes-file", "notes.md", "images.json"], check=True)


if __name__ == "__main__":
    main()
