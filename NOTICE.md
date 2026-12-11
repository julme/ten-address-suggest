# Source and license notices

The public project name is `ten-address-suggest`. References to WooPayments identify the upstream project studied. Preserve original authorship and copyright notices in each adapted source file and its distributed copies.

## Project license

Original project materials are licensed under the GNU General Public License, version 3 or any later version (SPDX identifier `GPL-3.0-or-later`). The bundled license document is a verbatim copy of the GPL version 3 text distributed in the pinned WooPayments revision. Its own copying notice is preserved in [LICENSE](LICENSE).

## Sources studied

| Source | Revision | Relevance |
| --- | --- | --- |
| [Automattic/woocommerce-payments](https://github.com/Automattic/woocommerce-payments/tree/3b719037759dd9a9b7f1797c12d51f469551c6d6) | `3b719037759dd9a9b7f1797c12d51f469551c6d6` | Address-provider registration and account-dependent lookup behavior. The [plugin header](https://github.com/Automattic/woocommerce-payments/blob/3b719037759dd9a9b7f1797c12d51f469551c6d6/woocommerce-payments.php) declares “GPLv3 or later”. [Upstream license text](https://github.com/Automattic/woocommerce-payments/blob/3b719037759dd9a9b7f1797c12d51f469551c6d6/license.txt) |
| [woocommerce/woocommerce](https://github.com/woocommerce/woocommerce/tree/2ddad8cfee8e1681b21bf5a29a799845696f4c85) | Tag `10.3.0`, commit `2ddad8cfee8e1681b21bf5a29a799845696f4c85` | The [registry](https://github.com/woocommerce/woocommerce/blob/2ddad8cfee8e1681b21bf5a29a799845696f4c85/plugins/woocommerce/src/Internal/AddressProvider/AddressProviderController.php) exposes the provider filter and reads the preferred provider. |
| Google Maps Platform | Living service documentation | [Autocomplete (New)](https://developers.google.com/maps/documentation/places/web-service/place-autocomplete), [Place Details (New)](https://developers.google.com/maps/documentation/places/web-service/place-details) and [attribution requirements](https://developers.google.com/maps/documentation/places/web-service/policies). Google service terms govern use of the service and its content. |

## Incorporation record

The upstream license text is included verbatim. Version 0.1.0 implements its PHP provider, Google REST client and browser adapter as original project code. The WooPayments provider and WooCommerce registry were studied as architectural references. The plugin uses text attribution in the compact native suggestions footer.

For each future copied or adapted file, record the local path, upstream repository and path, immutable commit link, original copyright and license notices, date and description of changes. Preserve applicable notices in the adapted file and mark modifications there as well.
