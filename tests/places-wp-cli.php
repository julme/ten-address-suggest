<?php
// Run with wp eval-file on a designated test store with the plugin active.
// Fixtures exist only in this process. Roll back the WooCommerce rate limit rows.
if ( ! defined( 'WP_CLI' ) || ! WP_CLI || ! function_exists( 'TenAddressSuggest\\lookup' ) ) {
	throw new RuntimeException( 'Run inside WP-CLI with ten-address-suggest active.' );
}
global $wpdb;
$engine = $wpdb->get_var( $wpdb->prepare(
	'SELECT ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s', $wpdb->prefix . 'wc_rate_limits'
) );
if ( 'InnoDB' !== $engine || false === $wpdb->query( 'START TRANSACTION' ) ) {
	throw new RuntimeException( 'A transactional rate limit table is required for this fixture.' );
}
try {
	$check = function ( $ok, $label ) {
		if ( ! $ok ) {
			throw new RuntimeException( $label );
		}
		WP_CLI::log( 'PASS ' . $label );
	};
	$_SERVER['REMOTE_ADDR'] = '192.0.2.77';
	$key = 'synthetic-key-for-this-process';
	add_filter( 'pre_option_ten_address_suggest_google_key', static function () use ( $key ) { return $key; } );
	add_filter( 'pre_option_woocommerce_address_autocomplete_enabled', static function () { return 'yes'; } );
	$providers = apply_filters( 'woocommerce_address_providers', array() );
	$provider = array_values( array_filter( $providers, static function ( $p ) { return is_object( $p ) && 'ten-address-suggest' === $p->id; } ) );
	$check( 1 === count( $provider ) && false !== strpos( $provider[0]->branding_html, 'Google Maps' ), 'native PHP provider and attribution' );
	$token = wp_generate_uuid4();
	$calls = array();
	$fail = false;
	add_filter( 'pre_http_request', function ( $pre, $args, $url ) use ( &$calls, &$fail, $token, $key ) {
		if ( 'places.googleapis.com' !== wp_parse_url( $url, PHP_URL_HOST ) || $key !== $args['headers']['X-Goog-Api-Key'] ) {
			throw new RuntimeException( 'Unexpected outbound request' );
		}
		$calls[] = $args['headers']['X-Goog-FieldMask'];
		if ( $fail ) {
			return new WP_Error( 'fixture', 'Synthetic timeout' );
		}
		if ( 'POST' === $args['method'] ) {
			$input = json_decode( $args['body'], true );
			if ( $token !== $input['sessionToken'] || array( 'fr' ) !== $input['includedRegionCodes'] ) {
				throw new RuntimeException( 'Country or session mismatch' );
			}
			$body = array( 'suggestions' => array( array( 'placePrediction' => array( 'placeId' => 'Fixture', 'text' => array( 'text' => '10 Example Street' ) ) ) ) );
		} else {
			parse_str( wp_parse_url( $url, PHP_URL_QUERY ), $query );
			if ( $token !== $query['sessionToken'] || '/v1/places/Fixture' !== wp_parse_url( $url, PHP_URL_PATH ) ) {
				throw new RuntimeException( 'Detail URL or token mismatch' );
			}
			$body = array( 'addressComponents' => array() );
			foreach ( array( 'country' => 'FR', 'street_number' => '10', 'route' => 'Rue Exemple', 'postal_code' => '75001', 'locality' => 'Paris' ) as $type => $value ) {
				$body['addressComponents'][] = array( 'types' => array( $type ), 'shortText' => $value, 'longText' => $value );
			}
		}
		return array( 'response' => array( 'code' => 200 ), 'body' => wp_json_encode( $body ), 'headers' => array(), 'cookies' => array() );
	}, 1, 3 );
	$call = function ( $route, $data ) {
		$request = new WP_REST_Request( 'POST', '/ten-address-suggest/v1/' . $route );
		$request->set_header( 'Content-Type', 'application/json' );
		$request->set_body( wp_json_encode( $data ) );
		return rest_do_request( $request );
	};
	$data = array( 'type' => 'billing', 'country' => 'FR', 'token' => $token, 'query' => '10 Rue' );
	$response = $call( 'search', $data );
	$check( 200 === $response->get_status() && ! empty( $response->get_data()[0]['proof'] ), 'guest REST search with a signed selection' );
	$selection = array_merge( $data, $response->get_data()[0] );
	$address = $call( 'select', $selection );
	$check( 200 === $address->get_status() && '10 Rue Exemple' === $address->get_data()['address_1'] && '75001' === $address->get_data()['postcode'], 'detail lookup and French street mapping' );
	$check( array( 'suggestions.placePrediction.placeId,suggestions.placePrediction.text.text', 'addressComponents' ) === $calls, 'minimal field masks and matching Google session' );
	$selection['id'] = 'OtherPlace';
	$check( 400 === $call( 'select', $selection )->get_status() && 2 === count( $calls ), 'tampered selection rejected before Google' );
	$fail = true;
	$check( 503 === $call( 'search', $data )->get_status(), 'upstream failure degrades to manual entry' );
	$bucket = 'ten_address_test_' . wp_generate_uuid4();
	$check( TenAddressSuggest\consume_slot( $bucket, 1 ) && ! TenAddressSuggest\consume_slot( $bucket, 1 ), 'request budget exhausted atomically' );
	add_filter( 'pre_option_woocommerce_address_autocomplete_enabled', static function () { return 'no'; }, 99 );
	$check( 403 === $call( 'search', $data )->get_status() && 3 === count( $calls ), 'native off switch blocks outbound calls' );
} finally {
	$wpdb->query( 'ROLLBACK' );
}
