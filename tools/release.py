#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan a stable release offline. Only --publish and --resume can write to GitHub."""

import argparse
from dataclasses import dataclass
from datetime import date
import gettext
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from zipfile import ZipFile

import package
import wordpress_org as wp


ROOT = package.ROOT
SLUG, REPO = wp.SLUG, wp.REPO
WEB = f"https://github.com/{REPO}"
PHP = f"{SLUG}.php"
PO = f"languages/{SLUG}-fr_FR.po"
MO = PO[:-2] + "mo"
POT = f"languages/{SLUG}.pot"
ENVIRONMENT = "wordpress-org"
VERSION = rf"{wp.NUMBER}\.{wp.NUMBER}\.{wp.NUMBER}"
TIMEOUT = 3600


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def command(*args, data=None):
    """Run a local program without a shell. Never pass deployment credentials."""
    env = {k: v for k, v in os.environ.items() if k not in ("SVN_USERNAME", "SVN_PASSWORD")}
    env.update(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", GH_HOST="github.com")
    return subprocess.run(args, cwd=ROOT, env=env, input=data, stdout=subprocess.PIPE,
                          timeout=180, check=True).stdout


def git(*args):
    return command("git", "--no-optional-locks", *args).decode().strip()


def api(endpoint):
    return json.loads(command("gh", "api", "--method", "GET", f"repos/{REPO}/{endpoint}"))


def read(name):
    path = ROOT / name
    require(path.resolve() == path and path.is_file(), f"Missing or unsafe source: {name}")
    return path.read_bytes()


def number(value):
    require(re.fullmatch(VERSION, value), f"Expected a stable X.Y.Z version, got {value!r}.")
    return tuple(map(int, value.split(".")))


def previous(version):
    tags = git("tag", "--list", "v*").splitlines()
    older = [t[1:] for t in tags if re.fullmatch("v" + VERSION, t) and number(t[1:]) < number(version)]
    require(older, "Fetch the previous stable tag before preparing a release.")
    old = max(older, key=number)
    git("merge-base", "--is-ancestor", "v" + old, "HEAD")
    return old


def once(text, old, new):
    require(text.count(old) == 1, f"Expected exactly one occurrence of {old!r}. Review the source.")
    return text.replace(old, new)


def compile_catalog(po):
    return command("msgfmt", "--check", "-o", "-", "-", data=po)


def check_messages():
    # msgcmp checks sources even if a PHP string was added without refreshing the POT.
    keys = ("__", "_e", "esc_html__", "esc_html_e", "esc_attr__", "esc_attr_e",
            "_x:1,2c", "esc_html_x:1,2c", "esc_attr_x:1,2c", "_n:1,2", "_nx:1,2,4c")
    extracted = command("xgettext", "--from-code=UTF-8", "--language=PHP", "--keyword=",
                        *("--keyword=" + k for k in keys), "-o", "-",
                        *(name for name in package.FILES if name.endswith(".php")))
    description = re.search(r"^ \* Description: (.+)$", read(PHP).decode(), re.M)
    require(description, "Missing plugin description.")
    quoted = json.dumps(description[1], ensure_ascii=False)
    extracted += f'\nmsgid {quoted}\nmsgstr ""\n'.encode()
    command("msgcmp", "--use-untranslated", POT, "-", data=extracted)
    for po in package.CATALOGS:
        command("msgcmp", "--no-fuzzy-matching", po, POT)


def messages(mo, main):
    catalog = gettext.GNUTranslations(BytesIO(mo))
    strings = {k: v for k, v in catalog._catalog.items() if k}
    for key in ("Plugin Name", "Author", "Author URI", "Description"):
        values = re.findall(rf"^ \* {key}: (.+)$", main.decode(), re.M)
        require(len(values) == 1, f"Missing or ambiguous plugin header: {key}")
        value = values[0]
        if key == "Description":
            require(value in strings, "Update the French description before packaging.")
        else:
            strings[value] = value
    return strings


def french_changes(old, mo, main):
    before = messages(*(command("git", "show", f"v{old}:{path}") for path in (MO, PHP)))
    after = messages(mo, main)
    return sorted(f"{key} → {text}" for key, text in after.items() if before.get(key) != text)


def version_edits(old, version, changes):
    require(number(version) > number(old), "The release version must increase.")
    require(changes and all(c.strip() and len(c.splitlines()) == 1 and not re.search(r"[\r\n\x00]", c)
                            for c in changes), "Provide --change with one public release note per line.")
    edits = {}

    def update(name, pairs):
        text = read(name).decode()
        for source, target in pairs:
            text = once(text, source, target)
        edits[name] = text.encode()

    update(PHP, [(f" * Version: {old}\n", f" * Version: {version}\n"),
                 (f"const VERSION = '{old}';", f"const VERSION = '{version}';")])
    bullets = "\n".join("* " + c.strip() for c in changes)
    header = "== Changelog ==\n\n"
    update("readme.txt", [(f"Stable tag: {old}\n", f"Stable tag: {version}\n"),
                           (f"[Version {old} source]({WEB}/tree/v{old})",
                            f"[Version {version} source]({WEB}/tree/v{version})"),
                           (header, f"{header}= {version} =\n{bullets}\n\n")])
    # Change only the current release pointers. Leave historical references intact.
    pointers = {
        "README.md": ["**Version {}**", "docs/releases/v{}.md)",
                      "docs/releases/v{}.md#recreate-the-installer", "--tag v{}`"],
        "docs/installation.md": ["Version {} requires", "releases/v{}.md", "version **{}**"],
        "licenses/NOTICE.md": ["The v{} tag", "[Version {} source]", "/tree/v{})"],
    }
    for name, markers in pointers.items():
        text = read(name).decode()
        for marker in markers:
            text = once(text, marker.format(old), marker.format(version))
        if name != "licenses/NOTICE.md":
            archive = package.installer_name(old)
            require(archive in text, f"Missing installer link in {name}")
            text = text.replace(archive, package.installer_name(version))
        edits[name] = text.encode()
    for name in (*package.CATALOGS, POT):
        update(name, [(f"Project-Id-Version: {SLUG} {old}\\n", f"Project-Id-Version: {SLUG} {version}\\n")])
    for po in package.CATALOGS:
        edits[po[:-2] + "mo"] = compile_catalog(edits[po])
    return edits


def render(template, edits, directory):
    """Reuse the actual packager's ordered entries, modes, timestamps and compression."""
    out = BytesIO()
    with ZipFile(BytesIO(template)) as source, ZipFile(out, "w") as archive:
        for info in source.infolist():
            name = info.filename.removeprefix(SLUG + "/")
            data = source.read(info)
            if name in edits:
                data = package.wordpress_org_content(name, edits[name]) if directory else edits[name]
            mode = info.external_attr
            archive.writestr(info, data)
            # zipfile fills zero attributes with 0600. Preserve Git's original value.
            info.external_attr = mode
    return out.getvalue()


def bundle(version, data, directory):
    name = package.installer_name(version, wordpress_org=directory)
    return {name: data, name + ".sha256": f"{sha256(data).hexdigest()}  {name}\n".encode()}


def release_notes(version, changes, github, wordpress):
    tag = "v" + version
    archive = package.installer_name(version)
    lines = [f"# {SLUG} {tag}", "", "## Changes", ""]
    lines += ["- " + change.strip() for change in changes]
    lines += ["", f"[GitHub ZIP]({WEB}/releases/download/{tag}/{archive}) · "
              f"[SHA-256]({WEB}/releases/download/{tag}/{archive}.sha256) · "
              f"[Installation]({WEB}/blob/{tag}/docs/installation.md) · [Source]({WEB}/tree/{tag})", "",
              "The GitHub ZIP includes translations for 26 locales. WordPress.org serves language packs "
              "and repackages the plugin from SVN. The public ZIP can have a different checksum.", "",
              "| Installer | Bytes | SHA-256 |", "| --- | ---: | --- |"]
    for name, data in [("GitHub", github), ("WordPress.org deployment", wordpress)]:
        lines.append(f"| {name} | {len(data):,} | `{sha256(data).hexdigest()}` |")
    lines += ["", "## Recreate the installer", "", "From a clean checkout of this tag, run", "",
              "```sh", f"python3 -B tools/package.py build/github --tag {tag}",
              f"python3 -B tools/package.py build/wordpress-org --tag {tag} --wordpress-org", "```"]
    return ("\n".join(lines) + "\n").encode()


@dataclass
class Release:
    version: str
    base: str
    files: dict
    github: dict
    wordpress: dict
    notes: bytes
    translations: list

    @property
    def tag(self):
        return "v" + self.version

    @property
    def title(self):
        return f"{SLUG} {self.tag}"

    def show(self):
        print(f"{self.title} from {self.base}")
        for files in (self.github, self.wordpress):
            print(next(value.decode().strip() for name, value in files.items() if name.endswith(".sha256")))
        print(f"New or revised French strings: {len(self.translations)}")
        for text in self.translations:
            print("  " + text)
        if self.translations:
            print(f"https://translate.wordpress.org/projects/wp-plugins/{SLUG}/stable/fr/default/")
        if self.files:
            print("Release paths:", ", ".join(self.files))


def prepare(version, changes, existing=False):
    number(version)
    base = git("rev-parse", "HEAD")
    current = package.version(None)
    old = previous(version)
    require((current == version if existing else current == old), "Version does not match the release base.")
    check_messages()
    wp.release_icons(os.environ)
    edits = {} if existing else version_edits(old, version, changes)
    translations = french_changes(old, edits.get(MO, read(MO)), edits.get(PHP, read(PHP)))
    archives = []
    for directory in (False, True):
        raw = package.build(wordpress_org=directory)
        archives.append(render(raw, edits, directory) if edits else raw)
    github = bundle(version, archives[0], False)
    wordpress = bundle(version, archives[1], True)
    path = f"docs/releases/v{version}.md"
    notes = read(path) if existing else release_notes(version, changes, *archives)
    generated = {path: notes, **{f"dist/{k}": data for k, data in github.items()}}
    if existing:
        for po in package.CATALOGS:
            require(compile_catalog(read(po)) == read(po[:-2] + "mo"), f"Compiled catalog differs: {po}")
        for name, value in generated.items():
            require(read(name) == value, f"Committed artifact differs: {name}")
    else:
        for name in generated:
            require(not os.path.lexists(ROOT / name), f"Refusing to overwrite {name}.")
        edits.update(generated)
    require(git("rev-parse", "HEAD") == base, "The checkout moved during preparation.")
    return Release(version, base, edits, github, wordpress, notes, translations)


def check_checkout():
    require(git("symbolic-ref", "--short", "HEAD") == "main", "Use the main branch.")
    require(not git("status", "--porcelain", "--untracked-files=all"),
            "Commit or set aside unrelated work first. No changes were staged.")
    for opts in ([], ["--push"]):
        require(git("remote", "get-url", *opts, "--all", "origin") == WEB + ".git",
                f"Expected exactly one origin URL, {WEB}.git.")


def check_protection():
    require(json.loads(command("gh", "api", "--method", "GET", "user"))["login"] == "julme",
            "Use the julme GitHub account.")
    path = f"environments/{ENVIRONMENT}"
    env = api(path)
    reviewers = [r for rule in env["protection_rules"] if rule["type"] == "required_reviewers"
                 for r in rule["reviewers"]]
    require(not any(rule.get("prevent_self_review") for rule in env["protection_rules"]),
            "julme must be allowed to review this release. Check the environment before publishing.")
    require(len(reviewers) == 1 and reviewers[0]["type"] == "User"
            and reviewers[0]["reviewer"]["login"] == "julme", "Expected manual review by julme only.")
    rules = api(path + "/deployment-branch-policies")
    require(env["deployment_branch_policy"]["custom_branch_policies"]
            and rules["total_count"] == 1
            and [(r["type"], r["name"]) for r in rules["branch_policies"]] == [("tag", "v*.*.*")],
            "Unexpected deployment policy. Check the protected environment.")


def refs():
    lines = git("ls-remote", "origin", "refs/heads/main", "refs/tags/v*").splitlines()
    return {name: sha for sha, name in (line.split() for line in lines)}


def tag_target(server, tag):
    ref = "refs/tags/" + tag
    return server.get(ref + "^{}", server.get(ref))


def require_target(rel, sha, tagged):
    check_checkout()
    require(git("rev-parse", "HEAD") == sha, "Local HEAD moved.")
    server = refs()
    require(server.get("refs/heads/main") == sha, "Remote main moved.")
    if tagged:
        require(tag_target(server, rel.tag) == sha, "Missing or moved GitHub tag.")
    else:
        require(tag_target(server, rel.tag) is None, "A remote tag appeared.")


def preflight(rel, resume):
    check_checkout()
    check_protection()
    require(git("rev-parse", "HEAD") == rel.base, "HEAD changed during preparation.")
    server = refs()
    git("merge-base", "--is-ancestor", server["refs/heads/main"], rel.base)
    tags = [s.rsplit("/", 1)[1] for s in server if re.fullmatch("refs/tags/v" + VERSION, s)]
    require(not any(number(t[1:]) > number(rel.version) for t in tags), "Newer remote version already exists.")
    local = git("tag", "--list", rel.tag)
    remote = tag_target(server, rel.tag)
    if resume:
        require(git("log", "-1", "--format=%s") == "Prepare " + rel.title,
                "Resume only a commit prepared by this command.")
        if local:
            require(git("rev-parse", f"{rel.tag}^{{commit}}") == rel.base
                    and git("cat-file", "-t", rel.tag) == "tag", "Unexpected local tag.")
        if remote:
            require(remote == rel.base == server["refs/heads/main"] and local
                    and server["refs/tags/" + rel.tag] == git("rev-parse", "refs/tags/" + rel.tag),
                    "Resume tag does not match the release commit.")
    else:
        require(not local and not remote, "The release tag already exists.")
    existing = [r for r in api("releases?per_page=100") if r["tag_name"] == rel.tag]
    require(not existing or (resume and remote and len(existing) == 1
                              and not existing[0]["draft"] and not existing[0]["prerelease"]),
            "Unexpected release or draft. Inspect GitHub before proceeding.")
    if not existing:
        ensure_new_svn_tag(rel)
    return bool(remote), bool(existing)


def ensure_new_svn_tag(rel):
    page = download(wp.SVN_URL + "/tags/").decode()
    tags = re.findall(r'href="([0-9]+(?:\.[0-9]+){1,2})/"', page)
    require(f"/{SLUG}/tags" in page and 'href="../"' in page, "Unexpected SVN tag listing.")
    for tag in tags:
        value = tuple(map(int, tag.split(".")))
        require(value + (0,) * (3 - len(value)) < number(rel.version),
                "SVN already contains this or a newer release. Do not republish.")


def commit_release(rel):
    for name in rel.files:
        require((ROOT / name).resolve() == ROOT / name, f"Unsafe release path: {name}")
    check_checkout()
    require(git("rev-parse", "HEAD") == rel.base, "HEAD changed before commit.")
    for name, value in rel.files.items():
        path = ROOT / name
        with path.open("xb" if name.startswith(("docs/releases/", "dist/")) else "wb") as stream:
            stream.write(value)
    git("add", "--", *rel.files)
    git("diff", "--cached", "--check", "--", *rel.files)
    git("commit", "--only", "-m", "Prepare " + rel.title, "--", *rel.files)
    sha = git("rev-parse", "HEAD")
    require(git("rev-parse", "HEAD^") == rel.base, "Unexpected release parent.")
    check_checkout()
    return sha


def same_installers(rel):
    # Rebuild from the actual commit with the original packager before pushing anything.
    package.version(rel.tag)
    for directory, expected in ((False, rel.github), (True, rel.wordpress)):
        data = package.build(wordpress_org=directory)
        require(bundle(rel.version, data, directory) == expected, "Preview differs from the committed ZIP.")
    for name, value in rel.files.items():
        require(read(name) == value, f"Release file changed: {name}")


def push(ref):
    git("-c", "remote.origin.mirror=false", "push", "--no-follow-tags", "--recurse-submodules=no",
        "origin", f"{ref}:{ref}")


def check_digests(items, files, release=False):
    for name, data in files.items():
        matching = [a for a in items if a["name"] == name]
        require(len(matching) == 1, f"Expected one artifact for {name}.")
        item = matching[0]
        ready = item["state"] == "uploaded" if release else not item["expired"]
        require(ready and item["size" if release else "size_in_bytes"] == len(data)
                and item["digest"] == "sha256:" + sha256(data).hexdigest(),
                f"Wrong size, checksum or state for {name}.")


def wait_ci(rel, sha, ref, deploy=False):
    workflow, event = ("wordpress-org.yml", "release") if deploy else ("checks.yml", "push")
    path = f"actions/workflows/{workflow}/runs?event={event}&head_sha={sha}&per_page=100"
    deadline = time.monotonic() + TIMEOUT
    last = None
    run_id = None
    while time.monotonic() < deadline:
        if run_id is None:
            runs = [r for r in api(path)["workflow_runs"] if r["head_branch"] == ref]
            if not runs:
                time.sleep(10)
                continue
            run_id = max(r["id"] for r in runs)
        run_path = f"actions/runs/{run_id}"
        link = f"{WEB}/actions/runs/{run_id}"
        run = api(run_path)
        require(run["head_sha"] == sha and run["head_branch"] == ref and run["event"] == event
                and run["path"] == f".github/workflows/{workflow}", "Wrong workflow run.")
        status = run["status"]
        if status != last:
            print(f"{ref} {workflow} {status} {link}", flush=True)
        if deploy and status == "waiting" and last != status:
            pending = api(run_path + "/pending_deployments")
            if not pending:
                time.sleep(10)
                continue
            require(len(pending) == 1 and pending[0]["environment"]["name"] == ENVIRONMENT
                    and [r["reviewer"]["login"] for r in pending[0]["reviewers"]] == ["julme"],
                    "Unexpected pending review.")
            check_digests(api(run_path + "/artifacts")["artifacts"], rel.wordpress)
            require_target(rel, sha, True)
            print(f"Verified the WordPress.org ZIP. julme must approve {ENVIRONMENT} manually at {link}",
                  flush=True)
        if status == "completed":
            require(run["conclusion"] == "success", f"Check failed or cancelled. Inspect {link}. No automatic retry.")
            if deploy:
                jobs = api(run_path + "/jobs")["jobs"]
                require(all(any(j["name"] == name and j["conclusion"] == "success" for j in jobs)
                            for name in ("deploy", "directory")), f"Deployment or directory check skipped. {link}")
                reviews = api(run_path + "/approvals")
                require(any(r["state"] == "approved" and r["user"]["login"] == "julme"
                            and any(e["name"] == ENVIRONMENT for e in r["environments"]) for r in reviews),
                        "No manual approval by julme found.")
            check_digests(api(run_path + "/artifacts")["artifacts"], rel.wordpress if deploy else rel.github)
            return link
        last = status
        time.sleep(15)
    raise SystemExit(f"Timed out waiting for {workflow} on {ref}. Check GitHub before resuming.")


def stable_release(rel):
    item = api("releases/tags/" + rel.tag)
    require(item["tag_name"] == rel.tag and not item["draft"] and not item["prerelease"]
            and api("releases/latest")["id"] == item["id"], "Expected the latest stable GitHub release.")
    check_digests(item["assets"], rel.github, release=True)


def publish(rel, resume):
    tagged, released = preflight(rel, resume)
    sha = rel.base if resume else commit_release(rel)
    print(f"Release commit {sha}. To resume after an interruption, inspect GitHub and use --resume.", flush=True)
    same_installers(rel)
    check_checkout()
    require(git("rev-parse", "HEAD") == sha, "Unexpected local commit before push.")
    if refs().get("refs/heads/main") != sha:
        push("refs/heads/main")
    require_target(rel, sha, tagged)
    if released:
        return sha  # Only the read-only verification phase remains.
    wait_ci(rel, sha, "main")
    if not tagged:
        require_target(rel, sha, False)
        if not git("tag", "--list", rel.tag):
            git("tag", "-a", rel.tag, sha, "-m", rel.title)
        require(git("rev-parse", f"{rel.tag}^{{commit}}") == sha, "Unexpected local tag target.")
        push("refs/tags/" + rel.tag)
    require_target(rel, sha, True)
    wait_ci(rel, sha, rel.tag)
    require_target(rel, sha, True)
    check_protection()
    if not any(r["tag_name"] == rel.tag for r in api("releases?per_page=100")):
        ensure_new_svn_tag(rel)
        runs = api(f"actions/workflows/wordpress-org.yml/runs?event=release&head_sha={sha}&per_page=100")
        require(not any(run["head_branch"] == rel.tag for run in runs["workflow_runs"]),
                "A release run already exists. Inspect GitHub instead of creating another release.")
        require_target(rel, sha, True)
        print(f"Publishing {rel.title} on GitHub.", flush=True)
        command("gh", "release", "create", rel.tag, "--repo", REPO, "--verify-tag", "--latest",
                "--title", rel.title, "--notes-file", "-", *("dist/" + name for name in rel.github),
                data=rel.notes.split(b"\n", 2)[-1])
    return sha


def download(url):
    # Retry only public reads during indexing, never a remote write.
    for attempt in range(4):
        try:
            with urlopen(url, timeout=25) as response:
                require(response.geturl().startswith("https://"), "Unexpected insecure download redirect.")
                return response.read()
        except (URLError, TimeoutError) as error:
            if isinstance(error, HTTPError):
                error.close()
            if attempt == 3 or (isinstance(error, HTTPError) and error.code not in (404, 429, 500, 502, 503, 504)):
                raise
            time.sleep(10 * (attempt + 1))


def public_files(rel):
    expected = package.verified_files(next(iter(rel.wordpress.values())), wordpress_org=True)
    for name, value in rel.github.items():
        require(download(f"{WEB}/releases/download/{rel.tag}/{name}") == value,
                f"GitHub public download differs: {name}")
    for folder in ("trunk", "tags/" + rel.version):
        for name, value in expected.items():
            require(download(f"{wp.SVN_URL}/{folder}/{name}") == value, f"SVN mismatch: {folder}/{name}")
    icons = wp.release_icons(os.environ)
    for name, value in icons.items():
        require(download(f"{wp.SVN_URL}/assets/{name}") == value, f"SVN icon mismatch: {name}")

    url = f"https://downloads.wordpress.org/plugin/{SLUG}.{rel.version}.zip"
    info = json.loads(download(wp.INFO_URL + "&request%5Bfields%5D%5Bicons%5D=1"))
    require(info.get("slug") == SLUG and info.get("version") == rel.version
            and info.get("download_link") == url, "Check the version in the WordPress.org API.")
    for scale, size in (("1x", 128), ("2x", 256)):
        name = f"icon-{size}x{size}.png"
        src = info.get("icons", {}).get(scale, "")
        require(src.split("?")[0] == f"https://ps.w.org/{SLUG}/assets/{name}"
                and download(src) == icons[name], f"Check the public icon: {name}")
    for site in ("wordpress.org", "fr.wordpress.org"):
        require(url.encode() in download(f"https://{site}/plugins/{SLUG}/"), f"Check the listing on {site}.")
    data = download(url)
    require(package.verified_files(data, wordpress_org=True) == expected, "Public ZIP contents differ.")
    require(data == download(f"https://downloads.wordpress.org/plugin/{SLUG}.zip"),
            "The default and versioned downloads differ.")
    return sha256(data).hexdigest()


def verify(rel, sha):
    require(tag_target(refs(), rel.tag) == sha, "Release tag no longer matches the checkout.")
    stable_release(rel)
    link = wait_ci(rel, sha, rel.tag, deploy=True)
    stable_release(rel)
    require(tag_target(refs(), rel.tag) == sha, "Release tag moved during deployment.")
    digest = public_files(rel)
    print(f"Verified {rel.tag} at https://wordpress.org/plugins/{SLUG}/ (public SHA-256 {digest})")
    return link, digest


def write_bundle(folder, files):
    require(folder.resolve() == folder.absolute(), f"Unsafe destination: {folder}")
    for name, value in files.items():
        path = folder / name
        require(not os.path.lexists(path) or
                (not path.is_symlink() and path.is_file() and path.read_bytes() == value),
                f"Refusing to overwrite {path}.")
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        path = folder / name
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(value)


def project():
    root = ROOT.parent.parent
    require(ROOT == root / "github" / SLUG and all(
        (root / name).is_file() and not (root / name).is_symlink()
        for name in ("MEMORY.MD", "TODO.md")), "Use --track only in the maintainer's project layout.")
    return root


def track(rel, sha, link, digest):
    root = project()
    entry = (f"[{rel.tag}]({WEB}/releases/tag/{rel.tag}) at [`{sha[:7]}`]({WEB}/commit/{sha}) "
             f"passed the [release workflow]({link}) with manual approval by `julme`. "
             f"Verified [WordPress.org](https://wordpress.org/plugins/{SLUG}/), both ZIP links, "
             "SVN trunk and tag, and both icons.")
    local = f"wordpress-org/{rel.version}"
    lines = [f"# {rel.title}", "", entry, "", "## SHA-256", ""]
    for group in (rel.github, rel.wordpress):
        lines += [f"- `{name}` — `{sha256(value).hexdigest()}`"
                  for name, value in group.items() if name.endswith(".zip")]
    lines += [f"- Public WordPress.org ZIP — `{digest}`", "",
              f"## French strings to review ({len(rel.translations)})", ""]
    lines += ["- " + item for item in rel.translations]
    write_bundle(root / local, {**rel.wordpress, "README.md": ("\n".join(lines) + "\n").encode()})
    marker = f"<!-- verified {SLUG} {rel.tag} -->"
    for filename, title in (("MEMORY.MD", "Stable release"), ("TODO.md", "Release verification")):
        path = root / filename
        if marker not in path.read_text(encoding="utf-8"):
            with path.open("a", encoding="utf-8") as stream:
                prefix = "- [x] " if filename == "TODO.md" else ""
                stream.write(f"\n## {date.today()} — {title} {rel.tag}\n\n{prefix}{entry} "
                             f"[Report]({local}/README.md)\n{marker}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("version", help="stable version X.Y.Z without v")
    parser.add_argument("--change", action="append", help="public changelog bullet, repeat as needed")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="save a local preview outside this checkout")
    mode.add_argument("--publish", action="store_true", help="commit, push, tag and publish after checks")
    mode.add_argument("--resume", action="store_true", help="continue publishing a prepared release commit")
    mode.add_argument("--verify", action="store_true", help="only inspect an existing release of HEAD")
    parser.add_argument("--track", action="store_true", help="record verified results outside the checkout")
    args = parser.parse_args(argv)
    existing = args.resume or args.verify
    if existing and args.change:
        parser.error("Use the existing release notes when resuming or verifying.")
    if args.track:
        if not (args.publish or existing):
            parser.error("--track requires --publish, --resume or --verify.")
        project()
    if args.publish or args.resume:
        check_checkout()
    rel = prepare(args.version, args.change, existing)
    rel.show()
    if args.output:
        folder = args.output.parent.resolve() / args.output.name
        require(ROOT != folder and ROOT not in folder.resolve().parents and not folder.exists(),
                "Choose a new preview folder outside the Git checkout.")
        write_bundle(folder, {**rel.github, **rel.wordpress, f"{rel.tag}.md": rel.notes})
        print(f"Local preview written to {folder}")
    elif args.publish or existing:
        sha = rel.base if args.verify else publish(rel, args.resume)
        link, digest = verify(rel, sha)
        if args.track:
            track(rel, sha, link, digest)
    else:
        print("Offline preview. No files written and no network calls.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"Release stopped. Check local and remote state before retrying. {error}")
