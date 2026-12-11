=== ten-address-suggest ===
Contributors: julme
Tags: checkout, address, autocomplete, woocommerce
Requires at least: 6.7
Requires PHP: 7.4
Stable tag: 0.1.1
License: GPLv3 or later
License URI: https://www.gnu.org/licenses/gpl-3.0.html

Google Places address suggestions for WooCommerce billing and shipping, using the merchant’s own API key.

== Description ==

This independent extension registers a provider for WooCommerce’s native suggestions in the Checkout block and classic checkout. A shopper can select an address, keep a previously entered apartment or unit, edit the result or complete the form manually. The settings and plugin messages include a French (fr_FR) translation.

Version 0.1.1 is a pre-release for checkout testing. WooCommerce 10.3 or later is required. Automated tests use simulated Google responses. Verify live lookups and your payment configuration on a test store before production use.

== Installation ==

1. Activate WooCommerce. Under Plugins > Add Plugin > Upload Plugin, install ten-address-suggest-0.1.1.zip and activate it.
2. Enable Places API (New) on a Google Cloud project with billing. Restrict a server key to that API and, where possible, to the WordPress host’s fixed outbound IP addresses.
3. Save the key under WooCommerce > Settings > Address suggestions.
4. Open WooCommerce > Settings > General, turn on Address autocomplete and save. Select ten-address-suggest if the preferred provider selector appears.
5. On an HTTPS test checkout, select a country and type at least three characters of a street address. Check the billing and shipping addresses on a test order.

== External services ==

Before the order is submitted, typing sends the address fragment, selected country, language and a search session token from WordPress to Google Places. Selecting a result sends its place ID, language and the same token to get address components. The merchant’s server holds the API key. Google bills the merchant’s project directly. The plugin supplies Google Maps attribution in the suggestions footer.

Describe these transfers in the store’s disclosures and link to the applicable Google terms and privacy policy.

* [Places API (New)](https://developers.google.com/maps/documentation/places/web-service/overview)
* [Places policies and attribution](https://developers.google.com/maps/documentation/places/web-service/policies)
* [Google Maps Platform terms](https://cloud.google.com/maps-platform/terms)
* [Google Maps Platform EEA terms](https://cloud.google.com/terms/maps-platform/eea)
* [Google privacy policy](https://policies.google.com/privacy)

== Origin and license ==

The address provider in Automattic’s WooPayments was the architectural reference. This extension supplies its own PHP and JavaScript implementation of the public WooCommerce provider interface. Original project materials are licensed under GPL-3.0-or-later. The installer includes LICENSE and NOTICE.md with the upstream revisions and attribution. [Version 0.1.1 release notes and source](https://github.com/julme/ten-address-suggest/releases/tag/v0.1.1)

== Changelog ==

= 0.1.1 =
* Preserve manually entered billing and shipping details when an address selection fails or becomes outdated. This prevents a JavaScript error in the Checkout block and keeps classic checkout fields editable.

= 0.1.0 =
* Initial testing release with the checkout provider, server-side Google requests, settings page and French translation.
