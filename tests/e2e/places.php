<?php
// SPDX-License-Identifier: GPL-3.0-or-later
// Loaded as an MU plugin only in the isolated checkout fixture.
if ( ! defined( 'TEN_ADDRESS_E2E' ) || ! TEN_ADDRESS_E2E || 'local' !== wp_get_environment_type() ) {
    return;
}

add_filter( 'pre_wp_mail', '__return_true' );
// Suppress fixture emails during seeding. The WP-CLI integration test owns its HTTP fixtures.
if ( defined( 'WP_CLI' ) && WP_CLI ) {
    return;
}

add_filter( 'pre_http_request', function ( $pre, $args, $url ) {
    $host = wp_parse_url( $url, PHP_URL_HOST );
    $path = wp_parse_url( $url, PHP_URL_PATH );
    $log  = getenv( 'LOOKUP_LOG' );
    if ( 'places.googleapis.com' !== $host ) {
        if ( preg_match( '~address[-_/]?(autocomplete|suggest)~i', $path ) || 'api.stripe.com' === $host ) {
            file_put_contents( $log, 'unexpected-provider' . PHP_EOL, FILE_APPEND | LOCK_EX );
        }
        return $pre; // WordPress blocks external HTTP on this test server.
    }
    if ( 'synthetic-only-checkout-key' !== ( $args['headers']['X-Goog-Api-Key'] ?? '' ) ) {
        return new WP_Error( 'fixture_key', 'Unexpected key.' );
    }

    $status = 200;
    if ( 'POST' === $args['method'] && '/v1/places:autocomplete' === $path ) {
        file_put_contents( $log, 'search' . PHP_EOL, FILE_APPEND | LOCK_EX );
        $input   = json_decode( $args['body'], true );
        $country = $input['includedRegionCodes'][0];
        $query   = $input['input'];
        $body    = array( 'suggestions' => array() );
        if ( 'Timeout Road' === $query ) {
            return new WP_Error( 'fixture_timeout', 'Synthetic timeout.' );
        } elseif ( 'Invalid Key Road' === $query ) {
            $status = 403;
        } elseif ( 'Quota Road' === $query ) {
            $status = 429;
        } elseif ( 'Empty Road' !== $query ) {
            $label = 'fr' === $country ? '10 Rue Exemple, Paris' : '20 Fifth Avenue, New York';
            $body['suggestions'][] = array( 'placePrediction' => array(
                'placeId' => 'Detail Road' === $query ? 'detail_timeout' : $country,
                'text'    => array( 'text' => $label ),
            ) );
        }
    } elseif ( 'GET' === $args['method'] && in_array( $path, array( '/v1/places/fr', '/v1/places/us', '/v1/places/detail_timeout' ), true ) ) {
        file_put_contents( $log, 'select' . PHP_EOL, FILE_APPEND | LOCK_EX );
        if ( '/v1/places/detail_timeout' === $path ) {
            return new WP_Error( 'fixture_timeout', 'Synthetic detail timeout.' );
        }
        $fields = '/v1/places/fr' === $path
            ? array( 'country' => 'FR', 'street_number' => '10', 'route' => 'Rue Exemple', 'locality' => 'Paris', 'postal_code' => '75001' )
            : array( 'country' => 'US', 'street_number' => '20', 'route' => 'Fifth Avenue', 'locality' => 'New York', 'postal_code' => '10001', 'administrative_area_level_1' => 'NY' );
        $body = array( 'addressComponents' => array() );
        foreach ( $fields as $type => $value ) {
            $body['addressComponents'][] = array( 'types' => array( $type ), 'shortText' => $value, 'longText' => $value );
        }
    } else {
        return new WP_Error( 'fixture_url', 'Unexpected Places route.' );
    }
    return array(
        'response' => array( 'code' => $status ),
        'body'     => wp_json_encode( $body ),
        'headers'  => array(),
        'cookies'  => array(),
    );
}, 1, 3 );
