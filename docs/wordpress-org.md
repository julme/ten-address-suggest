# WordPress.org releases

The [deployment workflow](../.github/workflows/wordpress-org.yml) is included in this repository. WordPress.org approved the slug `ten-address-suggest` on 19 December 2026. Credential setup and publication are separate steps. Offline tests use temporary directories and simulated services.

## Routine updates

Use the [local release command](../tools/release.py) from the GitHub checkout. The command needs Python 3.9+, Git with `archive --mtime` and GNU gettext (`msgfmt`, `msgcmp` and `xgettext`). Publication and online verification also use the authenticated GitHub CLI. It does not install software or need local SVN credentials.

The examples use `1.0.1` for illustration. Supply the intended stable version and the approved public change description in English. Repeat `--change` for additional bullets. The same text appears in the plugin changelog and GitHub release notes.

### Preview offline

```sh
python3 -B tools/release.py 1.0.1 --change "Improve address entry during checkout."
```

The default mode prints both SHA-256 values, release paths and French strings to review. It builds in memory and leaves the checkout untouched. Add `--output ../review-1.0.1` to save two ZIPs, two checksums and draft notes in a **new folder outside Git**. Preview files are independent of publication. Editing them does not change a future release.

Start from the reviewed plugin sources committed locally on `main`, with the current version still in the files and the previous stable tag available locally. Keep the compatibility headers accurate. The tool checks the PHP translation calls against the POT and compares every plugin PO with the template. Update missing translations before packaging. It compares compiled strings and plugin metadata with the previous tag, ignoring version-only catalog changes. Review any listed changes on [Translate WordPress](https://translate.wordpress.org/projects/wp-plugins/ten-address-suggest/stable/fr/default/). The command does not submit translations, translate the directory readme, contact reviewers or run a live store.

### Publish with manual review

**The next command makes public changes.** Run it only for an authorized release from a clean `main` checkout. Review all commits ahead of `origin/main` because they will be pushed with the release commit. Use the existing HTTPS origin `https://github.com/julme/ten-address-suggest.git` and the `julme` GitHub account.

```sh
python3 -B tools/release.py 1.0.1 --change "Improve address entry during checkout." --publish --track
```

1. The command checks the repository, version, previous tag, SVN tags and GitHub environment policy. It updates the version, release links, changelog, catalog headers, compiled plugin catalogs, installation guide, notice and release notes. The GitHub installer and checksum go into `dist/`. It commits only these release paths and checks both packages against a fresh build of that commit.
2. It pushes `main` without force, waits for its checks, pushes the annotated tag and waits for tag checks. Both runs must match the release commit and the GitHub installer digests. It then publishes the stable GitHub release with the translated ZIP and checksum. GitHub starts the separate WordPress.org workflow.
3. **Manual step for `julme`.** The command prints a run link when it sees the pending deployment and verifies the WordPress.org installer digests. Open **Review deployments**, select **wordpress-org**, then **Approve and deploy**. The command can read reviews and cannot grant approval. Only the protected workflow writes to SVN.
4. The command waits for successful deployment and directory jobs, checks the approval record and verifies the public GitHub assets, both SVN trees, icons, directory API, English and French listings and both WordPress.org downloads. It compares the contents of the repackaged ZIP to the tested files.
5. The optional `--track` flag records success only after verification. In the maintainer layout `PROJECT/github/ten-address-suggest`, it saves the directory ZIP, checksum and report under `PROJECT/wordpress-org/X.Y.Z/` and appends one entry per release to `PROJECT/MEMORY.MD` and `PROJECT/TODO.md`. Existing different artifacts are never replaced. Omit the flag in a standalone checkout.

### Resume safely

| Situation | Action |
| --- | --- |
| Interrupted before a release commit | Inspect `git status` and the staged diff. Preserve unrelated work. Resolve partial edits before preparing again. |
| Interrupted after the command created its release commit, before publication | Inspect the local and remote refs and GitHub releases. With the same release commit at `HEAD`, use `python3 -B tools/release.py 1.0.1 --resume --track`. This can finish pushes and publication. It reuses matching tags and stops on conflicting state or a draft. |
| The stable GitHub release already exists | Keep the tagged checkout and run `python3 -B tools/release.py 1.0.1 --verify --track`. Omit `--track` for read-only inspection. No commit, push or release is created. This check needs the original workflow artifacts while GitHub retains them. |
| A workflow failed, timed out or needs review | Inspect the linked run. The command waits up to one hour per workflow. Stopping it leaves GitHub Actions running. After checking the failure, retry only the affected job if appropriate. Use `--verify` for a published release. Never repeat an SVN commit to refresh the directory. |

The script retries transient public HTTP reads. If the CDN or a listing is still out of date, let it refresh and use `--verify`. A GitHub draft, a mismatched artifact, a moved tag, a missing approval or a conflicting SVN version requires inspection. Neither the command nor its tests change environment protection rules.

## Build the two installers

Run each command from a checkout containing the updated workflow and packager. Each output directory gets one ZIP and its matching SHA-256 file.

```sh
python3 -B tools/package.py build/github
python3 -B tools/package.py build/wordpress-org --wordpress-org
```

- GitHub builds `ten-address-suggest-X.Y.Z.zip` with the 26 pairs of plugin PO and MO files, the POT template and the local language path.
- WordPress.org builds `ten-address-suggest-X.Y.Z-wordpress-org.zip` with the same text domain and seven files. It omits `languages/`, the `Domain Path` header and the WordPress 6.7 fallback for bundled catalogs. The readme and license notice describe language packs. If the expected translation-related passages change, review the edits in [the packager](../tools/package.py) before releasing.

Version `1.0.0` was the first [stable WordPress.org release](https://wordpress.org/plugins/ten-address-suggest/). Its [release notes](releases/v1.0.0.md) include the installer checksums and reproduction steps. The pre-release tag `v0.1.2` predates the split builds and icon deployment. The WordPress.org review covered the translation-free 0.1.2 archive (SHA-256 `517e7bba75bfd7005c4fc17ab95d3b6b5f3fd22875083304d9bc809a2670c48c`). Check the stable build separately before publication.

## Initial setup and acceptance

1. Complete checkout acceptance, update the tested WordPress and WooCommerce versions, validate the packaged `readme.txt` and run Plugin Check on the WordPress.org build.
2. Confirm the assigned slug is `ten-address-suggest`, the [SVN repository](https://plugins.svn.wordpress.org/ten-address-suggest/) has `trunk/` and `tags/`, and `julme` can commit there. Stop and review the configuration if the assigned slug differs.
3. Before enabling deployment, protect release tags and restrict the GitHub [deployment environment](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) named `wordpress-org` to trusted release tags. Review workflow and script changes before tagging. Store `SVN_USERNAME` (`julme`) and `SVN_PASSWORD` (a [dedicated SVN password](https://profiles.wordpress.org/me/profile/edit/group/3/?screen=svn-password)) **only in that environment**. The commit step passes the password over standard input with authentication caching disabled. The checkout tests and directory check receive neither secret.
4. Include the reviewed workflows, scripts and both [directory icons](#directory-icons) in the release commit. The deploy job provisions the Subversion client on the temporary Ubuntu runner if needed. No local SVN installation is required for the rehearsal.

## Release path

1. Set the plugin header version, PHP `VERSION` constant and readme `Stable tag` to the same numeric `X.Y.Z`. Commit the reviewed sources. Publish a stable GitHub release tagged `vX.Y.Z` on that commit. The workflow listens only for [release publication](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#release). Drafts, pre-releases, `v0.1.0`, tag pushes alone, pull requests, manual checks and upstream reviews cannot deploy.
2. [Check and package](../.github/workflows/checks.yml) receives `wordpress_org: true` from the release workflow and builds the WordPress.org ZIP from the release commit. All other callers default to the GitHub installer. The release workflow tests the WordPress.org artifact on the minimum and current WooCommerce configurations, each with and without WooPayments, in both checkout types. A failed check blocks deployment. The installer job returns the artifact ID and SHA-256 only after success. The deployment uses this run’s artifact, independent of any manually attached release files or earlier builds in `dist/`.
3. The [deployment script](../tools/wordpress_org.py) requires the WordPress.org filename and verifies the checksum and every file against the directory variant of the checked-out release. A renamed GitHub ZIP fails verification even if its checksum is updated. The script updates `trunk/`, copies that tree to `tags/X.Y.Z/` and compares both trees with the ZIP. It stages the two icons separately under `assets/`. Existing or newer numeric SVN tags block publication. Earlier tags stay intact. The plugin’s own `assets/provider.js` remains inside each release tree. [WordPress.org SVN layout](https://developer.wordpress.org/plugins/wordpress-org/how-to-use-subversion/)
4. Just before the single SVN commit, the workflow rechecks the GitHub release status, tag commit, archive checksum, both staged trees, icon contents, PNG MIME types and repository URL. If the commit fails with an uncertain result, check the SVN log and version tag before retrying. Never overwrite an existing version. Ship a correction under a higher version.

## Directory icons

The release check reads [icon-128x128.png](../.wordpress-org/icon-128x128.png) and [icon-256x256.png](../.wordpress-org/icon-256x256.png) from `.wordpress-org/` at the release commit. It checks the PNG headers, dimensions, end markers and 1 MB size limit. A missing file, a symlink or a mismatch with Git stops deployment. To change an icon, include its replacement in the next stable release commit.

The protected job stages both files with `svn:mime-type` set to `image/png`. An existing top-level `assets/` directory receives only those two paths. If the directory is missing, the job adds it and checks that it contains only the two icons. Banners, screenshots and other artwork are left alone. Neither installer includes directory icons.

After release, check the two files in [SVN assets](https://plugins.svn.wordpress.org/ten-address-suggest/assets/). The version check below does not verify the icon cache. [WordPress.org may cache the old artwork](https://developer.wordpress.org/plugins/wordpress-org/plugin-assets/#plugin-icons) after SVN has updated.

## Confirm directory availability

The separate `directory` job checks the [Plugin Directory API](https://developer.wordpress.org/reference/functions/plugins_api/) for the exact slug and version immediately and every two minutes for about 30 minutes. This checks which version the directory offers. WordPress.org builds its own ZIP from SVN.

An unconfirmed result after a successful SVN commit leaves the commit in place. If [release confirmation](https://developer.wordpress.org/plugins/wordpress-org/release-confirmation-emails/) applies, a committer must confirm through WordPress.org. Allow for the indexing queue and **rerun only the directory job**. WordPress.org recommends allowing at least six hours before contacting support. [Plugin Developer FAQ](https://developer.wordpress.org/plugins/wordpress-org/plugin-developer-faq/)

## Offline rehearsal

From the repository root with Python 3.9+ and Git supporting `archive --mtime`, run

```sh
python3 -B tests/test_wordpress_org.py -v
python3 -B tests/test_release.py -v
```

The [tests](../tests/test_wordpress_org.py) build a synthetic `v1.2.3` in a temporary Git repository. They exercise publication checks, ZIP tampering, empty and existing SVN trees, icon validation and replacement, preservation of other artwork, simulated commit arguments and delayed directory responses. They use no network, store or real credentials. The [local command tests](../tests/test_release.py) use a temporary Git tree without a commit to compare both preview installers with the normal packager. They simulate publication, manual review, public downloads, recovery and local tracking. A live run of the local command requires a separately approved release.
