<?php
namespace TenAddressSuggest;

defined( 'ABSPATH' ) || exit;

function unavailable( $status = 503 ) {
	return new \WP_Error( 'address_lookup_unavailable', __( 'Enter the address manually.', 'ten-address-suggest' ), array( 'status' => $status ) );
}

function register_routes() {
	foreach ( array( 'search', 'select' ) as $action ) {
		register_rest_route( ID . '/v1', '/' . $action, array(
			'methods'             => 'POST',
			'permission_callback' => function () {
				return enabled() ? true : unavailable( 403 );
			},
			'callback'            => function ( $request ) use ( $action ) {
				return lookup( $request, $action );
			},
		) );
	}
}

// Use the existing WooCommerce rate limit table. A conditional decrement admits one
// request per remaining slot, including when multiple PHP workers run concurrently.
function consume_slot( $name, $limit ) {
	global $wpdb;
	$table = $wpdb->prefix . 'wc_rate_limits';
	$now = time();
	// phpcs:ignore WordPress.DB.DirectDatabaseQuery.DirectQuery,WordPress.DB.DirectDatabaseQuery.NoCaching -- Atomically initialize or renew the shared window. A cached expiry can reset a live counter.
	$result = $wpdb->query( $wpdb->prepare(
		'INSERT INTO %i (rate_limit_key, rate_limit_expiry, rate_limit_remaining)
		VALUES (%s, %d, %d) ON DUPLICATE KEY UPDATE
		rate_limit_remaining = IF(rate_limit_expiry <= %d, %d, rate_limit_remaining),
		rate_limit_expiry = IF(rate_limit_expiry <= %d, %d, rate_limit_expiry)',
		$table, $name, $now + 60, $limit, $now, $limit, $now, $now + 60
	) );
	if ( false === $result ) {
		return false;
	}
	// phpcs:ignore WordPress.DB.DirectDatabaseQuery.DirectQuery,WordPress.DB.DirectDatabaseQuery.NoCaching -- The conditional write's affected row count must decide admission across workers.
	return 1 === $wpdb->query( $wpdb->prepare(
		'UPDATE %i SET rate_limit_remaining = rate_limit_remaining - 1
		WHERE rate_limit_key = %s AND rate_limit_remaining > 0 AND rate_limit_expiry > %d',
		$table, $name, $now
	) );
}

function proof( $id, $country, $type, $token, $expires ) {
	return hash_hmac( 'sha256', implode( '|', array( $id, $country, $type, $token, $expires ) ), wp_salt( 'auth' ) );
}

function lookup( $request, $action ) {
	if ( strlen( $request->get_body() ) > 2048 ) {
		return unavailable( 413 );
	}
	$data = $request->get_json_params();
	$required = array( 'type', 'country', 'token' );
	$required = array_merge( $required, 'search' === $action ? array( 'query' ) : array( 'id', 'proof' ) );
	foreach ( $required as $field ) {
		if ( ! isset( $data[ $field ] ) || ! is_string( $data[ $field ] ) ) {
			return unavailable( 400 );
		}
	}
	$type = $data['type'];
	$country = $data['country'];
	$token = $data['token'];
	if ( ! in_array( $type, array( 'billing', 'shipping' ), true ) || ! wp_is_uuid( $token, 4 ) ) {
		return unavailable( 400 );
	}
	$countries = 'shipping' === $type ? WC()->countries->get_shipping_countries() : WC()->countries->get_allowed_countries();
	if ( ! isset( $countries[ $country ] ) ) {
		return unavailable( 400 );
	}
	$language = str_replace( '_', '-', substr( determine_locale(), 0, 5 ) );
	if ( 'search' === $action ) {
		$query = trim( sanitize_text_field( $data['query'] ) );
		if ( ! preg_match( '/^.{3,160}$/usD', $query ) ) {
			return unavailable( 400 );
		}
		$url = 'https://places.googleapis.com/v1/places:autocomplete';
		$mask = 'suggestions.placePrediction.placeId,suggestions.placePrediction.text.text';
		$args = array( 'method' => 'POST', 'body' => wp_json_encode( array(
			'input' => $query, 'includedRegionCodes' => array( strtolower( $country ) ),
			'languageCode' => $language, 'sessionToken' => $token,
		) ) );
	} else {
		$id = $data['id'];
		$expires = $data['expires'] ?? 0;
		if ( ! preg_match( '/^[A-Za-z0-9_-]{1,255}$/D', $id ) || ! is_int( $expires ) || $expires < time()
			|| ! hash_equals( proof( $id, $country, $type, $token, $expires ), $data['proof'] ) ) {
			return unavailable( 400 );
		}
		$url = add_query_arg( array( 'sessionToken' => $token, 'languageCode' => $language ), 'https://places.googleapis.com/v1/places/' . rawurlencode( $id ) );
		$mask = 'addressComponents';
		$args = array( 'method' => 'GET' );
	}
	// Use only the immediate peer. Missing and malformed addresses share one budget.
	$ip = isset( $_SERVER['REMOTE_ADDR'] ) && is_string( $_SERVER['REMOTE_ADDR'] )
		? filter_var( wp_unslash( $_SERVER['REMOTE_ADDR'] ), FILTER_VALIDATE_IP )
		: false;
	$peer = hash_hmac( 'sha256', false === $ip ? '' : inet_ntop( inet_pton( $ip ) ), wp_salt( 'nonce' ) );
	if ( ! consume_slot( 'ten_address_' . $peer, 40 ) || ! consume_slot( 'ten_address_all', 300 ) ) {
		return unavailable( 429 );
	}
	$args['timeout'] = 4;
	$args['redirection'] = 0;
	$args['limit_response_size'] = 65536;
	$args['headers'] = array( 'Content-Type' => 'application/json', 'X-Goog-Api-Key' => get_option( KEY_OPTION ), 'X-Goog-FieldMask' => $mask );
	$response = wp_remote_request( $url, $args );
	if ( is_wp_error( $response ) || 200 !== wp_remote_retrieve_response_code( $response ) ) {
		return unavailable();
	}
	$body = json_decode( wp_remote_retrieve_body( $response ), true );
	if ( ! is_array( $body ) ) {
		return unavailable();
	}
	if ( 'select' === $action ) {
		$output = map_address( $body['addressComponents'] ?? array(), $country );
		if ( ! $output ) {
			return unavailable( 422 );
		}
	} else {
		$output = array();
		$expires = time() + 180;
		foreach ( array_slice( $body['suggestions'] ?? array(), 0, 5 ) as $suggestion ) {
			$row = $suggestion['placePrediction'] ?? array();
			$id = $row['placeId'] ?? '';
			if ( preg_match( '/^[A-Za-z0-9_-]{1,255}$/D', $id ) && ! empty( $row['text']['text'] ) ) {
				$output[] = array( 'id' => $id, 'label' => $row['text']['text'], 'expires' => $expires, 'proof' => proof( $id, $country, $type, $token, $expires ) );
			}
		}
	}
	$result = rest_ensure_response( $output );
	$result->header( 'Cache-Control', 'private, no-store' );
	return $result;
}

function map_address( $components, $country ) {
	$long = array();
	$short = array();
	foreach ( $components as $component ) {
		foreach ( $component['types'] ?? array() as $type ) {
			$long[ $type ] = $component['longText'] ?? '';
			$short[ $type ] = $component['shortText'] ?? '';
		}
	}
	if ( ( $short['country'] ?? '' ) !== $country ) {
		return null;
	}
	$route = $long['route'] ?? '';
	$number = $long['street_number'] ?? '';
	$street = in_array( $country, array( 'AT', 'BE', 'CH', 'CZ', 'DE', 'DK', 'ES', 'FI', 'IT', 'NL', 'NO', 'PL', 'PT', 'SE' ), true )
		? trim( "$route $number" ) : trim( "$number $route" );
	if ( '' === $route ) {
		$street = $long['premise'] ?? '';
	}
	if ( '' === $street ) {
		return null;
	}
	$states = WC()->countries->get_states( $country );
	$state = '';
	foreach ( array( 'administrative_area_level_1', 'administrative_area_level_2' ) as $level ) {
		$code = $short[ $level ] ?? '';
		$name = $long[ $level ] ?? '';
		if ( is_array( $states ) && $states ) {
			if ( isset( $states[ $code ] ) ) {
				$state = $code;
				break;
			}
			foreach ( $states as $wc_code => $wc_name ) {
				if ( $name && 0 === strcasecmp( remove_accents( $wc_name ), remove_accents( $name ) ) ) {
					$state = (string) $wc_code;
					break 2;
				}
			}
		} elseif ( false === $states && $name ) {
			$state = $name;
			break;
		}
	}
	$postcode = $long['postal_code'] ?? '';
	if ( 'US' === $country && $postcode && ! empty( $long['postal_code_suffix'] ) ) {
		$postcode .= '-' . $long['postal_code_suffix'];
	}
	return array(
		'address_1' => $street, 'address_2' => $long['subpremise'] ?? '',
		'city' => $long['postal_town'] ?? $long['locality'] ?? $long['sublocality_level_1'] ?? '',
		'state' => $state, 'postcode' => $postcode, 'country' => $country,
	);
}
