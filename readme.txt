=== ten-address-suggest ===
Contributors: julme
Tags: checkout, address, autocomplete, woocommerce
Requires at least: 6.7
Tested up to: 7.2
Requires PHP: 7.4
Stable tag: 1.0.1
License: GPLv3 or later
License URI: https://www.gnu.org/licenses/gpl-3.0.html

Suggest billing and shipping addresses at WooCommerce checkout with your own Google Places API key.

== Description ==

ten-address-suggest adds Google Places suggestions to the address fields in the WooCommerce Checkout block and classic checkout. Shoppers can choose a match, keep a previously entered apartment or unit, edit the suggested address or finish typing it by hand. If a lookup fails, they can continue with manual entry.

WooCommerce 10.3 or later provides the suggestion list and saves the address with the order. The GitHub installer includes English and translations for 26 locales. You need a Google Cloud project with billing and Places API (New) enabled. Google bills your project directly for usage.

== Installation ==

1. Install and activate WooCommerce 10.3 or later, then install and activate ten-address-suggest.
2. Enable Places API (New) in your Google Cloud project. Restrict a server key to that API and, where possible, to your server's fixed outbound IP addresses.
3. Save the key under WooCommerce > Settings > Address suggestions. Review the external service disclosure below before enabling suggestions.
4. Open WooCommerce > Settings > General, turn on Address autocomplete and save. Select ten-address-suggest if the preferred provider selector appears.
5. On an HTTPS test checkout, select a country and type at least three characters of a street address. Check the billing and shipping addresses on a test order.

== Frequently Asked Questions ==

= Is WooPayments required? =

No. If WooPayments is active, this plugin suppresses its address provider while a key is saved and address autocomplete is enabled. Your payment settings stay unchanged.

= How do I turn off suggestions? =

Clear Address autocomplete in WooCommerce > Settings > General to disable suggestions across the store. To stop only this provider, remove the saved key under Address suggestions or deactivate the plugin.

== External services ==

This plugin uses Google Places API (New) to suggest and complete addresses. Requests start only after a store administrator saves a key and enables WooCommerce address autocomplete. They can occur before a shopper places an order.

* When the shopper types at least three characters in a supported address field, WordPress sends the address fragment, selected country, language and a temporary session token to Google Autocomplete (New) for matching suggestions.
* When the shopper selects a suggestion, WordPress sends the place ID, language and the same token to Google Place Details (New) to request address components.

WordPress authenticates each request to Google with the server key. The key stays out of the shopper's browser. The suggestion list includes Google Maps attribution. Explain these transfers in your store's privacy disclosures and link to the applicable terms and privacy policy.

* [Places API (New)](https://developers.google.com/maps/documentation/places/web-service/overview)
* [Places policies and attribution](https://developers.google.com/maps/documentation/places/web-service/policies)
* [Google Maps Platform terms](https://cloud.google.com/maps-platform/terms)
* [Google Maps Platform EEA terms](https://cloud.google.com/terms/maps-platform/eea)
* [Google privacy policy](https://policies.google.com/privacy)

= Credits and license =

The WooPayments address provider by Automattic was the architectural reference for this independent implementation of the WooCommerce provider interface. Original project materials are licensed under GPL-3.0-or-later. The installer includes the readable sources, LICENSE and licenses/NOTICE.md. [Version 1.0.1 source](https://github.com/julme/ten-address-suggest/tree/v1.0.1)

== Changelog ==

= 1.0.1 =
* Add 25 more locales to the plugin and readme translation sources. WordPress.org uses language packs.

= 1.0.0 =
* First stable release for WordPress.org. Shoppers can choose a billing or shipping address from Google Places suggestions in the WooCommerce Checkout block and classic checkout.
* Stores updating from 0.1.2 keep their saved settings and checkout behavior. Compatibility testing now covers WooCommerce 11.4.

= 0.1.2 =
* Validate the entire Google Places key before saving it. Invalid input leaves the existing key unchanged.
* Validate the connecting IP address and count equivalent IPv6 addresses together. Prepare the rate limit table identifier in both database writes.
* Load translations on demand, retain the bundled French catalog and update the service disclosures and source notices.

= 0.1.1 =
* Preserve manually entered billing and shipping details when an address selection fails or becomes outdated. This prevents a JavaScript error in the Checkout block and keeps classic checkout fields editable.

= 0.1.0 =
* Initial testing release with the checkout provider, server-side Google requests, settings page and French translation.
