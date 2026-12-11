<?php
namespace TenAddressSuggest;

defined( 'ABSPATH' ) || exit;

add_filter( 'woocommerce_settings_tabs_array', function ( $tabs ) {
	$tabs[ ID ] = __( 'Address suggestions', 'ten-address-suggest' );
	return $tabs;
}, 50 );

add_action( 'woocommerce_settings_' . ID, function () {
	if ( ! current_user_can( 'manage_woocommerce' ) ) {
		return;
	}
	?>
	<h2><?php esc_html_e( 'Checkout address suggestions', 'ten-address-suggest' ); ?></h2>
	<p><?php esc_html_e( 'Enable Places API (New) on your own Google Cloud project with billing enabled. Google bills your project directly. Restrict the key to this API and, when available, your server’s fixed outbound IP.', 'ten-address-suggest' ); ?></p>
	<p><label for="ten-address-key"><?php esc_html_e( 'Google Places server API key', 'ten-address-suggest' ); ?></label><br>
	<input id="ten-address-key" type="password" class="regular-text" name="ten_address_key" autocomplete="new-password" maxlength="160" value=""></p>
	<?php if ( configured() ) : ?>
	<p><?php esc_html_e( 'A key is saved. Leave the field empty to keep it, or enter a replacement.', 'ten-address-suggest' ); ?></p>
	<label><input type="checkbox" name="ten_address_remove" value="1"> <?php esc_html_e( 'Remove the saved key', 'ten-address-suggest' ); ?></label>
	<?php endif; ?>
	<p><?php esc_html_e( 'After saving, enable address autocomplete under WooCommerce → Settings → General. While shoppers type, the store sends the address fragment and country to Google. Disclose this use in your store policies.', 'ten-address-suggest' ); ?></p>
	<?php wp_nonce_field( 'ten_address_settings', 'ten_address_settings_nonce' ); ?>
	<?php
} );

add_action( 'woocommerce_settings_save_' . ID, function () {
	if ( ! current_user_can( 'manage_woocommerce' ) || ! isset( $_POST['ten_address_settings_nonce'] ) ) {
		return;
	}
	check_admin_referer( 'ten_address_settings', 'ten_address_settings_nonce' );
	if ( isset( $_POST['ten_address_remove'] ) ) {
		delete_option( KEY_OPTION );
		return;
	}
	if ( ! isset( $_POST['ten_address_key'] ) || ! is_string( $_POST['ten_address_key'] ) ) {
		return;
	}
	// Validate the entire secret. Removing markup or escapes could silently change the key.
	$key = filter_var(
		wp_unslash( $_POST['ten_address_key'] ),
		FILTER_VALIDATE_REGEXP,
		array( 'options' => array( 'regexp' => '/^\s*(?:[A-Za-z0-9_-]{20,160}\s*)?$/D' ) )
	);
	if ( false === $key ) {
		\WC_Admin_Settings::add_error( __( 'The key contains unexpected characters or has an invalid length.', 'ten-address-suggest' ) );
		return;
	}
	$key = trim( $key, " \t\n\r\v\f" );
	if ( '' !== $key ) {
		update_option( KEY_OPTION, $key, false );
	}
} );
