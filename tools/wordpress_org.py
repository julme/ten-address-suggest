#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish the checkout-tested artifact from a stable GitHub release."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import time
from urllib.request import urlopen

import package


SLUG = package.SLUG
REPO = f"julme/{SLUG}"
SVN_URL = f"https://plugins.svn.wordpress.org/{SLUG}"
INFO_URL = f"https://api.wordpress.org/plugins/info/1.2/?action=plugin_information&request%5Bslug%5D={SLUG}"
NUMBER = r"(?:0|[1-9][0-9]*)"


def release_version(event):
    if os.environ.get("GITHUB_EVENT_NAME") != "release" or event.get("action") != "published":
        raise SystemExit("Expected a release publication event.")
    release = event["release"]
    tag = release["tag_name"]
    if (os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != f"refs/tags/{tag}"
            or release["draft"] is not False or release["prerelease"] is not False
            or tag == "v0.1.0" or not re.fullmatch(rf"v{NUMBER}\.{NUMBER}\.{NUMBER}", tag)):
        raise SystemExit("Expected a published stable vX.Y.Z release for this repository.")
    return package.version(tag)


def recheck(event):
    release_id = event["release"]["id"]
    live = json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/releases/{release_id}"]))
    release_version({**event, "release": live})
    ref = os.environ["GITHUB_REF"]
    refs = subprocess.check_output(
        ["git", "ls-remote", "--exit-code", "origin", ref, ref + "^{}"], text=True
    )
    commits = {name: sha for sha, name in (line.split() for line in refs.splitlines())}
    if commits.get(ref + "^{}", commits[ref]) != os.environ["GITHUB_SHA"]:
        raise SystemExit("Release tag moved during the checks.")


def tested_files(directory, version, digest):
    name = package.installer_name(version, wordpress_org=True)
    archive = (directory / name).read_bytes()
    checksum = (directory / (name + ".sha256")).read_bytes()
    if sha256(archive).hexdigest() != digest or checksum != f"{digest}  {name}\n".encode():
        raise SystemExit("Installer does not match the tested SHA-256 and checksum file.")
    return package.verified_files(archive, wordpress_org=True)


def release_icons(git_env):
    """Read only the two directory icons from the verified release checkout."""
    directory = package.ROOT / ".wordpress-org"
    icons = {}
    for size in (128, 256):
        name = f"icon-{size}x{size}.png"
        path = directory / name
        if directory.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
            raise SystemExit(f"Missing, unsafe or oversized directory icon: {name}")
        data = path.read_bytes()
        header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", size, size)
        if not data.startswith(header) or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"):
            raise SystemExit(f"Expected a {size}x{size} PNG for {name}.")
        committed = subprocess.check_output(
            ["git", "show", f"HEAD:.wordpress-org/{name}"], cwd=package.ROOT, env=git_env
        )
        if data != committed:
            raise SystemExit(f"Directory icon differs from the release commit: {name}")
        icons[name] = data
    return icons


def svn(root, *args, password=None):
    subprocess.run(
        ["svn", *args, "--non-interactive", "--no-auth-cache"], cwd=root, check=True,
        input=password + "\n" if password else None, text=True,
    )


def tree(directory):
    paths = list(directory.rglob("*"))
    if directory.is_symlink() or any(p.is_symlink() for p in paths):
        raise SystemExit("Unexpected symlink in the SVN release tree.")
    return {p.relative_to(directory).as_posix(): p.read_bytes() for p in paths if p.is_file()}


def stage_icons(root, icons):
    assets = root / "assets"
    if not assets.exists() and not assets.is_symlink():
        svn(root, "mkdir", "assets")
    elif not assets.is_symlink() and assets.is_dir():
        svn(root, "update", "--ignore-externals", "--set-depth", "immediates", "assets")
    if assets.is_symlink() or not assets.is_dir():
        raise SystemExit("Unsafe SVN assets directory.")
    for name, content in icons.items():
        path = assets / name
        target = f"assets/{name}"
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise SystemExit(f"Unsafe SVN icon path: {target}")
        is_new = not path.exists()
        if is_new or path.read_bytes() != content:
            path.write_bytes(content)
        if is_new:
            svn(root, "add", "--no-ignore", "--no-auto-props", target)
        svn(root, "propset", "svn:mime-type", "image/png", target)


def check_trees(root, version, files, icons):
    if tree(root / "trunk") != files or tree(root / "tags" / version) != files:
        raise SystemExit("Staged SVN trees differ from the tested ZIP.")
    assets = root / "assets"
    for name, content in icons.items():
        path = assets / name
        if assets.is_symlink() or path.is_symlink() or not path.is_file() or path.read_bytes() != content:
            raise SystemExit(f"Staged SVN icon differs from the release commit: {name}")


def icon_targets(root, icons):
    for name in icons:
        mime = subprocess.check_output(["svn", "propget", "svn:mime-type", f"assets/{name}"], cwd=root, text=True)
        if mime.strip() != "image/png":
            raise SystemExit(f"Unexpected SVN MIME type for {name}.")
    # An added parent must be committed with its children on the first release.
    status = subprocess.check_output(["svn", "status", "--depth", "empty", "assets"], cwd=root, text=True)
    if not status.strip():
        return [f"assets/{name}" for name in icons]
    if status.split() == ["A", "assets"] and {p.name for p in (root / "assets").iterdir()} == set(icons):
        return ["assets"]
    raise SystemExit("Unexpected changes to the SVN assets directory.")


def stage(root, version, files, icons):
    root.mkdir()
    svn(root, "checkout", "--ignore-externals", "--depth", "immediates", SVN_URL, ".")
    svn(root, "update", "--ignore-externals", "--set-depth", "immediates", "tags")
    svn(root, "update", "--ignore-externals", "--set-depth", "infinity", "trunk")
    trunk = root / "trunk"
    tag = f"tags/{version}"
    if not trunk.is_dir() or not (root / "tags").is_dir():
        raise SystemExit("WordPress.org must provision trunk and tags first.")
    target = tuple(map(int, version.split(".")))
    for existing in (root / "tags").iterdir():
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", existing.name):
            previous = tuple(map(int, existing.name.split(".")))
            if previous + (0,) * (3 - len(previous)) >= target:
                raise SystemExit("Refusing to overwrite an SVN tag or roll back the directory.")

    # The working copy is disposable. Only obsolete trunk paths may be deleted.
    tree(trunk)
    keep = {trunk / name for name in files}
    keep.update(parent for name in files for parent in (trunk / name).parents)
    for path in sorted(trunk.rglob("*")):
        if path not in keep and path.parent in keep:
            svn(root, "delete", path.relative_to(root).as_posix() + "@")
    for name, content in files.items():
        path = trunk / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    svn(root, "add", "--force", "--no-ignore", "--no-auto-props", "trunk")
    svn(root, "copy", "trunk", tag)
    stage_icons(root, icons)
    check_trees(root, version, files, icons)


def commit(root, version, files, icons):
    username = os.environ.pop("SVN_USERNAME", "")
    password = os.environ.pop("SVN_PASSWORD", "")
    if username != "julme" or not password:
        raise SystemExit("Missing or unexpected WordPress.org deployment credentials.")
    check_trees(root, version, files, icons)
    url = subprocess.check_output(["svn", "info", "--show-item", "url"], cwd=root, text=True)
    if url.strip().rstrip("/") != SVN_URL:
        raise SystemExit("Unexpected SVN repository.")
    targets = icon_targets(root, icons)
    svn(root, "commit", "trunk", f"tags/{version}", *targets, "-m", f"Release {SLUG} {version}",
        "--username", username, "--password-from-stdin", password=password)


def directory_info():
    with urlopen(INFO_URL, timeout=15) as response:
        return json.load(response)


def verify(version):
    # The directory can take hours to index an SVN commit. Retry only this job.
    for attempt in range(16):
        if attempt:
            time.sleep(120)
        try:
            data = directory_info()
            if isinstance(data, dict) and data.get("slug") == SLUG and data.get("version") == version:
                print(f"WordPress.org offers {SLUG} {version}.")
                return
        except (OSError, ValueError):
            pass
        print(f"Directory version still unconfirmed ({attempt + 1}/16).", flush=True)
    raise SystemExit("SVN committed. Check release confirmation and retry only the directory job later.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "stage", "recheck", "commit", "verify"])
    args = parser.parse_args()
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    version = release_version(event)
    git_env = {k: v for k, v in os.environ.items() if k not in ("SVN_USERNAME", "SVN_PASSWORD")}
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], env=git_env, text=True).strip()
    if head != os.environ["GITHUB_SHA"]:
        raise SystemExit("Checkout does not match the release commit.")
    temp = Path(os.environ["RUNNER_TEMP"])
    root = temp / "wordpress-org"
    if args.command == "check":
        release_icons(git_env)
        print(f"Stable release {version} matches the plugin, readme and both directory icons.")
    elif args.command in ("stage", "commit"):
        files = tested_files(temp / "candidate", version, os.environ["TESTED_SHA256"])
        icons = release_icons(git_env)
        if args.command == "stage":
            stage(root, version, files, icons)
        else:
            commit(root, version, files, icons)
    elif args.command == "recheck":
        recheck(event)
    else:
        verify(version)


if __name__ == "__main__":
    main()
