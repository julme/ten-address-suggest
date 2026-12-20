#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline tests. No real Git commits, tags, pushes, GitHub or WordPress requests."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import release as r
import package


SOURCE = r.ROOT
OLD = package.version(None)
NEXT = ".".join([*OLD.split(".")[:2], str(r.number(OLD)[2] + 1)])
NOTES = ["Keep the billing address editable.", "Improve address suggestions."]
SHA = "b" * 40


def artifacts(files, public=False):
    return [{"name": name, "digest": "sha256:" + r.sha256(data).hexdigest(),
             **({"size": len(data), "state": "uploaded"} if public else
                {"size_in_bytes": len(data), "expired": False})} for name, data in files.items()]


class OfflineTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.use = stack.enter_context
        self.temp = Path(self.use(tempfile.TemporaryDirectory())).resolve()
        self.use(contextlib.redirect_stdout(io.StringIO()))
        self.use(patch.object(r, "urlopen", side_effect=AssertionError("network not allowed")))
        self.use(patch.object(r, "api", side_effect=AssertionError("GitHub not allowed")))
        self.use(patch.object(r, "previous", return_value=OLD))
        original = r.command

        def offline(*args, **kwargs):
            if args[:2] == ("git", "show") and args[2].startswith(f"v{OLD}:"):
                return (SOURCE / args[2].split(":", 1)[1]).read_bytes()
            if args[:3] != ("git", "--no-optional-locks", "rev-parse"):
                self.assertIn(args[0], ("msgfmt", "msgcmp", "xgettext"))
            return original(*args, **kwargs)

        self.use(patch.object(r, "command", side_effect=offline))

    def plan(self):
        return r.prepare(NEXT, NOTES)

    def checkout(self, rel):
        # Only this disposable tree can be modified. The real checkout supplies fixtures.
        root = self.temp / "github" / r.SLUG
        root.mkdir(parents=True)
        for name in set(rel.files) | set(package.FILES):
            if (SOURCE / name).is_file():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SOURCE / name, root / name)
        for folder in ("dist", "docs/releases"):
            (root / folder).mkdir(parents=True)
        self.use(patch.object(r, "ROOT", root))
        self.use(patch.object(package, "ROOT", root))
        return root

    def test_translation_sources(self):
        self.assertEqual(len(set(package.LOCALES)), 26)
        directory = SOURCE / "docs" / "translations"
        template = directory / f"{r.SLUG}-stable-readme-fr_FR.po"
        for locale, po in zip(package.LOCALES, package.CATALOGS):
            with self.subTest(locale=locale):
                self.assertEqual(r.compile_catalog(r.read(po)), r.read(po[:-2] + "mo"))
                path = directory / f"{r.SLUG}-stable-readme-{locale}.po"
                r.command("msgcmp", "--no-fuzzy-matching", str(path), str(template))
                data = r.gettext.GNUTranslations(io.BytesIO(r.compile_catalog(path.read_bytes())))
                self.assertEqual(data.info()["language"], locale)
                self.assertEqual(data.gettext(r.SLUG), r.SLUG)

    def test_preview_has_no_side_effects(self):
        with patch.object(r, "publish") as publish, patch.object(r, "write_bundle") as save:
            r.main([NEXT, "--change", NOTES[0]])
            publish.assert_not_called()
            save.assert_not_called()

    def test_preview_matches_git_archive_without_a_commit(self):
        rel = self.plan()
        self.assertEqual(rel.translations, [])
        root = self.checkout(rel)
        for name, data in rel.files.items():
            (root / name).write_bytes(data)
        self.assertEqual(package.version(rel.tag), NEXT)
        self.assertIn(f"= {NEXT} =\n* {NOTES[0]}\n* {NOTES[1]}\n\n= {OLD} =", r.read("readme.txt").decode())
        self.assertIn(f"v{NEXT}.md#recreate-the-installer", r.read("README.md").decode())
        self.assertIn(f"tree/v{NEXT}", r.read("licenses/NOTICE.md").decode())
        for po in package.CATALOGS:
            self.assertIn(f"Project-Id-Version: {r.SLUG} {NEXT}".encode(), r.read(po))
            self.assertEqual(r.compile_catalog(r.read(po)), r.read(po[:-2] + "mo"))

        def scratch(*args):
            env = {"PATH": os.environ["PATH"], "TZ": "UTC", "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "HOME": str(self.temp), "TMPDIR": str(self.temp)}
            return subprocess.check_output(["git", *args], env=env, cwd=root)

        scratch("init", "--quiet")
        scratch("add", "--", *package.FILES)
        tree = scratch("write-tree").decode().strip()
        archive = scratch("archive", "-0", "--format=zip", "--mtime=2026-12-11T00:00:00Z",
                          f"--prefix={r.SLUG}/", tree, "--", *package.FILES)
        # Feed the exact Git tree to the normal packager instead of creating a HEAD commit.
        with patch.object(package.subprocess, "check_output", return_value=archive):
            r.same_installers(rel)
        for directory, files in ((False, rel.github), (True, rel.wordpress)):
            name = package.installer_name(NEXT, wordpress_org=directory)
            entries = package.verified_files(files[name], wordpress_org=directory)
            self.assertEqual(len(entries), 7 if directory else 60)
            self.assertEqual(any(n.startswith("languages/") for n in entries), not directory)
            self.assertIn(r.sha256(files[name]).hexdigest().encode(), rel.notes)

    def test_preview_output_and_overwrite_guard(self):
        path = self.temp / "review"
        args = [NEXT, "--change", NOTES[0], "--output", str(path)]
        r.main(args)
        self.assertEqual(len(list(path.iterdir())), 5)
        self.assertEqual(len(list(path.glob("*.zip"))), 2)
        with self.assertRaises(SystemExit):
            r.main(args)
        with self.assertRaises(SystemExit):
            r.main(args[:-1] + [str(SOURCE / "dist")])

    def test_version_and_change_validation(self):
        for version in (OLD, "0.0.0", "1.02.3", "1.1", "v2.0.0", "2.0.0-beta", "../1.0.1"):
            with self.subTest(version=version), self.assertRaises(SystemExit):
                r.prepare(version, NOTES)
        for changes in (None, [], [" "], ["First\n= fake ="]):
            with self.subTest(changes=changes), self.assertRaises(SystemExit):
                r.prepare(NEXT, changes)

    def test_modes_are_explicit(self):
        for flags in (["--pub"], ["--track"], ["--verify", "--change", "x"],
                      ["--output", str(self.temp), "--publish"], ["--resume", "--publish"]):
            with self.subTest(flags=flags), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                r.main([NEXT] + flags)

    def test_only_changed_translations_are_reported(self):
        po = r.read(r.PO)
        self.assertIn(b"Suggestions d", po)
        changed = po.replace(b"Suggestions d", b"Autres suggestions d", 1)
        changes = r.french_changes(OLD, r.compile_catalog(changed), r.read(r.PHP))
        self.assertEqual(len(changes), 1)
        self.assertIn("Autres suggestions", changes[0])

    def test_unsafe_path_and_conflicting_archive(self):
        dest = self.temp / "link"
        dest.symlink_to(self.temp)
        with self.assertRaises(SystemExit):
            r.write_bundle(dest, {"result": b"test"})
        r.write_bundle(self.temp, {"record": b"previous"})
        with self.assertRaises(SystemExit):
            r.write_bundle(self.temp, {"new": b"x", "record": b"changed"})
        self.assertFalse((self.temp / "new").exists())

    def test_dirty_checkout_stops_before_remote_access(self):
        with patch.object(r, "git", side_effect=["main", " M includes/places.php"]):
            with self.assertRaisesRegex(SystemExit, "unrelated"):
                r.main([NEXT, "--publish", "--change", "Example"])

    def test_wrong_branch_or_remote(self):
        for values in (["dev"], ["main", "", "unexpected"], ["main", "", r.WEB + ".git", "wrong"]):
            with patch.object(r, "git", side_effect=values), self.assertRaises(SystemExit):
                r.check_checkout()

    def test_protection_check_is_read_only(self):
        reviewer = {"type": "User", "reviewer": {"login": "julme"}}
        rules = {"protection_rules": [{"type": "required_reviewers", "reviewers": [reviewer]}],
                 "deployment_branch_policy": {"custom_branch_policies": True}}
        policies = {"total_count": 1, "branch_policies": [{"type": "tag", "name": "v*.*.*"}]}
        with patch.object(r, "command", return_value=b'{"login":"julme"}') as cmd:
            with patch.object(r, "api", side_effect=[rules, policies]):
                r.check_protection()
            self.assertEqual(cmd.call_args.args, ("gh", "api", "--method", "GET", "user"))
            for key, bad in (("protection_rules", []),
                             ("deployment_branch_policy", {"custom_branch_policies": False})):
                with patch.object(r, "api", side_effect=[{**rules, key: bad}, policies]), self.assertRaises(SystemExit):
                    r.check_protection()

    def test_new_release_rejects_existing_tag(self):
        rel = self.plan()
        server = {"refs/heads/main": rel.base, "refs/tags/" + rel.tag: SHA}
        with patch.object(r, "check_checkout"), patch.object(r, "check_protection"), \
                patch.object(r, "refs", return_value=server), patch.object(r, "git", side_effect=[rel.base, "", ""]), \
                self.assertRaisesRegex(SystemExit, "tag already exists"):
            r.preflight(rel, False)

    def test_moved_tag(self):
        rel = self.plan()
        server = {"refs/heads/main": SHA, f"refs/tags/{rel.tag}": SHA, f"refs/tags/{rel.tag}^{{}}": rel.base}
        with patch.object(r, "check_checkout"), patch.object(r, "git", return_value=SHA), \
                patch.object(r, "refs", return_value=server), self.assertRaisesRegex(SystemExit, "moved"):
            r.require_target(rel, SHA, True)

    def test_rejects_wrong_artifact(self):
        rel = self.plan()
        items = artifacts(rel.wordpress)
        for invalid in (items[:1], items + items, artifacts(rel.github)):
            with self.assertRaises(SystemExit):
                r.check_digests(invalid, rel.wordpress)
        for key, value in (("expired", True), ("digest", "sha256:wrong"), ("size_in_bytes", 0)):
            with self.assertRaises(SystemExit):
                r.check_digests([{**items[0], key: value}, items[1]], rel.wordpress)

    def deployment(self, rel, *, reviewer="julme", skipped=None, fail=False, wrong_sha=False):
        states = iter(["waiting", "completed"])
        result = {"head_branch": rel.tag, "event": "release", "path": ".github/workflows/wordpress-org.yml",
                  "head_sha": rel.base if wrong_sha else SHA, "id": 42}
        answers = {
            "actions/runs/42/pending_deployments": [
                {"environment": {"name": r.ENVIRONMENT}, "reviewers": [{"reviewer": {"login": "julme"}}]}],
            "actions/runs/42/artifacts": {"artifacts": artifacts(rel.wordpress)},
            "actions/runs/42/jobs": {"jobs": [{"name": name, "conclusion": "skipped" if name == skipped else "success"}
                                             for name in ("deploy", "directory")]},
            "actions/runs/42/approvals": [{"state": "approved", "user": {"login": reviewer},
                                           "environments": [{"name": r.ENVIRONMENT}]}],
        }

        def answer(path):
            if path.startswith("actions/workflows/wordpress-org.yml/runs?"):
                return {"workflow_runs": [result, {**result, "id": 99, "head_branch": "main"}]}
            if path == "actions/runs/42":
                return {**result, "status": next(states), "conclusion": "failure" if fail else "success"}
            return answers[path]

        with patch.object(r, "api", side_effect=answer), patch.object(r, "require_target"), \
                patch.object(r.time, "sleep") as pause:
            link = r.wait_ci(rel, SHA, rel.tag, deploy=True)
            pause.assert_called_once()
            return link

    def test_waits_for_julme_without_granting_review(self):
        rel = self.plan()
        self.assertEqual(self.deployment(rel), r.WEB + "/actions/runs/42")
        for options in ({"reviewer": "somebody"}, {"skipped": "deploy"}, {"skipped": "directory"},
                        {"fail": True}, {"wrong_sha": True}):
            with self.subTest(options=options), self.assertRaises(SystemExit):
                self.deployment(rel, **options)

    def test_missing_run_times_out(self):
        rel = self.plan()
        with patch.object(r, "api", return_value={"workflow_runs": []}), patch.object(r.time, "sleep"), \
                patch.object(r.time, "monotonic", side_effect=[0, 1, r.TIMEOUT + 1]), self.assertRaises(SystemExit):
            r.wait_ci(rel, SHA, "main")

    def test_publish_in_order_with_isolated_files_and_fake_git(self):
        rel = self.plan()
        root = self.checkout(rel)
        events = []
        server = {"refs/heads/main": rel.base}
        head = rel.base

        def git(*args):
            nonlocal head
            if args[0] == "rev-parse":
                return rel.base if args[1] == "HEAD^" else head
            if args[0] == "commit":
                self.assertIn("--only", args)
                self.assertEqual(set(args[args.index("--") + 1:]), set(rel.files))
                head = SHA
                events.append("commit")
            elif args[:2] == ("tag", "-a"):
                self.assertEqual(args[2:4], (rel.tag, SHA))
                events.append("tag")
            elif "push" in args:
                self.assertIn("--no-follow-tags", args)
                self.assertNotIn("--force", args)
                ref = args[-1].split(":")[1]
                events.append("push " + ref)
                server[ref] = SHA
            else:
                self.assertIn(args[0], ("tag", "add", "diff"))
            return ""

        def publish(*args, **kwargs):
            self.assertEqual(args[:4], ("gh", "release", "create", rel.tag))
            self.assertIn("--verify-tag", args)
            self.assertIn("--latest", args)
            self.assertIn(NOTES[0].encode(), kwargs["data"])
            self.assertTrue(all("dist/" + name in args for name in rel.github))
            self.assertFalse(any("wordpress-org.zip" in a for a in args))
            events.append("release")

        with patch.object(r, "preflight", return_value=(False, False)), patch.object(r, "check_protection"), \
                patch.object(r, "ensure_new_svn_tag"), patch.object(r, "check_checkout"), \
                patch.object(r, "command", side_effect=publish), patch.object(r, "same_installers"), \
                patch.object(r, "api", side_effect=[[], {"workflow_runs": []}]), patch.object(r, "refs", return_value=server), \
                patch.object(r, "git", side_effect=git), \
                patch.object(r, "wait_ci", side_effect=lambda _, sha, ref: events.append("CI " + ref)):
            self.assertEqual(r.publish(rel, False), SHA)
        self.assertEqual(events, ["commit", "push refs/heads/main", "CI main", "tag",
                                  "push refs/tags/" + rel.tag, "CI " + rel.tag, "release"])
        self.assertEqual((root / "readme.txt").read_bytes(), rel.files["readme.txt"])

    def test_failed_checks_stop_before_tag_or_release(self):
        rel = self.plan()
        with patch.object(r, "preflight", return_value=(False, False)), patch.object(r, "check_checkout"), \
                patch.object(r, "commit_release", return_value=SHA), patch.object(r, "same_installers"), \
                patch.object(r, "refs", return_value={"refs/heads/main": SHA}), \
                patch.object(r, "git", return_value=SHA) as git, patch.object(r, "wait_ci", side_effect=SystemExit), \
                self.assertRaises(SystemExit):
            r.publish(rel, False)
        self.assertTrue(all(c.args == ("rev-parse", "HEAD") for c in git.call_args_list))

    def test_resume_never_republishes_existing_release(self):
        rel = self.plan()
        server = {"refs/heads/main": rel.base, "refs/tags/" + rel.tag: rel.base}
        with patch.object(r, "preflight", return_value=(True, True)), patch.object(r, "check_checkout"), \
                patch.object(r, "same_installers"), patch.object(r, "refs", return_value=server), \
                patch.object(r, "api", return_value=[{"tag_name": rel.tag}]), patch.object(r, "wait_ci"), \
                patch.object(r, "git", return_value=rel.base) as git, patch.object(r, "command") as cmd:
            self.assertEqual(r.publish(rel, True), rel.base)
            cmd.assert_not_called()
            self.assertTrue(all(c.args == ("rev-parse", "HEAD") for c in git.call_args_list))

    def test_verify_mode_does_not_publish_or_record_by_default(self):
        rel = self.plan()
        with patch.object(r, "prepare", return_value=rel), patch.object(r, "publish") as publish, \
                patch.object(r, "verify", return_value=("link", "hash")) as verify, patch.object(r, "track") as save:
            r.main([NEXT, "--verify"])
            verify.assert_called_once_with(rel, rel.base)
            publish.assert_not_called()
            save.assert_not_called()

    def test_stable_release_requires_latest_non_draft_assets(self):
        rel = self.plan()
        item = {"tag_name": rel.tag, "id": 8, "prerelease": False, "draft": False,
                "assets": artifacts(rel.github, public=True)}
        with patch.object(r, "api", side_effect=[item, item]):
            r.stable_release(rel)
        for changed in ({"prerelease": True}, {"draft": True}, {"id": 9}, {"assets": []}):
            with patch.object(r, "api", side_effect=[{**item, **changed}, item]), self.assertRaises(SystemExit):
                r.stable_release(rel)

    def test_missing_approval_and_wrong_account_block_publication(self):
        with patch.object(r, "command", return_value=b'{"login":"someone"}'), self.assertRaises(SystemExit):
            r.check_protection()
        with patch.object(r, "command", return_value=b'{"login":"julme"}'), \
                patch.object(r, "api", return_value={"protection_rules": [
                    {"type": "required_reviewers", "prevent_self_review": True,
                     "reviewers": [{"type": "User", "reviewer": {"login": "julme"}}]}]}), \
                self.assertRaises(SystemExit):
            r.check_protection()

    def test_svn_refuses_rollbacks_and_unknown_listings(self):
        rel = self.plan()
        template = '<title>Revision 12: /ten-address-suggest/tags</title><a href="../"></a><a href="{}/">'
        with patch.object(r, "download", return_value=template.format(OLD).encode()):
            r.ensure_new_svn_tag(rel)
        for blocked in (template.format(NEXT), template.format("999.0"), "Unrelated page"):
            with patch.object(r, "download", return_value=blocked.encode()), self.assertRaises(SystemExit):
                r.ensure_new_svn_tag(rel)

    def test_only_transient_public_reads_are_retried(self):
        link = "https://wordpress.org/plugins/ten-address-suggest/"
        reply = io.BytesIO(b"ready")
        reply.geturl = lambda: link
        temporarily_missing = r.HTTPError(link, 404, "Pending", {}, io.BytesIO())
        with patch.object(r.time, "sleep") as pause, \
                patch.object(r, "urlopen", side_effect=[temporarily_missing, reply]):
            self.assertEqual(r.download(link), b"ready")
            pause.assert_called_once_with(10)
        with patch.object(r.time, "sleep") as pause, \
                patch.object(r, "urlopen", side_effect=r.HTTPError(link, 403, "Denied", {}, io.BytesIO())), \
                self.assertRaises(r.HTTPError):
            r.download(link)
        pause.assert_not_called()

    def test_public_wordpress_zip_and_icons(self):
        rel = self.plan()
        root = self.checkout(rel)
        for name, value in rel.files.items():
            (root / name).write_bytes(value)
        downloads = {f"{r.WEB}/releases/download/{rel.tag}/{name}": val for name, val in rel.github.items()}
        archive = next(iter(rel.wordpress.values()))
        entries = package.verified_files(archive, wordpress_org=True)
        for folder in ("trunk", "tags/" + NEXT):
            downloads.update({f"{r.wp.SVN_URL}/{folder}/{n}": v for n, v in entries.items()})
        icons = {}
        urls = {}
        for scale, size in (("1x", 128), ("2x", 256)):
            name = f"icon-{size}x{size}.png"
            urls[scale] = f"https://ps.w.org/{r.SLUG}/assets/{name}?rev=123"
            icons[name] = (SOURCE / ".wordpress-org" / name).read_bytes()
            downloads[urls[scale]] = downloads[f"{r.wp.SVN_URL}/assets/{name}"] = icons[name]
        wpzip = f"https://downloads.wordpress.org/plugin/{r.SLUG}.{NEXT}.zip"
        public = io.BytesIO()
        with ZipFile(public, "w", ZIP_DEFLATED) as z:
            for name, val in entries.items():
                z.writestr(r.SLUG + "/" + name, val)
        downloads[wpzip] = downloads[f"https://downloads.wordpress.org/plugin/{r.SLUG}.zip"] = public.getvalue()
        downloads[r.wp.INFO_URL + "&request%5Bfields%5D%5Bicons%5D=1"] = json.dumps({
            "version": NEXT, "slug": r.SLUG, "icons": urls, "download_link": wpzip}).encode()
        for domain in ("wordpress.org", "fr.wordpress.org"):
            downloads[f"https://{domain}/plugins/{r.SLUG}/"] = wpzip.encode()
        with patch.object(r, "download", side_effect=downloads.__getitem__), \
                patch.object(r.wp, "release_icons", return_value=icons):
            self.assertEqual(r.public_files(rel), r.sha256(public.getvalue()).hexdigest())
            self.assertNotEqual(public.getvalue(), archive)
            with patch.dict(downloads, {wpzip: next(iter(rel.github.values()))}), self.assertRaises(SystemExit):
                r.public_files(rel)
            with patch.dict(downloads, {urls["1x"]: b"wrong"}), self.assertRaises(SystemExit):
                r.public_files(rel)

    def test_tracking_after_success_only_and_idempotent(self):
        rel = self.plan()
        self.checkout(rel)
        for name in ("MEMORY.MD", "TODO.md"):
            (self.temp / name).write_text("History\n")
        with patch.object(r, "prepare", return_value=rel), patch.object(r, "verify", side_effect=SystemExit), \
                patch.object(r, "track") as record, self.assertRaises(SystemExit):
            r.main([NEXT, "--verify", "--track"])
        record.assert_not_called()
        for _ in range(2):
            r.track(rel, SHA, "https://example.test/ci", "a" * 64)
        for name in ("MEMORY.MD", "TODO.md"):
            contents = (self.temp / name).read_text()
            self.assertTrue(contents.startswith("History\n"))
            self.assertEqual(contents.count("<!-- verified"), 1)
        self.assertEqual(len(list((self.temp / "wordpress-org" / NEXT).iterdir())), 3)


if __name__ == "__main__":
    unittest.main()
