#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Discover upstream releases, prepare review evidence and select checkout builds."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
# Reviewed commits, independent of the latest version detected or tested.
SOURCES = {
    "woocommerce": ("woocommerce/woocommerce", "2ddad8cfee8e1681b21bf5a29a799845696f4c85"),
    "woocommerce-payments": ("Automattic/woocommerce-payments", "3b719037759dd9a9b7f1797c12d51f469551c6d6"),
}
PROVIDERS = (
    "woocommerce_address_providers|woocommerce_payments|"
    "registerAddressAutocompleteProvider|AbstractAutomatticAddressProvider"
)


def api(endpoint, *options):
    return json.loads(subprocess.check_output(["gh", "api", endpoint, *options]))


def output(name, value):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"{name}={json.dumps(value, separators=(',', ':'))}", file=stream)


def release(slug, tag=None):
    repo, _ = SOURCES[slug]
    selector = f"tags/{tag}" if tag else "latest"
    data = api(f"repos/{repo}/releases/{selector}")
    version = data["tag_name"]
    if data["draft"] or data["prerelease"] or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"{repo} returned an unexpected stable release: {version}")
    if tag and tag != version:
        raise ValueError(f"Expected {repo} {tag}, got {version}")
    return data


def installer(slug, tag=None):
    data = release(slug, tag)
    for asset in data["assets"]:
        if asset["name"] == f"{slug}.zip":
            digest = asset.get("digest") or ""
            if re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                return data["tag_name"], digest.split(":")[1]
    raise ValueError(f"Missing {slug}.zip or SHA-256 for {data['tag_name']}")


def matrix(versions):
    wc = installer("woocommerce", versions.get("woocommerce"))
    payments = installer("woocommerce-payments", versions.get("woocommerce-payments"))
    rows = []
    for wp, (version, digest) in (("6.7.12", installer("woocommerce", "10.3.0")), ("latest", wc)):
        for pay_version, pay_digest in (("off", ""), payments):
            rows.append({
                "wp": wp, "wc": version, "wc_digest": digest,
                "payments": pay_version, "payments_digest": pay_digest,
            })
    return {"include": rows}


def issue_markers():
    # Include closed tickets. Search indexing can lag immediately after a rerun.
    repo = os.environ["GITHUB_REPOSITORY"]
    pages = api(
        f"repos/{repo}/issues?state=all&creator=github-actions%5Bbot%5D&per_page=100",
        "--paginate", "--slurp",
    )
    return {
        line for page in pages for issue in page if "pull_request" not in issue
        for line in (issue["body"] or "").splitlines() if line.startswith("<!-- upstream:")
    }


def marker(slug, version):
    return f"<!-- upstream:{slug}@{version} -->"


def compare(slug, version, directory):
    repo, base = SOURCES[slug]
    tag = f"refs/tags/{version}"
    path = directory / f"{slug}-{version}.txt"
    with TemporaryDirectory() as checkout, path.open("wb") as report:
        # Fetch the two trees, even if the studied commit is outside the release branch.
        git = ["git", "-C", checkout]
        subprocess.run([*git, "init", "--quiet", "--bare"], check=True)
        # A WooCommerce version jump can exceed Git's default rename search limit.
        subprocess.run([*git, "config", "diff.renameLimit", "0"], check=True)
        subprocess.run([
            *git, "fetch", "--quiet", "--depth=1", "--no-tags",
            f"https://github.com/{repo}.git", base, f"{tag}:{tag}",
        ], check=True)
        target = subprocess.check_output(
            [*git, "rev-parse", "--verify", f"{tag}^{{commit}}"], text=True
        ).strip()
        subprocess.run([
            "sh", ROOT / "tools/compare-upstream.sh", checkout, base, target,
        ], check=True, stdout=report)
        report.write(b"\nProvider references in the target tree\n")
        report.flush()
        search = subprocess.run([*git, "grep", "-n", "-I", "-E", PROVIDERS, target], stdout=report)
        if search.returncode == 1:
            report.write(b"No provider references found. Check for removed or renamed APIs.\n")
        elif search.returncode:
            search.check_returncode()

    changed = []
    with path.open(encoding="utf-8", errors="replace") as report:
        next(report)  # Comparison header from compare-upstream.sh.
        for line in report:
            if not line.strip():
                break
            changed.append(line.strip())
    focus = re.compile(r"address|autocomplete|checkout|class-wc-payments\.", re.I)
    relevant = [line for line in changed if focus.search(line)]
    relevant.sort(key=lambda line: not re.search(r"address|autocomplete|class-wc-payments\.", line, re.I))
    return {
        "slug": slug, "version": version, "target": target, "total": len(changed),
        "matches": len(relevant), "sample": [line[:180] for line in relevant[:12]],
    }


def watch(directory):
    known = issue_markers()
    versions = {slug: release(slug)["tag_name"] for slug in SOURCES}
    pending = []
    directory.mkdir(parents=True, exist_ok=True)
    for slug, version in versions.items():
        if marker(slug, version) in known:
            print(f"Already reported {slug} {version}")
            continue
        result = compare(slug, version, directory)
        if result["target"] != SOURCES[slug][1]:
            pending.append(result)
    output("versions", versions)
    output("pending", pending)


def notify(reviews):
    known = issue_markers()
    project = os.environ["GITHUB_REPOSITORY"]
    run = f"https://github.com/{project}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    for review in reviews:
        slug, version = review["slug"], review["version"]
        key = marker(slug, version)
        if key in known:
            continue
        repo, base = SOURCES[slug]
        target = review["target"]
        sample = "\n".join("    " + line for line in review["sample"])
        body = (
            f"{key}\n[Stable release](https://github.com/{repo}/releases/tag/{version}) · "
            f"[Review report and checkout tests]({run})\n\n"
            f"Compared `{base}` to `{target}` in `{repo}`. "
            f"{review['total']} paths changed. {review['matches']} match the address and checkout filters.\n\n"
            f"{sample}\n\n"
            f"Checkout CI result for the detected release pair is **{os.environ['CHECK_RESULT']}**. "
            "See the upstream-review artifact for the full rename-aware list, focused diff and target references.\n\n"
            "- [ ] Review registration, search, selection and fallback in both checkout types, including tests.\n"
            "- [ ] Record the impact and disposition of each relevant change before advancing the reviewed commit."
        )
        issue = api(f"repos/{project}/issues", "-f", f"title=Review {slug} {version}", "-f", f"body={body}")
        print(issue["html_url"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("watch").add_argument("directory", type=Path)
    commands.add_parser("matrix")
    commands.add_parser("notify")
    args = parser.parse_args()
    if args.command == "watch":
        watch(args.directory)
    elif args.command == "matrix":
        output("matrix", matrix(json.loads(os.environ.get("UPSTREAM_VERSIONS") or "{}")))
    else:
        notify(json.loads(os.environ["REVIEWS"]))
