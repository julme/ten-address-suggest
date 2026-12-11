# WordPress.org releases

The [deployment workflow](../.github/workflows/wordpress-org.yml) is included in this repository. WordPress.org submission and credential setup are pending. Its offline tests use temporary directories and simulated services. No SVN credentials are needed to run them.

## Before the first release

1. Complete checkout acceptance, update the tested WordPress and WooCommerce versions, validate `readme.txt` and run Plugin Check. Submit the reviewed installation ZIP for the [initial WordPress.org review](https://developer.wordpress.org/plugins/wordpress-org/planning-submitting-and-maintaining-plugins/). The workflow does not submit the plugin for review.
2. Wait for acceptance. Confirm the assigned slug is `ten-address-suggest`, the [SVN repository](https://plugins.svn.wordpress.org/ten-address-suggest/) has `trunk/` and `tags/`, and `julme` can commit there. Stop and review the configuration if the assigned slug differs.
3. Before enabling deployment, protect release tags and restrict the GitHub [deployment environment](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) named `wordpress-org` to trusted release tags. Review workflow and script changes before tagging. Store `SVN_USERNAME` (`julme`) and `SVN_PASSWORD` (a [dedicated SVN password](https://profiles.wordpress.org/me/profile/edit/group/3/?screen=svn-password)) **only in that environment**. The commit step passes the password over standard input with authentication caching disabled. The checkout tests and directory check receive neither secret.
4. Include the reviewed workflows and scripts in the release commit. The deploy job provisions the Subversion client on the temporary Ubuntu runner if needed. No local SVN installation is required for the rehearsal.

## Release path

1. Set the plugin header version, PHP `VERSION` constant and readme `Stable tag` to the same numeric `X.Y.Z`. Commit the reviewed sources. Publish a stable GitHub release tagged `vX.Y.Z` on that commit. The workflow listens only for [release publication](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#release). Drafts, pre-releases, `v0.1.0`, tag pushes alone, pull requests, manual checks and upstream reviews cannot deploy.
2. [Check and package](../.github/workflows/checks.yml) builds one ZIP from the release commit. It tests that artifact on the minimum and current WooCommerce configurations, each with and without WooPayments, in both checkout types. A failed check blocks deployment. The installer job returns the artifact ID and SHA-256 only after success. The deployment uses this run’s artifact, independent of any manually attached release files or earlier builds in `dist/`.
3. The [deployment script](../tools/wordpress_org.py) verifies the archive, checksum file and every distribution file against the checked-out release. It updates only the plugin files under `trunk/`, copies that tree to `tags/X.Y.Z/` and compares both trees with the ZIP. Existing or newer numeric SVN tags block publication. Earlier tags and the directory’s top-level `assets/` stay intact. The plugin’s own `assets/provider.js` remains inside each release tree. [WordPress.org SVN layout](https://developer.wordpress.org/plugins/wordpress-org/how-to-use-subversion/)
4. Just before the single SVN commit, the workflow rechecks the GitHub release status, tag commit, archive checksum, both staged trees and repository URL. If the commit fails with an uncertain result, check the SVN log and version tag before retrying. Never overwrite an existing version. Ship a correction under a higher version.

## Confirm directory availability

The separate `directory` job checks the [Plugin Directory API](https://developer.wordpress.org/reference/functions/plugins_api/) for the exact slug and version immediately and every two minutes for about 30 minutes. This checks which version the directory offers. WordPress.org builds its own ZIP from SVN.

An unconfirmed result after a successful SVN commit leaves the commit in place. If [release confirmation](https://developer.wordpress.org/plugins/wordpress-org/release-confirmation-emails/) applies, a committer must confirm through WordPress.org. Allow for the indexing queue and **rerun only the directory job**. WordPress.org recommends allowing at least six hours before contacting support. [Plugin Developer FAQ](https://developer.wordpress.org/plugins/wordpress-org/plugin-developer-faq/)

## Offline rehearsal

From the repository root with Python 3.9+ and Git supporting `archive --mtime`, run

```sh
python3 -B tests/test_wordpress_org.py -v
```

The [tests](../tests/test_wordpress_org.py) build a synthetic `v1.2.3` in a temporary Git repository. They exercise publication checks, ZIP tampering, empty and existing SVN trees, simulated commit arguments and delayed directory responses. They use no network, store or real credentials. Actual GitHub artifact transfer, Subversion authentication and commit behavior, and live directory visibility still need a separately approved deployment.
