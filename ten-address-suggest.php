<?php
/**
 * Plugin Name: ten-address-suggest
 * Description: Google Places address suggestions for the WooCommerce checkout.
 * Version: 1.0.1
 * Author: Julien Menichini
 * Author URI: https://profiles.wordpress.org/julme/
 * Requires at least: 6.7
 * Requires PHP: 7.4
 * Requires Plugins: woocommerce
 * WC requires at least: 10.3
 * WC tested up to: 11.4
 * License: GPLv3 or later
 * License URI: https://www.gnu.org/licenses/gpl-3.0.html
 * Text Domain: ten-address-suggest
 * Domain Path: /languages
 */

namespace TenAddressSuggest;

defined( 'ABSPATH' ) || exit;

const ID = 'ten-address-suggest';
const KEY_OPTION = 'ten_address_suggest_google_key';
const VERSION = '1.0.1';

function configured() {
	return '' !== (string) get_option( KEY_OPTION, '' );
}

function enabled() {
	return configured() && 'yes' === get_option( 'woocommerce_address_autocomplete_enabled', 'no' );
}

// WordPress 6.8+ registers the Domain Path header automatically for on-demand loading.
if ( version_compare( $GLOBALS['wp_version'], '6.8', '<' ) ) {
	$GLOBALS['wp_textdomain_registry']->set_custom_path( ID, __DIR__ . '/languages' );
}

add_action( 'plugins_loaded', function () {
	if ( ! defined( 'WC_VERSION' ) || version_compare( WC_VERSION, '10.3', '<' ) ) {
		add_action( 'admin_notices', function () {
			echo '<div class="notice notice-warning"><p>' . esc_html__( 'ten-address-suggest requires WooCommerce 10.3 or later.', 'ten-address-suggest' ) . '</p></div>';
		} );
		return;
	}

	require_once __DIR__ . '/includes/settings.php';
	require_once __DIR__ . '/includes/places.php';

	// Avoid constructing WooPayments' provider, whose constructor adds token and script hooks.
	add_filter( 'woocommerce_address_providers', function ( $providers ) {
		if ( enabled() ) {
			remove_filter( 'woocommerce_address_providers', array( 'WC_Payments', 'add_address_provider' ), 10 );
		}
		return $providers;
	}, 1 );

	add_filter( 'woocommerce_address_providers', function ( $providers ) {
		if ( configured() && class_exists( 'WC_Address_Provider' ) ) {
			$provider = new class extends \WC_Address_Provider {};
			$provider->id = ID;
			$provider->name = 'ten-address-suggest';
			// The native suggestion list has a compact attribution footer on mobile.
			$provider->branding_html = '<span translate="no" class="notranslate" style="font:normal 400 12px Roboto,sans-serif;letter-spacing:normal;white-space:nowrap;color:#1f1f1f;background:#fff;">Google Maps</span>';
			$providers[] = $provider;
		}
		return $providers;
	} );

	add_action( 'wp_enqueue_scripts', function () {
		if ( ! enabled() || ! is_checkout() || is_wc_endpoint_url() ) {
			return;
		}
		$dependency = wp_script_is( 'wc-address-autocomplete-common', 'registered' ) ? 'wc-address-autocomplete-common' : 'wc-address-autocomplete';
		wp_enqueue_script( ID, plugins_url( 'assets/provider.js', __FILE__ ), array( $dependency ), VERSION, true );
		wp_localize_script( ID, 'tenAddressSuggest', array(
			'searchUrl' => rest_url( ID . '/v1/search' ),
			'selectUrl' => rest_url( ID . '/v1/select' ),
			'billing'   => array_keys( WC()->countries->get_allowed_countries() ),
			'shipping'  => array_keys( WC()->countries->get_shipping_countries() ),
		) );
	}, 25 );

	add_action( 'rest_api_init', __NAMESPACE__ . '\\register_routes' );
}, 20 );
