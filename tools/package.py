#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the installer from HEAD and check every file against the working tree."""

import argparse
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import subprocess
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SLUG = "ten-address-suggest"
FILES = (
    "LICENSE",
    "licenses/NOTICE.md",
    "assets/provider.js",
    "includes/places.php",
    "includes/settings.php",
    "languages/ten-address-suggest-fr_FR.mo",
    "languages/ten-address-suggest-fr_FR.po",
    "languages/ten-address-suggest.pot",
    "readme.txt",
    "ten-address-suggest.php",
)


def version(tag):
    main = (ROOT / f"{SLUG}.php").read_text(encoding="utf-8")
    readme = (ROOT / "readme.txt").read_text(encoding="utf-8")
    headers = re.findall(r"^ \* Version: (.+)$", main, re.M)
    if len(headers) != 1 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", headers[0]):
        raise SystemExit("Expected a numeric major.minor.patch plugin version.")
    value = headers[0]
    constant = re.findall(r"^const VERSION = '([^']+)';$", main, re.M)
    stable = re.findall(r"^Stable tag: (.+)$", readme, re.M)
    if constant != [value] or stable != [value]:
        raise SystemExit("Plugin header, VERSION and Stable tag must agree.")
    if tag is not None and tag != f"v{value}":
        raise SystemExit(f"Expected tag v{value}, got {tag}.")
    return value


def verified_files(archive):
    """Return only the checked distribution bytes, without extracting ZIP paths."""
    expected = {f"{SLUG}/{name}": name for name in FILES}
    directories = {f"{p}/" for name in expected for p in Path(name).parents if p != Path(".")}
    files = {}
    with ZipFile(io.BytesIO(archive)) as package:
        for item in package.infolist():
            if item.is_dir() and item.filename in directories:
                directories.remove(item.filename)
                continue
            name = expected.pop(item.filename, None)
            if not name or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG):
                raise SystemExit("Unexpected installer contents.")
            path = ROOT / name
            if path.is_symlink() or item.file_size != path.stat().st_size:
                raise SystemExit(f"{name} differs from the packaged Git revision.")
            files[name] = package.read(item)
            if files[name] != path.read_bytes():
                raise SystemExit(f"{name} differs from the packaged Git revision.")
    if expected:
        raise SystemExit("Missing installer files.")
    return files


def build():
    # Keep the original v0.1.0 archive format, independent of commit time and timezone.
    archive = subprocess.check_output(
        [
            "git", "archive", "-0", "--format=zip", "--mtime=2026-12-11T00:00:00Z",
            f"--prefix={SLUG}/", "HEAD^{tree}", "--", *FILES,
        ],
        cwd=ROOT, env={**os.environ, "TZ": "UTC"},
    )
    verified_files(archive)
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the ZIP and SHA-256 file")
    parser.add_argument("--tag", help="require the plugin version to match this release tag")
    args = parser.parse_args()
    name = f"{SLUG}-{version(args.tag)}.zip"
    archive = build()
    checksum = f"{hashlib.sha256(archive).hexdigest()}  {name}\n"
    args.output.mkdir(parents=True, exist_ok=True)
    files = {args.output / name: archive, args.output / (name + ".sha256"): checksum.encode()}
    for path, content in files.items():
        if path.is_symlink() or (path.exists() and path.read_bytes() != content):
            raise SystemExit(f"Choose a fresh output directory to avoid replacing {path}.")
    for path, content in files.items():
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(content)
    print(checksum, end="")


if __name__ == "__main__":
    main()
