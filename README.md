# ten-address-suggest

Google Places address suggestions for WooCommerce billing and shipping, using the merchant’s own API key.

A shopper chooses a country and types the first few characters of a street address. WooCommerce shows matching places in its checkout. Selecting one fills the street, city, postcode and applicable state or province. The shopper can keep an apartment or unit they already entered, edit the result, or type the address by hand.

**Version 1.0.1** · [Release notes](docs/releases/v1.0.1.md)

The WordPress.org build uses WordPress language packs. The GitHub ZIP includes translations for 26 locales. Both builds use the same WooCommerce settings.

## Install the GitHub ZIP on a test store

The declared minimums are WordPress 6.7, WooCommerce 10.3 and PHP 7.4. Use an HTTPS checkout and a Google Cloud project with billing and Places API (New) enabled.

1. Download the [installer](dist/ten-address-suggest-1.0.1.zip?raw=1). In WordPress, open **Plugins → Add Plugin → Upload Plugin**, install the ZIP and activate the extension. [SHA-256 checksum](dist/ten-address-suggest-1.0.1.zip.sha256)
2. Save your restricted Google server key under **WooCommerce → Settings → Address suggestions**.
3. Under **WooCommerce → Settings → General**, turn on **Address autocomplete** and save. If the preferred provider selector appears, choose **ten-address-suggest**.

Use the [installation guide](docs/installation.md#4-check-a-test-order) to check both addresses on a test order before enabling suggestions on your live store.

## Test and package a checkout build

From a clean checkout, run the standalone checks and build the installer with PHP, Node.js, Python 3 and Git with `archive --mtime` support.

```sh
php tests/address-mapping.php
node --test tests/provider.test.cjs
python3 -B tests/test_wordpress_org.py -v
python3 -B tests/test_release.py -v
python3 tools/package.py build
```

By default the packager reads the GitHub distribution files, including `licenses/NOTICE.md`, from `HEAD`, compares them with the working tree and writes a versioned WordPress ZIP and its SHA-256 file. Use `--tag v1.0.1` to require this version. Commit changes to the distribution files before packaging. Use a fresh output directory for a different build of the same version. The compressed 0.1.0 author update has its own [reproduction instructions](docs/releases/v0.1.0.md#recreate-the-installer).

**Check and package** runs on pull requests, pushes to `main`, `v*` tags and manual runs. It checks PHP and JavaScript, checks the plugin and readme catalogs and builds one candidate. Four disposable jobs install the candidate on WordPress 6.7.12 with WooCommerce 10.3.0 and on current stable WordPress and WooCommerce, each with WooPayments absent and active. Every job verifies the ZIP checksum and the upstream plugin digests.

The jobs exercise the REST endpoints with WP-CLI and run Chrome against the Checkout block and classic shortcode. Google responses come from a test-only WordPress HTTP filter. Playwright checks separate billing and shipping sessions, country changes, attribution, request counts and manual entry. It reads back both addresses from submitted cash-on-delivery orders. The jobs retain version lists, test output, request counts and failure traces for seven days. The final job offers the tested ZIP and checksum after all four jobs pass. Live Google service and connected WooPayments account checks require separate store acceptance. [Check workflow](.github/workflows/checks.yml) · [Checkout tests](tests/e2e/)

**Review upstream releases** checks GitHub’s current stable release for WooCommerce and WooPayments daily at 06:17 UTC and on manual runs from the default branch. For each newly detected version it compares the tag with the reviewed commit, saves the changed paths, focused diff and provider references, runs the checks and opens a review issue with the result. Closed issues count as reported. Use **Check and package** to retest the same versions. Update the reviewed commits in `tools/upstream.py` only after documenting the disposition of the relevant changes. [Review workflow](.github/workflows/upstream.yml) · [Reviewed sources](licenses/NOTICE.md)

## Publish a stable release to WordPress.org

Maintainers can [preview and publish a routine update](docs/wordpress-org.md#routine-updates) with one local command. The default preview is offline. Publication requires an explicit option and a separate manual review by `julme` in GitHub. Interrupted releases can be verified without repeating publication.

The [WordPress.org workflow](.github/workflows/wordpress-org.yml) requests a separate installer when a stable GitHub release tagged `vX.Y.Z` is published. All four checkout configurations test the WordPress.org ZIP, which uses language packs. The GitHub installer bundles all 26 plugin catalogs. After approval, one SVN commit updates `trunk/` with the tested files, creates the version tag and publishes the [128 px](.wordpress-org/icon-128x128.png) and [256 px](.wordpress-org/icon-256x256.png) icons in the top-level `assets/` directory. Both installers exclude these images. The workflow then checks the version in the public directory. GitHub pre-releases are excluded. The [release guide](docs/wordpress-org.md) covers the protected environment, offline rehearsal, confirmation emails and delayed directory updates.

## How it works

- The extension uses WooCommerce’s native address provider interface for the Checkout block and the classic checkout shortcode. Billing and shipping have separate search sessions.
- Once the shopper types at least three characters, WordPress requests suggestions from Google for the country selected in that form. Selecting a suggestion requests its address components. WooCommerce saves the address the shopper submits with the order.
- The server holds the key and Google bills the merchant’s Cloud project for usage. WooPayments is optional. When enabled with a saved key, the extension suppresses WooPayments’ address-provider registration. WooCommerce still manages payment methods.
- The GitHub installer includes English and [translations for 26 locales](languages/). The [directory readme translations](docs/translations/) are separate PO files for review. The new translations are AI-assisted and await native-speaker review. WordPress.org distributes approved translations through [Translate WordPress](https://translate.wordpress.org/projects/wp-plugins/ten-address-suggest/).

## Source and license

Julien Menichini (`julme`) wrote and maintains this independent extension. [WordPress.org profile](https://profiles.wordpress.org/julme/) · [GitHub profile](https://github.com/julme)

The extension implements its own PHP provider, Google REST client and JavaScript adapter. The WooPayments address provider from Automattic served as an architectural reference. WooCommerce supplies the public provider interface and checkout UI. The notice identifies both upstream revisions and their license declarations. [Source and license notices](licenses/NOTICE.md)

Original project code, translations, tests and documentation are licensed under **GPL-3.0-or-later**. Google Maps Platform terms apply to the external service and its content. [GNU GPL](LICENSE) · [Google Maps Platform terms](https://cloud.google.com/maps-platform/terms)

The repository includes the readable PHP and JavaScript shipped in the installer, the gettext translation sources, standalone tests and instructions for verifying the ZIP. [Tests](tests/) · [Package instructions](docs/releases/v1.0.1.md#recreate-the-installer)
