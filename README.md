# ten-address-suggest

Google Places address suggestions for WooCommerce billing and shipping, using the merchant’s own API key.

A shopper chooses a country and types the first few characters of a street address. WooCommerce shows matching places in its checkout. Selecting one fills the street, city, postcode and applicable state or province. The shopper can keep an apartment or unit they already entered, edit the result, or type the address by hand.

**v0.1.0 is a pre-release for checkout testing.** The address mapping and browser adapter passed their standalone tests. A live Google lookup, a full test order and coexistence with WooPayments still need verification on a store. [Version notes](docs/releases/v0.1.0.md)

## Install on a test store

The declared minimums are WordPress 6.7, WooCommerce 10.3 and PHP 7.4. Use an HTTPS checkout and a Google Cloud project with billing and Places API (New) enabled.

1. Download the installable ZIP. In WordPress, open **Plugins → Add Plugin → Upload Plugin**, install the ZIP and activate the extension. [Download the WordPress ZIP](dist/ten-address-suggest-0.1.0.zip?raw=1)
2. Save your restricted Google server key under **WooCommerce → Settings → Address suggestions**.
3. Under **WooCommerce → Settings → General**, turn on **Address autocomplete** and save. If the preferred provider selector appears, choose **ten-address-suggest**.

The installation guide covers key restrictions, the first checkout test, troubleshooting and how to turn suggestions off. [Installation guide](docs/installation.md)

## How it works

- The extension uses WooCommerce’s native address provider interface for the Checkout block and the classic checkout shortcode. Billing and shipping have separate search sessions.
- Once the shopper types at least three characters, WordPress requests suggestions from Google for the country selected in that form. Selecting a suggestion requests its address components. WooCommerce saves the address the shopper submits with the order.
- The server holds the key and Google bills the merchant’s Cloud project for usage. WooPayments is optional. When enabled with a saved key, the extension suppresses WooPayments’ address-provider registration. WooCommerce still manages payment methods.
- The settings and plugin messages are available in English and French (`fr_FR`).

## Source and license

Julien Menichini (`julme`) wrote and maintains this independent extension. [WordPress.org profile](https://profiles.wordpress.org/julme/) · [GitHub profile](https://github.com/julme)

The extension implements its own PHP provider, Google REST client and JavaScript adapter. The WooPayments address provider from Automattic served as an architectural reference. WooCommerce supplies the public provider interface and checkout UI. The notice identifies both upstream revisions and their license declarations. [Source and license notices](NOTICE.md)

Original project code, translations, tests and documentation are licensed under **GPL-3.0-or-later**. Google Maps Platform terms apply to the external service and its content. [GNU GPL](LICENSE) · [Google Maps Platform terms](https://cloud.google.com/maps-platform/terms)

The repository includes the readable PHP and JavaScript shipped in the installer, the gettext translation sources, standalone tests and instructions for verifying the ZIP. [Tests](tests/) · [Package instructions](docs/releases/v0.1.0.md#recreate-the-installer)
