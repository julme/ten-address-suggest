=== ten-address-suggest ===
Contributors: julme
Tags: checkout, address, autocomplete, woocommerce
Requires at least: 6.7
Requires PHP: 7.4
Stable tag: 0.1.0
License: GPLv3 or later
License URI: https://www.gnu.org/licenses/gpl-3.0.html

Suggest billing and shipping addresses in the WooCommerce checkout using the merchant's own Google Places account.

== Description ==

The plugin registers an independent address provider for the Checkout block and the classic checkout. Shoppers can edit their address or enter it manually. WooCommerce 10.3 or later is required.

== Installation ==

1. Install the plugin ZIP and activate it alongside WooCommerce.
2. Enable Places API (New) on a Google Cloud project with billing. Restrict its server key to that API and, where possible, the server's outbound IP.
3. Save the key under WooCommerce > Settings > Address suggestions.
4. Enable address autocomplete under WooCommerce > Settings > General. If you have other providers, select ten-address-suggest as preferred.

== External services ==

While the shopper types, the store sends the address fragment, selected country, language and search session token to Google Places for suggestions. Selecting a result sends its place ID, language and session token to obtain address components. Each store uses its own key and pays Google directly. The plugin displays Google Maps attribution in the suggestion list. Merchants should describe these transfers in their store privacy policy and provide the applicable terms.

* Service: https://developers.google.com/maps/documentation/places/web-service/overview
* Terms: https://cloud.google.com/maps-platform/terms
* Privacy: https://policies.google.com/privacy

== Changelog ==

= 0.1.0 =
* Initial checkout address provider and settings page.
