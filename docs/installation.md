# Installing ten-address-suggest

Start on a test store with an HTTPS checkout. Version 0.1.0 declares WordPress 6.7+, WooCommerce 10.3+ and PHP 7.4+. End-to-end verification on the minimum WooCommerce version is pending. You will need access to install WordPress plugins, manage WooCommerce settings and configure the Google Cloud project that will pay for lookups. [Version notes](releases/v0.1.0.md)

## 1. Install the WordPress ZIP

1. Activate WooCommerce on the store.
2. Download `ten-address-suggest-0.1.0.zip` from the repository’s `dist/` folder. This is the installable asset to choose when downloading from a GitHub Release. [Download the installer](../dist/ten-address-suggest-0.1.0.zip?raw=1)
3. In the WordPress dashboard, go to **Plugins → Add Plugin → Upload Plugin**. Choose the ZIP, click **Install Now**, then **Activate Plugin**. In the plugins list, look for **ten-address-suggest**, version **0.1.0**. [WordPress plugin installation](https://wordpress.org/documentation/article/manage-plugins/)

## 2. Create the Google server key

1. In Google Cloud Console, select the merchant’s project and link it to a billing account.
2. Under **APIs & Services → Library**, enable **Places API (New)** (`places.googleapis.com`). It provides both Autocomplete (New) and Place Details (New). [Google setup guide](https://developers.google.com/maps/documentation/places/web-service/get-api-key)
3. Under **APIs & Services → Credentials**, create an API key. Under **API restrictions**, choose **Restrict key** and select **Places API (New)**. If the WordPress host has fixed outbound IP addresses, set the application restriction to **IP addresses** and enter those addresses. WordPress makes these requests from the server. [Google key restrictions](https://developers.google.com/maps/api-security-best-practices)

Google bills the Cloud project under its Places usage and session pricing. The plugin limits search and detail requests together to 300 per store and 40 per connecting IP address per minute. Shoppers behind a proxy may share the same limit. [Google session pricing](https://developers.google.com/maps/documentation/places/web-service/session-pricing)

## 3. Enable suggestions in WooCommerce

1. Open **WooCommerce → Settings → Address suggestions**. Paste the key into **Google Places server API key** and save. The page confirms that a key is saved and leaves the password field empty. Leaving it empty on a later save keeps the stored key.
2. Open **WooCommerce → Settings → General**. Under **Address autocomplete**, check **Enable predictive address search** and save. If **Preferred address autocomplete provider** appears, select **ten-address-suggest** and save.

Saving the key first lets WooCommerce discover the provider. A usable key and the native switch are both needed for Google lookups. The extension stores the key in the WordPress options table and keeps it server-side.

## 4. Check a test order

- Add a product that requires shipping. In the checkout address form, select an allowed country, enter an apartment or unit, then type at least three characters in the street field. Check that the suggestions display Google Maps attribution.
- Select an address and check the street, city, postcode, applicable region and existing unit. Enter a different shipping or billing address and check that each form keeps its own values.
- Submit a test order using your store’s test payment method. Inspect both addresses on the order in WooCommerce. Repeat on the classic shortcode and Checkout block if the store offers both.
- Try manual entry with the native switch off. If the store also uses WooPayments, check that its payment methods work and that typing produces one set of lookups.

## Data sent during checkout

While the shopper types, WordPress sends Google the address fragment, selected country, request language and a random session token. Selecting a suggestion sends the place ID, language and the same token to obtain address components. These transfers start before order submission. The shopper can review and edit the address that WooCommerce stores with the order.

Explain the lookup in your storefront’s privacy policy and terms of use, and link to the applicable Google terms and privacy policy. Google publishes separate terms for customers with an EEA billing address. [Places policies and attribution](https://developers.google.com/maps/documentation/places/web-service/policies) · [Google Maps Platform terms](https://cloud.google.com/maps-platform/terms) · [EEA terms](https://cloud.google.com/terms/maps-platform/eea) · [Google privacy policy](https://policies.google.com/privacy)

## If suggestions do not appear

| What you see | What to check |
| --- | --- |
| The General setting is disabled | Activate the extension and save its key. Reopen General so WooCommerce can discover the provider. |
| The form accepts typing but shows no matches | Check the selected billing or shipping country, the three-character minimum, HTTPS, the preferred provider and the native switch. |
| Suggestions stop after configuration or traffic changes | Check Places API (New), project billing and quota, and that the server’s current outbound IP is allowed by the key. A timeout or limit leaves manual entry available. |

To turn off this provider, select **Remove the saved key** in **Address suggestions** and save, or deactivate the plugin. To turn off address suggestions across the store, clear the native autocomplete switch in **General**.
