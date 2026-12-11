# Source and license notices

## ten-address-suggest

The original PHP, JavaScript, translations, tests, maintenance script and documentation in this project are licensed under the GNU General Public License, version 3 or any later version (`GPL-3.0-or-later`). Commit `8904337` identifies the source corresponding to the updated 0.1.0 installer, including the French catalog used to build the bundled translation. [License text](LICENSE) · [Corresponding source](https://github.com/julme/ten-address-suggest/tree/8904337f9062b8505f427906d22f0386937206f2)

## WooPayments

Automattic’s WooPayments address provider was the architectural reference for this extension. The reviewed revision is `3b719037759dd9a9b7f1797c12d51f469551c6d6`, whose plugin header identifies version **11.3.0** and declares **GPLv3 or later**. The registration hook and provider class informed the design. This project implements its own provider registration, server-side Google requests and checkout adapter. [WooPayments plugin header](https://github.com/Automattic/woocommerce-payments/blob/3b719037759dd9a9b7f1797c12d51f469551c6d6/woocommerce-payments.php) · [Registration](https://github.com/Automattic/woocommerce-payments/blob/3b719037759dd9a9b7f1797c12d51f469551c6d6/includes/class-wc-payments.php) · [Address provider](https://github.com/Automattic/woocommerce-payments/blob/3b719037759dd9a9b7f1797c12d51f469551c6d6/includes/class-wc-payments-address-provider.php)

The distributed file copied from that revision is the GPL version 3 license text. The local `LICENSE` matches the upstream `license.txt` byte for byte and retains the Free Software Foundation’s copyright and copying notice for the license document. [Upstream license text](https://github.com/Automattic/woocommerce-payments/blob/3b719037759dd9a9b7f1797c12d51f469551c6d6/license.txt)

## WooCommerce

WooCommerce is a separately installed WordPress plugin. The checkout fields, native suggestions UI and provider interface belong to WooCommerce. The registry and preferred-provider behavior were reviewed at tag **10.3.0**, commit `2ddad8cfee8e1681b21bf5a29a799845696f4c85`. That revision’s WordPress readme declares **GPLv3**, while its Composer manifest declares **GPL-2.0-or-later**. These declarations describe the upstream materials. The ten-address-suggest installer ships the extension’s implementation of the public interface. [Provider guide](https://developer.woocommerce.com/docs/features/address-autocomplete) · [Pinned registry](https://github.com/woocommerce/woocommerce/blob/2ddad8cfee8e1681b21bf5a29a799845696f4c85/plugins/woocommerce/src/Internal/AddressProvider/AddressProviderController.php) · [WooCommerce readme](https://github.com/woocommerce/woocommerce/blob/2ddad8cfee8e1681b21bf5a29a799845696f4c85/plugins/woocommerce/readme.txt) · [Composer manifest](https://github.com/woocommerce/woocommerce/blob/2ddad8cfee8e1681b21bf5a29a799845696f4c85/plugins/woocommerce/composer.json)

## Google Maps Platform

The extension calls Autocomplete (New) and Place Details (New) through the merchant’s Google Cloud project. Google’s applicable service terms govern access to the APIs and use of their content. The native suggestions footer uses the text attribution “Google Maps.” The merchant guide describes the data sent during typing and selection. [Autocomplete](https://developers.google.com/maps/documentation/places/web-service/place-autocomplete) · [Place Details](https://developers.google.com/maps/documentation/places/web-service/place-details) · [Attribution policy](https://developers.google.com/maps/documentation/places/web-service/policies) · [Terms](https://cloud.google.com/maps-platform/terms) · [EEA terms](https://cloud.google.com/terms/maps-platform/eea) · [Privacy](https://policies.google.com/privacy)
