<?php
// Standalone mapping checks. No WordPress installation or credentials are required.
define( 'ABSPATH', __DIR__ );
require dirname( __DIR__ ) . '/includes/places.php';
function WC() {
	return (object) array( 'countries' => new class {
		public function get_states( $country ) {
			return 'US' === $country ? array( 'NY' => 'New York' ) : array();
		}
	} );
}
function remove_accents( $value ) { return $value; }
function mapped( $country, $parts ) {
	$components = array();
	foreach ( $parts as $type => $value ) {
		$components[] = array( 'types' => array( $type ), 'shortText' => $value, 'longText' => $value );
	}
	return TenAddressSuggest\map_address( $components, $country );
}
$cases = array(
	array( 'US', array( 'country' => 'US', 'street_number' => '10', 'route' => 'Fifth Ave', 'administrative_area_level_1' => 'New York', 'postal_code' => '10001', 'postal_code_suffix' => '0001' ), array( 'state' => 'NY', 'postcode' => '10001-0001', 'address_1' => '10 Fifth Ave' ) ),
	array( 'DE', array( 'country' => 'DE', 'route' => 'Beispielweg', 'street_number' => '7' ), array( 'address_1' => 'Beispielweg 7' ) ),
	array( 'GB', array( 'country' => 'GB', 'premise' => 'Example Cottage', 'postal_town' => 'Bath' ), array( 'address_1' => 'Example Cottage', 'city' => 'Bath' ) ),
	array( 'FR', array( 'country' => 'US', 'route' => 'Example' ), null ),
	array( 'FR', array( 'country' => 'FR', 'locality' => 'Paris' ), null ),
);
foreach ( $cases as list( $country, $parts, $expected ) ) {
	$actual = mapped( $country, $parts );
	if ( null === $expected ? null !== $actual : array_diff_assoc( $expected, $actual ) ) {
		throw new RuntimeException( 'Address mapping mismatch for ' . $country );
	}
}
echo "Five address mapping cases passed.\n";
