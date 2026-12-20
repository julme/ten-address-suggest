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
from unittest.mock import call, patch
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
        self.icon_dir = self.source / ".wordpress-org"
        self.icon_dir.mkdir()
        self.icons = {}
        for name in ("icon-128x128.png", "icon-256x256.png"):
            self.icons[name] = (package.ROOT / ".wordpress-org" / name).read_bytes()
            (self.icon_dir / name).write_bytes(self.icons[name])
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
        expected = {f"languages/{wp.SLUG}-{locale}.{ext}"
                    for locale in package.LOCALES for ext in ("mo", "po")}
        self.assertEqual(len(expected), 52)
        self.assertEqual(set(github) - set(directory), expected | {f"languages/{wp.SLUG}.pot"})
        self.assertFalse(any(name.startswith("docs/") for name in github))
        self.assertFalse(any(name.startswith("languages/") for name in directory))
        for files in (github, directory):
            self.assertFalse(any(name.startswith(".wordpress-org/") or name.endswith(".png") for name in files))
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

    def test_only_matching_release_icons_are_accepted(self):
        (self.icon_dir / "banner.png").write_bytes(b"unmanaged")
        self.build()
        self.assertEqual(wp.release_icons(os.environ), self.icons)
        small = self.icon_dir / "icon-128x128.png"
        data = self.icons[small.name]
        for content, reason in (
            (self.icons["icon-256x256.png"], "128x128 PNG"),
            (data[:-12], "128x128 PNG"),
            (b"x" * 1_000_001, "oversized"),
            (data[:40] + b"changed" + data[47:], "differs from the release commit"),
        ):
            small.write_bytes(content)
            with self.subTest(reason=reason), self.assertRaisesRegex(SystemExit, reason):
                wp.release_icons(os.environ)
        small.unlink()
        with self.assertRaisesRegex(SystemExit, "Missing"):
            wp.release_icons(os.environ)
        small.symlink_to("icon-256x256.png")
        with self.assertRaisesRegex(SystemExit, "unsafe"):
            wp.release_icons(os.environ)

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
            (root / "assets/icon-128x128.png").write_bytes(b"previous icon")
            (root / "tags/1.2.2").mkdir(parents=True)
            (root / "tags/1.2.2/old").write_bytes(b"keep old release")
            (root / "trunk").mkdir()
            (root / "trunk/stale").write_bytes(b"obsolete")
        elif command == "mkdir":
            (root / args[0]).mkdir()
        elif command == "delete":
            (root / args[0].removesuffix("@")).unlink()
        elif command == "copy":
            shutil.copytree(root / args[0], root / args[1])
        elif command not in ("update", "add", "propset"):
            raise AssertionError(f"Unexpected SVN command {command}")

    def commit_with_credentials(self, files):
        with patch.dict(os.environ, SVN_USERNAME="julme", SVN_PASSWORD="dummy-fixture"):
            wp.commit(self.root, VERSION, files, self.icons)

    def test_staged_trees_match_the_installer(self):
        self.build()
        files = wp.tested_files(self.candidate, wp.release_version(self.event), self.digest)
        with patch.object(wp, "svn", side_effect=self.fake_svn) as svn:
            wp.stage(self.root, VERSION, files, self.icons)
        svn.assert_any_call(self.root, "update", "--ignore-externals", "--set-depth", "immediates", "assets")
        adds = [c for c in svn.call_args_list if c.args[1] == "add" and c.args[-1] != "trunk"]
        self.assertEqual(adds, [
            call(self.root, "add", "--no-ignore", "--no-auto-props", "assets/icon-256x256.png"),
        ])
        for name in self.icons:
            svn.assert_any_call(self.root, "propset", "svn:mime-type", "image/png", f"assets/{name}")
        self.assertEqual(set(files), set(package.WORDPRESS_ORG_FILES))
        self.assertEqual(wp.tree(self.root / "trunk"), files)
        self.assertEqual(wp.tree(self.root / f"tags/{VERSION}"), files)
        self.assertEqual(wp.tree(self.root / "tags/1.2.2"), {"old": b"keep old release"})
        self.assertEqual(wp.tree(self.root / "assets"), {"banner.png": b"keep banner", **self.icons})

    def test_unchanged_icons_do_not_require_svn_add(self):
        assets = self.root / "assets"
        assets.mkdir(parents=True)
        for name, data in self.icons.items():
            (assets / name).write_bytes(data)
        with patch.object(wp, "svn", side_effect=self.fake_svn) as svn:
            wp.stage_icons(self.root, self.icons)
        self.assertEqual(wp.tree(assets), self.icons)
        self.assertFalse(any(c.args[1] in ("add", "delete", "mkdir") for c in svn.call_args_list))

    def test_existing_or_newer_tag_blocks_staging(self):
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            for value in ("1.2.2", "1.2.1"):
                with self.assertRaises(SystemExit):
                    wp.stage(self.temp / value, value, {}, self.icons)

    def test_first_release_with_empty_trunk_and_tags(self):
        def empty_repo(root, command, *args):
            if command == "checkout":
                (root / "trunk").mkdir()
                (root / "tags").mkdir()
            else:
                self.fake_svn(root, command, *args)

        self.build()
        files = wp.tested_files(self.candidate, VERSION, self.digest)
        with patch.object(wp, "svn", side_effect=empty_repo) as svn:
            wp.stage(self.root, VERSION, files, self.icons)
        svn.assert_any_call(self.root, "mkdir", "assets")
        self.assertEqual(wp.tree(self.root / "assets"), self.icons)
        for name in self.icons:
            svn.assert_any_call(self.root, "add", "--no-ignore", "--no-auto-props", f"assets/{name}")
        self.assertEqual(wp.tree(self.root / f"tags/{VERSION}"), files)
        replies = [wp.SVN_URL, "image/png", "image/png", "A       assets\n"]
        with patch.object(subprocess, "check_output", side_effect=replies), patch.object(wp, "svn") as svn:
            self.commit_with_credentials(files)
            svn.assert_called_once()
            self.assertEqual(svn.call_args.args[1:6], ("commit", "trunk", f"tags/{VERSION}", "assets", "-m"))

    def test_unsafe_asset_paths_are_rejected_before_writing(self):
        assets = self.root / "assets"
        self.root.mkdir()
        assets.symlink_to(self.icon_dir, target_is_directory=True)
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            with self.assertRaisesRegex(SystemExit, "Unsafe SVN assets"):
                wp.stage_icons(self.root, self.icons)
            assets.unlink()
            assets.mkdir()
            victim = assets / "banner.png"
            victim.write_bytes(b"keep banner")
            (assets / "icon-128x128.png").symlink_to(victim)
            with self.assertRaisesRegex(SystemExit, "Unsafe SVN icon"):
                wp.stage_icons(self.root, self.icons)
            self.assertEqual(victim.read_bytes(), b"keep banner")

    def test_icon_changes_block_commit(self):
        self.build()
        files = wp.tested_files(self.candidate, VERSION, self.digest)
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            wp.stage(self.root, VERSION, files, self.icons)
        icon = self.root / "assets/icon-256x256.png"
        with patch.object(wp, "svn") as svn:
            for content in (b"changed", None):
                if content is None:
                    icon.unlink()
                else:
                    icon.write_bytes(content)
                with self.subTest(content=content), self.assertRaisesRegex(SystemExit, "Staged SVN icon"):
                    self.commit_with_credentials(files)
            svn.assert_not_called()

    def test_wrong_mime_type_or_extra_files_in_new_assets_block_commit(self):
        self.build()
        files = wp.tested_files(self.candidate, VERSION, self.digest)
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            wp.stage(self.root, VERSION, files, self.icons)
        for replies, reason in (
            ([wp.SVN_URL, "application/octet-stream"], "MIME type"),
            ([wp.SVN_URL, "image/png", "image/png", "A       assets\n"], "Unexpected changes"),
        ):
            with patch.object(subprocess, "check_output", side_effect=replies), patch.object(wp, "svn") as svn:
                with self.subTest(reason=reason), self.assertRaisesRegex(SystemExit, reason):
                    self.commit_with_credentials(files)
                svn.assert_not_called()

    def test_changed_tree_or_wrong_destination_blocks_commit(self):
        files = {"name": b"expected"}
        with patch.object(wp, "svn", side_effect=self.fake_svn):
            wp.stage(self.root, VERSION, files, self.icons)
        with patch.object(subprocess, "run") as run, patch.object(subprocess, "check_output", return_value="other"):
            with self.assertRaises(SystemExit):
                wp.commit(self.root, VERSION, files, self.icons)
            with self.assertRaisesRegex(SystemExit, "Unexpected SVN repository"):
                self.commit_with_credentials(files)
            (self.root / "trunk/name").write_bytes(b"changed")
            with self.assertRaisesRegex(SystemExit, "trees differ"):
                self.commit_with_credentials(files)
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
            if args[:2] == ["git", "show"]:
                self.assertNotIn("SVN_PASSWORD", kwargs["env"])
                self.assertNotIn("SVN_USERNAME", kwargs["env"])
                self.assertTrue(args[2].startswith("HEAD:.wordpress-org/"))
                return self.icons[args[2].split("/")[-1]]
            if args[:2] == ["git", "ls-remote"]:
                return f"{sha}\trefs/tags/{TAG}\n"
            if args[:2] == ["gh", "api"]:
                return json.dumps(self.event["release"])
            if args[:2] == ["svn", "info"]:
                return wp.SVN_URL
            if args[:3] == ["svn", "propget", "svn:mime-type"]:
                self.assertIn(args[3], [f"assets/{name}" for name in self.icons])
                return "image/png\n"
            if args == ["svn", "status", "--depth", "empty", "assets"]:
                return ""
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
            self.assertEqual(argv[:argv.index("-m")], [
                "svn", "commit", "trunk", f"tags/{VERSION}", "assets/icon-128x128.png", "assets/icon-256x256.png",
            ])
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
