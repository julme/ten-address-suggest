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
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
SLUG = "ten-address-suggest"
WORDPRESS_ORG_FILES = (
    "LICENSE",
    "licenses/NOTICE.md",
    "assets/provider.js",
    "includes/places.php",
    "includes/settings.php",
    "readme.txt",
    "ten-address-suggest.php",
)
# Only these plugin catalogs belong in the GitHub installer.
LOCALES = (
    "ar", "cs_CZ", "da_DK", "de_DE", "de_DE_formal", "es_CL", "es_CO", "es_EC",
    "es_ES", "es_MX", "es_VE", "fa_IR", "fr_FR", "gl_ES", "it_IT", "ja", "ko_KR",
    "lo", "nl_BE", "nl_NL", "nl_NL_formal", "ru_RU", "sr_RS", "sv_SE", "tr_TR", "uk",
)
CATALOGS = tuple(f"languages/{SLUG}-{locale}.po" for locale in LOCALES)
FILES = WORDPRESS_ORG_FILES + (f"languages/{SLUG}.pot",) + tuple(
    name for po in CATALOGS for name in (po, po[:-2] + "mo")
)

# Only the WordPress.org installer uses language packs exclusively. Keep these
# edits exact so a changed loader or notice requires review before shipping.
WORDPRESS_ORG_EDITS = {
    f"{SLUG}.php": (
        (b" * Domain Path: /languages\n", b""),
        (
            b"// WordPress 6.8+ registers the Domain Path header automatically for on-demand loading.\n"
            b"if ( version_compare( $GLOBALS['wp_version'], '6.8', '<' ) ) {\n"
            b"\t$GLOBALS['wp_textdomain_registry']->set_custom_path( ID, __DIR__ . '/languages' );\n"
            b"}\n\n",
            b"",
        ),
    ),
    "readme.txt": (
        (
            b"The GitHub installer includes English and translations for 26 locales.",
            b"WordPress manages translations for the directory version through language packs.",
        ),
        (
            b"Load translations on demand, retain the bundled French catalog and update the service disclosures and source notices.",
            b"Use WordPress language packs for the directory version and update the service disclosures and source notices.",
        ),
    ),
    "licenses/NOTICE.md": (
        (
            b"The installer contains the readable PHP and JavaScript sources and the translation sources for all bundled locales.",
            b"This WordPress.org package includes the readable PHP and JavaScript sources and uses WordPress language packs. "
            b"It omits the bundled translation files and their local loading path.",
        ),
        (
            b"tag also includes the tests and packaging instructions.",
            b"tag includes the translations, tests and packaging instructions for the GitHub installer.",
        ),
    ),
}


def wordpress_org_content(name, content):
    for old, new in WORDPRESS_ORG_EDITS.get(name, ()):
        if content.count(old) != 1:
            raise SystemExit(f"Review the WordPress.org translation edits for {name}.")
        content = content.replace(old, new)
    return content


def installer_name(version, *, wordpress_org=False):
    suffix = "-wordpress-org" if wordpress_org else ""
    return f"{SLUG}-{version}{suffix}.zip"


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


def verified_files(archive, *, wordpress_org=False):
    """Return only the checked distribution bytes, without extracting ZIP paths."""
    manifest = WORDPRESS_ORG_FILES if wordpress_org else FILES
    expected = {f"{SLUG}/{name}": name for name in manifest}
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
            if path.is_symlink():
                raise SystemExit(f"Unexpected symlink for {name}.")
            source = path.read_bytes()
            if wordpress_org:
                source = wordpress_org_content(name, source)
            if item.file_size != len(source):
                raise SystemExit(f"{name} differs from the packaged Git revision.")
            files[name] = package.read(item)
            if files[name] != source:
                raise SystemExit(f"{name} differs from the packaged Git revision.")
    if expected:
        raise SystemExit("Missing installer files.")
    return files


def build(*, wordpress_org=False):
    # Keep the original v0.1.0 archive format, independent of commit time and timezone.
    archive = subprocess.check_output(
        [
            "git", "archive", "-0", "--format=zip", "--mtime=2026-12-11T00:00:00Z",
            f"--prefix={SLUG}/", "HEAD^{tree}", "--", *FILES,
        ],
        cwd=ROOT, env={**os.environ, "TZ": "UTC"},
    )
    files = verified_files(archive)
    if not wordpress_org:
        return archive

    # Match the order, Unix file modes and timestamp of the reviewed directory ZIP.
    output = io.BytesIO()
    with ZipFile(output, "w") as package:
        for name in sorted(WORDPRESS_ORG_FILES):
            entry = ZipInfo(f"{SLUG}/{name}", (2026, 12, 15, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, wordpress_org_content(name, files[name]))
    archive = output.getvalue()
    verified_files(archive, wordpress_org=True)
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the ZIP and SHA-256 file")
    parser.add_argument("--tag", help="require the plugin version to match this release tag")
    parser.add_argument("--wordpress-org", action="store_true", help="use WordPress.org language packs")
    args = parser.parse_args()
    name = installer_name(version(args.tag), wordpress_org=args.wordpress_org)
    archive = build(wordpress_org=args.wordpress_org)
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
