#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline release rehearsal with a temporary checkout and simulated external services."""

import contextlib
from hashlib import sha256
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
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import package
import wordpress_org as wp


VERSION = "1.2.3"
TAG = f"v{VERSION}"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "wordpress-org"
        self.source = self.temp / "source"
        self.candidate = self.temp / "candidate"
        self.zip = self.candidate / f"{wp.SLUG}-{VERSION}-wordpress-org.zip"
        self.checksum = self.zip.with_suffix(".zip.sha256")
        self.event = {"action": "published", "release": {
            "id": 123, "tag_name": TAG, "draft": False, "prerelease": False,
        }}
        env = patch.dict(os.environ, {
            "PATH": os.environ["PATH"], "TMPDIR": str(self.temp), "GITHUB_EVENT_NAME": "release",
            "GITHUB_REPOSITORY": wp.REPO, "GITHUB_REF": f"refs/tags/{TAG}",
            "GITHUB_SHA": "a" * 40, "RUNNER_TEMP": str(self.temp),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for name in package.FILES:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(package.ROOT / name, path)
        self.php = self.source / f"{wp.SLUG}.php"
        self.readme = self.source / "readme.txt"
        old = package.version(None)
        for path in (self.php, self.readme, self.source / "licenses/NOTICE.md"):
            path.write_text(path.read_text().replace(old, VERSION))
        source = patch.object(package, "ROOT", self.source)
        source.start()
        self.addCleanup(source.stop)

    def build(self):
        # Exercise the real Git archive format on an isolated synthetic release.
        for args in (["init", "-q"], ["add", "."], [
            "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
            "commit", "-qm", "Synthetic stable release",
        ]):
            subprocess.run(["git", *args], cwd=self.source, check=True)
        self.package_installer("--wordpress-org")
        self.digest = sha256(self.zip.read_bytes()).hexdigest()

    def package_installer(self, *args):
        with patch.object(sys, "argv", ["package.py", str(self.candidate), "--tag", TAG, *args]):
            with contextlib.redirect_stdout(io.StringIO()):
                package.main()

    def test_distribution_contents(self):
        self.build()
        self.package_installer()
        github_zip = self.candidate / f"{wp.SLUG}-{VERSION}.zip"
        github_bytes = github_zip.read_bytes()
        github = package.verified_files(github_bytes)
        directory = wp.tested_files(self.candidate, VERSION, self.digest)
        self.assertEqual(github_zip.with_suffix(".zip.sha256").read_text(),
                         f"{sha256(github_bytes).hexdigest()}  {github_zip.name}\n")
        self.assertEqual(set(github) - set(directory), {
            f"languages/{wp.SLUG}-fr_FR.mo", f"languages/{wp.SLUG}-fr_FR.po", f"languages/{wp.SLUG}.pot",
        })
        self.assertFalse(any(name.startswith("languages/") for name in directory))
        self.assertEqual({name for name in directory if directory[name] != github[name]},
                         {self.php.name, "readme.txt", "licenses/NOTICE.md"})
        self.assertIn(b"Domain Path: /languages", github[self.php.name])
        self.assertIn(b"set_custom_path", github[self.php.name])
        self.assertIn(b"Text Domain: ten-address-suggest", directory[self.php.name])
        self.assertNotIn(b"/languages", directory[self.php.name])
        self.assertNotIn(b"set_custom_path", directory[self.php.name])
        self.assertIn(b"language packs", directory["readme.txt"])
        self.assertIn(b"language packs", directory["licenses/NOTICE.md"])
        self.assertEqual(self.zip.read_bytes(), package.build(wordpress_org=True))
        self.assertEqual(github, {name: (self.source / name).read_bytes() for name in package.FILES})

    def test_github_installer_cannot_be_deployed_even_if_renamed(self):
        self.build()
        github = package.build()
        self.zip.write_bytes(github)
        digest = sha256(github).hexdigest()
        self.checksum.write_text(f"{digest}  {self.zip.name}\n")
        with self.assertRaises(SystemExit):
            wp.tested_files(self.candidate, VERSION, digest)

    def test_changed_translation_loader_requires_review(self):
        self.php.write_text(self.php.read_text().replace("set_custom_path", "different_loader"))
        with self.assertRaisesRegex(SystemExit, "translation edits"):
            self.build()
        self.assertFalse(self.zip.exists())

    def test_release_gate(self):
        self.assertEqual(wp.release_version(self.event), VERSION)
        for change in ({"draft": True}, {"prerelease": True}, {"tag_name": "v0.1.0"},
                       {"tag_name": "v1.2.3-rc.1"}, {"tag_name": "1.2.3"},
                       {"tag_name": "v01.2.3"}, {"tag_name": "v1.2.4"}):
            release = {**self.event["release"], **change}
            with self.subTest(change=change), patch.dict(os.environ, GITHUB_REF="refs/tags/" + release["tag_name"]):
                with self.assertRaises(SystemExit):
                    wp.release_version({**self.event, "release": release})
        for name in ("push", "pull_request", "schedule", "workflow_dispatch"):
            with patch.dict(os.environ, GITHUB_EVENT_NAME=name), self.assertRaises(SystemExit):
                wp.release_version(self.event)
        with self.assertRaises(SystemExit):
            wp.release_version({**self.event, "action": "edited"})

    def test_versions_must_agree(self):
        for path, key in ((self.php, "Version: "), (self.php, "const VERSION = '"),
                          (self.readme, "Stable tag: ")):
            text = path.read_text()
            path.write_text(text.replace(key + VERSION, key + "1.2.4"))
            with self.subTest(key=key), self.assertRaises(SystemExit):
                wp.release_version(self.event)
            path.write_text(text)

    def test_release_rechecked_before_commit(self):
        live = self.event["release"]
        refs = f"{'b'*40}\trefs/tags/{TAG}\n{'a'*40}\trefs/tags/{TAG}^{{}}\n"
        with patch.object(subprocess, "check_output", side_effect=[json.dumps(live), refs]):
            wp.recheck(self.event)
        with patch.object(subprocess, "check_output", return_value=json.dumps({**live, "draft": True})):
            with self.assertRaises(SystemExit):
                wp.recheck(self.event)
        with patch.object(subprocess, "check_output", side_effect=[json.dumps(live), refs.splitlines()[0]]):
            with self.assertRaises(SystemExit):
                wp.recheck(self.event)

    def test_altered_archive_and_checksum(self):
        self.build()
        original = self.zip.read_bytes()
        self.zip.write_bytes(original + b"changed")
        with self.assertRaises(SystemExit):
            wp.tested_files(self.candidate, VERSION, self.digest)
        self.zip.write_bytes(original)
        self.checksum.write_text(f"{self.digest}  other.zip\n")
        with self.assertRaises(SystemExit):
            wp.tested_files(self.candidate, VERSION, self.digest)
        # Even with a new matching checksum, reject unexpected files and changed code.
        for path in ("../escape", f"{wp.SLUG}/includes/places.php", f"{wp.SLUG}/{self.php.name}",
                     f"{wp.SLUG}/languages/", f"{wp.SLUG}/languages/{wp.SLUG}-fr_FR.mo"):
            with ZipFile(io.BytesIO(original)) as src, ZipFile(self.zip, "w") as dst:
                for item in src.infolist():
                    if item.filename != path:
                        dst.writestr(item, src.read(item))
                dst.writestr(path, b"unexpected")
            digest = sha256(self.zip.read_bytes()).hexdigest()
            self.checksum.write_text(f"{digest}  {self.zip.name}\n")
            with self.assertRaises(SystemExit):
                wp.tested_files(self.candidate, VERSION, digest)

    @staticmethod
    def fake_svn(root, command, *args):
        if command == "checkout":
            (root / "assets").mkdir()
            (root / "assets/banner.png").write_bytes(b"keep banner")
            (root / "tags/1.2.2").mkdir(parents=True)
            (root / "tags/1.2.2/old").write_bytes(b"keep old release")
            (root / "trunk").mkdir()
            (root / "trunk/stale").write_bytes(b"obsolete")
        elif command == "delete":
            (root / args[0].removesuffix("@")).unlink()
        elif command == "copy":
            shutil.copytree(root / args[0], root / args[1])
        elif command not in ("update", "add"):
            raise AssertionError(f"Unexpected SVN command {command}")

    def test_staged_trees_match_the_installer(self):
        self.build()
        files = wp.tested_files(self.candidate, wp.release_version(self.event), self.digest)
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            wp.stage(self.root, VERSION, files)
        self.assertEqual(set(files), set(package.WORDPRESS_ORG_FILES))
        self.assertEqual(wp.tree(self.root / "trunk"), files)
        self.assertEqual(wp.tree(self.root / f"tags/{VERSION}"), files)
        self.assertEqual(wp.tree(self.root / "tags/1.2.2"), {"old": b"keep old release"})
        self.assertEqual(wp.tree(self.root / "assets"), {"banner.png": b"keep banner"})

    def test_existing_or_newer_tag_blocks_staging(self):
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            for value in ("1.2.2", "1.2.1"):
                with self.assertRaises(SystemExit):
                    wp.stage(self.temp / value, value, {})

    def test_first_release_with_empty_trunk_and_tags(self):
        def empty_repo(root, command, *args):
            if command == "checkout":
                (root / "trunk").mkdir()
                (root / "tags").mkdir()
            else:
                self.fake_svn(root, command, *args)

        self.build()
        files = wp.tested_files(self.candidate, VERSION, self.digest)
        with patch.object(wp, "svn", side_effect=empty_repo):
            wp.stage(self.root, VERSION, files)
        self.assertEqual(wp.tree(self.root / f"tags/{VERSION}"), files)

    def test_changed_tree_or_wrong_destination_blocks_commit(self):
        files = {"name": b"expected"}
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            wp.stage(self.root, VERSION, files)
        with patch.object(subprocess, "run") as run, patch.object(subprocess, "check_output", return_value="other"):
            with self.assertRaises(SystemExit):
                wp.commit(self.root, VERSION, files)
            with patch.dict(os.environ, SVN_USERNAME="julme", SVN_PASSWORD="dummy-fixture"):
                with self.assertRaisesRegex(SystemExit, "Unexpected SVN repository"):
                    wp.commit(self.root, VERSION, files)
            (self.root / "trunk/name").write_bytes(b"changed")
            with patch.dict(os.environ, SVN_USERNAME="julme", SVN_PASSWORD="dummy-fixture"):
                with self.assertRaisesRegex(SystemExit, "trees differ"):
                    wp.commit(self.root, VERSION, files)
            run.assert_not_called()

    def test_release_commands_and_password_on_stdin(self):
        self.build()
        event = self.temp / "event.json"
        event.write_text(json.dumps(self.event))
        os.environ.update(GITHUB_EVENT_PATH=str(event), TESTED_SHA256=self.digest)
        sha = os.environ["GITHUB_SHA"]

        def response(args, **kwargs):
            if args[:2] == ["git", "rev-parse"]:
                self.assertNotIn("SVN_PASSWORD", kwargs["env"])
                return sha
            if args[:2] == ["git", "ls-remote"]:
                return f"{sha}\trefs/tags/{TAG}\n"
            if args[:2] == ["gh", "api"]:
                return json.dumps(self.event["release"])
            if args[:2] == ["svn", "info"]:
                return wp.SVN_URL
            raise AssertionError(f"Unexpected command {args[0]}")

        def command(name):
            with patch.object(sys, "argv", ["wordpress_org.py", name]), contextlib.redirect_stdout(io.StringIO()):
                wp.main()

        with patch.object(subprocess, "check_output", side_effect=response), patch.object(subprocess, "run") as run:
            command("check")
            with patch.object(wp, "svn", side_effect=self.fake_svn):
                command("stage")
            command("recheck")
            with patch.dict(os.environ, SVN_USERNAME="julme", SVN_PASSWORD="dummy-fixture"):
                command("commit")
                self.assertNotIn("SVN_PASSWORD", os.environ)
            with patch.object(wp, "directory_info", return_value={"slug": wp.SLUG, "version": VERSION}):
                command("verify")
            run.assert_called_once()
            argv = run.call_args.args[0]
            self.assertEqual(argv[:4], ["svn", "commit", "trunk", f"tags/{VERSION}"])
            self.assertIn("--password-from-stdin", argv)
            self.assertIn("--no-auth-cache", argv)
            self.assertNotIn("dummy-fixture", argv)
            self.assertEqual(run.call_args.kwargs["input"], "dummy-fixture\n")

    def test_directory_lag_and_timeout(self):
        result = {"slug": wp.SLUG, "version": VERSION}
        replies = [OSError(), {**result, "version": "1.2.2"}, {**result, "slug": "other"}, result]
        with patch.object(wp.time, "sleep") as pause, contextlib.redirect_stdout(io.StringIO()):
            with patch.object(wp, "directory_info", side_effect=replies):
                wp.verify(VERSION)
            self.assertEqual(pause.call_count, 3)
            with patch.object(wp, "directory_info", return_value={}), self.assertRaises(SystemExit):
                wp.verify(VERSION)


if __name__ == "__main__":
    unittest.main()
