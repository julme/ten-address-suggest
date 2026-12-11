<?php
// SPDX-License-Identifier: GPL-3.0-or-later
// Invoked through WP-CLI in the disposable checkout job only.
if ( ! defined( 'WP_CLI' ) || ! WP_CLI ) {
    throw new RuntimeException( 'Run the store fixture through WP-CLI.' );
}
if ( ! defined( 'TEN_ADDRESS_E2E' ) || true !== TEN_ADDRESS_E2E || 'local' !== wp_get_environment_type() ) {
    WP_CLI::error( 'The disposable site marker or local environment is missing.' );
}
if ( 'checkout_test' !== DB_NAME || '127.0.0.1:' . getenv( 'MYSQL_PORT' ) !== DB_HOST ) {
    WP_CLI::error( 'Expected the disposable MySQL service.' );
}
foreach ( array( 'home', 'siteurl' ) as $option ) {
    if ( 'http://127.0.0.1:8080' !== get_option( $option ) ) {
        WP_CLI::error( "Unexpected $option for the loopback test server." );
    }
}
if ( 'verify' === $args[0] ) {
    WP_CLI::success( 'Confirmed disposable WordPress site and database.' );
    return;
}

if ( 'order' === $args[0] ) {
    $order = wc_get_order( (int) $args[1] );
    if ( ! $order || ! $order->has_status( array( 'on-hold', 'processing', 'completed' ) ) ) {
        WP_CLI::error( 'Expected a submitted test order.' );
    }
    echo wp_json_encode( array(
        'billing'  => $order->get_address( 'billing' ),
        'shipping' => $order->get_address( 'shipping' ),
        'payment'  => $order->get_payment_method(),
    ) );
    return;
}

if ( 'seed' !== $args[0] || get_option( 'ten_address_e2e_product' ) ) {
    WP_CLI::error( 'Expected an empty checkout fixture.' );
}

// WooCommerce 11.3 can query this table before its activation hook creates it.
global $wpdb;
$attributes = $wpdb->prefix . 'woocommerce_attribute_taxonomies';
if ( $attributes !== $wpdb->get_var( $wpdb->prepare( 'SHOW TABLES LIKE %s', $wpdb->esc_like( $attributes ) ) ) ) {
    WP_CLI::error( 'WooCommerce activation did not create its attribute table.' );
}
WP_CLI::success( 'Confirmed the WooCommerce attribute table after activation.' );

WC_Install::create_pages();
if ( ! has_block( 'woocommerce/checkout', wc_get_page_id( 'checkout' ) ) ) {
    WP_CLI::error( 'WooCommerce did not generate the Checkout block.' );
}
update_option( 'woocommerce_coming_soon', 'no' );
update_option( 'woocommerce_default_country', 'FR' );
update_option( 'woocommerce_default_customer_address', 'base' );
update_option( 'woocommerce_ship_to_destination', 'shipping' );
update_option( 'woocommerce_enable_guest_checkout', 'yes' );
update_option( 'woocommerce_checkout_phone_field', 'optional' );
update_option( 'woocommerce_cod_settings', array( 'enabled' => 'yes', 'title' => 'Cash on delivery' ) );
update_option( 'woocommerce_address_autocomplete_enabled', 'yes' );
update_option( 'woocommerce_address_autocomplete_provider', 'ten-address-suggest' );
update_option( 'ten_address_suggest_google_key', 'synthetic-only-checkout-key' );

$zone = new WC_Shipping_Zone( 0 );
if ( ! $zone->add_shipping_method( 'free_shipping' ) ) {
    WP_CLI::error( 'Could not create the test shipping rate.' );
}
$product = new WC_Product_Simple();
$product->set_name( 'Checkout fixture' );
$product->set_status( 'publish' );
$product->set_regular_price( '10' );
update_option( 'ten_address_e2e_product', $product->save() );
