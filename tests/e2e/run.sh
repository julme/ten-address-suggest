#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Each GitHub-hosted job owns a fresh MySQL service and a disposable WordPress tree.
set -euo pipefail

[[ ${GITHUB_ACTIONS:-} == true && ${MYSQL_PORT:-} =~ ^[0-9]+$ ]] || {
    echo "This runner requires the checkout workflow's disposable database." >&2
    exit 1
}
reports="$RUNNER_TEMP/reports"
origin=http://127.0.0.1:8080
mkdir -p "$reports"
export WP_ROOT="$RUNNER_TEMP/wordpress"
export WP_PHAR="$RUNNER_TEMP/wp-cli.phar"
export NODE_PATH="$RUNNER_TEMP/browser/node_modules"
export LOOKUP_LOG="$RUNNER_TEMP/lookup-events"
mkdir "$WP_ROOT"
touch "$LOOKUP_LOG"

site_wp() {
    php "$WP_PHAR" --path="$WP_ROOT" "$@"
}

fetch_verified() {
    local url=$1 file=$2 digest=$3
    curl --fail --silent --show-error --location --retry 3 --max-time 120 "$url" -o "$file"
    printf '%s  %s\n' "$digest" "$file" | sha256sum --check -
}

install_upstream() {
    local repo=$1 slug=$2 tag=$3 digest=$4
    local file="$RUNNER_TEMP/$slug.zip"
    fetch_verified "https://github.com/$repo/releases/download/$tag/$slug.zip" "$file" "$digest"
    site_wp plugin install "$file" --activate
    site_wp plugin is-active "$slug"
    test "$(site_wp plugin get "$slug" --field=version)" = "$tag"
}

(cd "$RUNNER_TEMP/candidate" && sha256sum --check ./*.zip.sha256)
fetch_verified https://github.com/wp-cli/wp-cli/releases/download/v3.0.1/wp-cli-3.0.1.phar \
    "$WP_PHAR" 9fa301a5a49818abc77f5a0c70656978487cefc53150c1abc3ac2562d733a161
npm install --prefix "$RUNNER_TEMP/browser" --no-save --ignore-scripts --no-audit --no-fund playwright@1.66.0
site_wp core download --version="$WP_VERSION"
site_wp config create --dbhost="127.0.0.1:$MYSQL_PORT" --dbname=checkout_test \
    --dbuser=checkout --dbpass=checkout --skip-check
# Configure the disposable tree explicitly, including the port used by Chrome.
site_wp config set TEN_ADDRESS_E2E true --raw
site_wp config set WP_ENVIRONMENT_TYPE local
site_wp config set DISABLE_WP_CRON true --raw
site_wp config set WP_HTTP_BLOCK_EXTERNAL true --raw
site_wp config set WP_SITEURL "$origin"
site_wp config set WP_HOME "$origin"
site_wp core install --url="$origin" --title=Checkout \
    --admin_user=fixture --admin_email=fixture@example.test --admin_password="$(openssl rand -hex 24)" --skip-email
site_wp eval-file "$PWD/tests/e2e/store.php" verify
site_wp core version | tee "$reports/wordpress.txt"
install_upstream woocommerce/woocommerce woocommerce "$WC_VERSION" "$WC_DIGEST"
if [[ $PAYMENTS_VERSION != off ]]; then
    install_upstream Automattic/woocommerce-payments woocommerce-payments "$PAYMENTS_VERSION" "$PAYMENTS_DIGEST"
fi
site_wp plugin install "$RUNNER_TEMP"/candidate/ten-address-suggest-*.zip --activate
site_wp plugin is-active ten-address-suggest
site_wp rewrite structure '/%postname%/'
site_wp plugin list --fields=name,status,version | tee "$reports/plugins.txt"
mkdir -p "$WP_ROOT/wp-content/mu-plugins"
cp tests/e2e/places.php "$WP_ROOT/wp-content/mu-plugins/test-places.php"
site_wp eval-file "$PWD/tests/e2e/store.php" seed
site_wp eval-file "$PWD/tests/places-wp-cli.php" | tee "$reports/integration.txt"
PRODUCT_ID=$(site_wp option get ten_address_e2e_product)
export PRODUCT_ID
checkout_id=$(site_wp option get woocommerce_checkout_page_id)
php "$WP_PHAR" --path="$WP_ROOT" server --host=127.0.0.1 --port=8080 > "$RUNNER_TEMP/server.log" 2>&1 &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT
curl -fs --retry 10 --retry-connrefused --retry-delay 1 --max-time 15 "$origin/" -o /dev/null || {
    echo "The disposable checkout server did not become ready." >&2
    exit 1
}

# Test WooCommerce's generated block page before switching that same page to the shortcode.
failed=0
for checkout in block classic; do
    if [[ $checkout == classic ]]; then
        site_wp post update "$checkout_id" --post_content='[woocommerce_checkout]'
    fi
    CHECKOUT_TYPE="$checkout" node "$NODE_PATH/playwright/cli.js" test tests/e2e/checkout.spec.cjs \
        --workers=1 --reporter=list --trace=retain-on-failure --output="$reports/$checkout" \
        | tee "$reports/$checkout.txt" || failed=1
done
exit "$failed"
