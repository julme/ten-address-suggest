// SPDX-License-Identifier: GPL-3.0-or-later
const { test, expect } = require('playwright/test');
const { execFileSync } = require('node:child_process');
const { readFileSync, writeFileSync } = require('node:fs');
const path = require('node:path');

const origin = 'http://127.0.0.1:8080';
const classic = process.env.CHECKOUT_TYPE === 'classic';
const routePattern = /\/ten-address-suggest\/v1\/(search|select)(?:\?|$)/;
const selectionPattern = /\/ten-address-suggest\/v1\/select(?:\?|$)/;
const fixtureKey = 'synthetic-only-checkout-key';
const shipping = { country: 'FR', address_1: '10 Rue Exemple', address_2: 'Unit A', city: 'Paris', postcode: '75001' };
const billing = { country: 'US', address_1: '20 Fifth Avenue', address_2: 'Unit B', city: 'New York', postcode: '10001', state: 'NY' };

test.use({ channel: 'chrome', baseURL: origin, serviceWorkers: 'block' });
test.setTimeout(90000);

function field(page, type, name) {
    return page.locator(`#${type}${classic ? '_' : '-'}${name}`);
}

async function openCheckout(page) {
    // The form-based add-to-cart notice can take focus mid-query in Checkout 10.3.
    // Use the shopper's cookie jar and verify the actual cart before opening checkout.
    const endpoint = '/wp-json/wc/store/v1/cart';
    const cart = await page.request.get(endpoint);
    await expect(cart).toBeOK();
    const nonce = cart.headers().nonce;
    expect(nonce).toBeTruthy();
    const id = Number(process.env.PRODUCT_ID);
    const added = await page.request.post(endpoint + '/add-item', {
        headers: { Nonce: nonce },
        data: { id, quantity: 1 },
    });
    await expect(added).toBeOK();
    expect((await added.json()).items).toMatchObject([{ id, quantity: 1 }]);
    await page.goto('/checkout/');
    if (classic) {
        await page.locator('#ship-to-different-address-checkbox').check();
    } else {
        await page.getByRole('checkbox', { name: /use same address for billing/i }).uncheck();
    }
    await expect(field(page, 'billing', 'address_1')).toBeVisible();
    await expect(field(page, 'shipping', 'address_1')).toBeVisible();
    expect(await page.content()).not.toContain(fixtureKey);
    const ids = await page.evaluate(() => Object.keys(window.wc.addressAutocomplete.providers));
    expect(ids).toContain('ten-address-suggest');
    expect(ids).not.toContain('woocommerce_payments');
}

async function prepareAddress(page, type, address) {
    // Classic checkout may hide its native select behind SelectWoo.
    await field(page, type, 'country').selectOption(address.country, { force: true });
    await field(page, type, 'first_name').fill('Test');
    await field(page, type, 'last_name').fill('Shopper');
    if (!classic) {
        const toggle = page.locator(`#${type}-fields .wc-block-components-address-form__address_2-toggle`);
        if (await toggle.isVisible()) await toggle.click();
    }
    await field(page, type, 'address_2').fill(address.address_2);
}

async function suggestion(page, type, query, expected) {
    // Blocks reattaches the street input at the third character to disable browser autofill.
    const street = field(page, type, 'address_1');
    await street.pressSequentially(query, { delay: 32 });
    await expect(street).toHaveValue(query);
    const list = page.locator('.suggestions-list:visible');
    await expect(list).toHaveCount(1);
    const option = list.getByRole('option');
    await expect(option).toHaveCount(1);
    await expect(option).toContainText(expected.address_1);
    // Classic checkout keeps the other form's hidden attribution in the DOM.
    const footer = page.locator('.suggestions-list:visible ~ .woocommerce-address-autocomplete-branding');
    await expect(footer.getByText('Google Maps', { exact: true })).toBeVisible();
    return option;
}

async function selectBlockBilling(page, option, expected) {
    await option.click();
    const postcode = field(page, 'billing', 'postcode');
    await expect(postcode).toHaveValue(expected.postcode);

    // Blocks can try to sync the US state before the new address clears validation.
    // Leaving the postcode then flushes the pending changes through WooCommerce itself.
    await expect.poll(() => page.evaluate(keys => {
        const validation = window.wp.data.select('wc/store/validation');
        return keys.filter(key => validation.getValidationError(`billing_${key}`));
    }, Object.keys(expected)), { message: 'Invalid billing fields after address selection' }).toEqual([]);
    await postcode.press('Tab');
}

async function suggest(page, type, query, expected) {
    await prepareAddress(page, type, expected);
    const option = await suggestion(page, type, query, expected);
    if (!classic && type === 'billing') {
        // Listen before the click so we catch both immediate and focusout updates.
        const [updated] = await Promise.all([
            page.waitForResponse(response => {
                if (!/\/wc\/store\/v1\/(batch|cart\/update-customer)(?:\?|$)/.test(response.url())) return false;
                const request = response.request();
                if (request.method() !== 'POST') return false;
                const data = request.postDataJSON();
                const updates = data.requests ? data.requests.map(item => item.body) : [data];
                return updates.some(body => body?.billing_address?.postcode === expected.postcode);
            }, { timeout: 15000 }),
            selectBlockBilling(page, option, expected),
        ]);
        expect(updated.ok()).toBe(true);
        const cart = await updated.json();
        const results = cart.responses ? cart.responses.map(item => item.body) : [cart];
        expect(results).toContainEqual(expect.objectContaining({
            billing_address: expect.objectContaining({ country: expected.country, postcode: expected.postcode }),
        }));
    } else {
        await option.click();
    }
    for (const [name, value] of Object.entries(expected)) {
        await expect(field(page, type, name)).toHaveValue(value);
    }
}

async function submit(page, expected) {
    await page.locator(classic ? '#billing_email' : '#email').fill('checkout@example.test');
    await page.locator(classic ? '#place_order' : '.wc-block-components-checkout-place-order-button').click();
    await expect(page).toHaveURL(/\/order-received\/\d+/, { timeout: 30000 });
    const id = page.url().match(/\/order-received\/(\d+)/)[1];
    const result = execFileSync('php', [
        process.env.WP_PHAR, `--path=${process.env.WP_ROOT}`, 'eval-file',
        path.join(__dirname, 'store.php'), 'order', id,
    ], { encoding: 'utf8' });
    expect(JSON.parse(result)).toMatchObject({ ...expected, payment: 'cod' });
}

// Compare browser calls to server-side HTTP events, without saving keys or session tokens.
const checkout = test.extend({
    lookups: async ({ page }, use, testInfo) => {
        const calls = [];
        const violations = [];
        const events = () => readFileSync(process.env.LOOKUP_LOG, 'utf8').split('\n').filter(Boolean);
        const start = events().length;
        await page.route('**/*', route => {
            const url = new URL(route.request().url());
            if (url.origin === origin) return route.continue();
            if (/address[-_/]?(autocomplete|suggest)|places\.googleapis\.com|api\.stripe\.com/i.test(url.href)) {
                violations.push(url.hostname);
            }
            return route.abort();
        });
        page.on('request', request => {
            const url = request.url();
            const body = request.postData() || '';
            if ((url + body + JSON.stringify(request.headers())).includes(fixtureKey)) {
                violations.push('key exposed in a browser request');
            }
            const match = routePattern.exec(url);
            if (match) {
                const { type, country, token } = request.postDataJSON();
                calls.push({ action: match[1], type, country, token });
            }
        });
        await openCheckout(page);
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        await use(calls);
        const server = events().slice(start);
        const browser = calls.map(({ action, type, country }) => ({ action, type, country }));
        writeFileSync(testInfo.outputPath('lookup-traffic.json'), JSON.stringify({ browser, server, violations }, null, 2));
        expect(violations).toEqual([]);
        expect(errors).toEqual([]);
        expect(server).toEqual(calls.map(call => call.action));
    },
});

checkout('saves distinct addresses and units with exactly one lookup pair per form', async ({ page, lookups }) => {
    await suggest(page, 'shipping', '10 Rue', shipping);
    await suggest(page, 'billing', '20 Fif', billing);
    await submit(page, { shipping, billing });
    expect(lookups.map(({ action, type, country }) => [action, type, country])).toEqual([
        ['search', 'shipping', 'FR'], ['select', 'shipping', 'FR'],
        ['search', 'billing', 'US'], ['select', 'billing', 'US'],
    ]);
    expect(lookups[0].token).toBeTruthy();
    expect(lookups[0].token).toBe(lookups[1].token);
    expect(lookups[2].token).toBe(lookups[3].token);
    expect(lookups[0].token).not.toBe(lookups[2].token);
});

checkout('drops a pending result after changing country', async ({ page, lookups }) => {
    const input = field(page, 'shipping', 'address_1');
    const country = field(page, 'shipping', 'country');
    await expect(country).toHaveValue('FR');
    // Hold a real REST reply until the shopper has switched the form to the US.
    await page.route(routePattern, async route => {
        const response = await route.fetch();
        await country.selectOption('US', { force: true });
        await route.fulfill({ response });
    }, { times: 1 });
    const reply = page.waitForResponse(routePattern);
    await input.fill('10 Rue');
    await (await reply).finished();
    await expect(country).toHaveValue('US');
    await expect(page.getByText('10 Rue Exemple, Paris')).toHaveCount(0);
    await input.fill('20 Fif');
    await expect(page.locator('.suggestions-list:visible')).toContainText('20 Fifth Avenue');
    expect(lookups.map(call => call.country)).toEqual(['FR', 'US']);
    expect(lookups[1].token).not.toBe(lookups[0].token);
});

checkout('allows a manual order after empty results, invalid key, quota and timeout', async ({ page, lookups }) => {
    const manual = { ...shipping, address_1: 'Timeout Road' };
    const invoice = { ...shipping, address_1: 'Empty Road', address_2: 'Unit C' };
    for (const [type, address] of [['shipping', manual], ['billing', invoice]]) {
        await prepareAddress(page, type, address);
        const input = field(page, type, 'address_1');
        const queries = type === 'shipping' ? ['Invalid Key Road', 'Quota Road', 'Timeout Road'] : ['Empty Road'];
        for (const query of queries) {
            const reply = page.waitForResponse(routePattern);
            await input.fill(query);
            const response = await reply;
            expect(response.status()).toBe(query === 'Empty Road' ? 200 : 503);
            expect(await response.text()).not.toContain(fixtureKey);
            await expect(input).toHaveValue(query);
            await expect(input).toBeEditable();
            await expect(page.locator('.suggestions-list:visible')).toHaveCount(0);
        }
        await field(page, type, 'city').fill(address.city);
        await field(page, type, 'postcode').fill(address.postcode);
    }
    await submit(page, { shipping: manual, billing: invoice });
    expect(lookups.map(call => call.action)).toEqual(Array(4).fill('search'));
});

checkout('preserves manual addresses after failed details by click and Enter', async ({ page, lookups }) => {
    const manual = { ...shipping, address_1: 'Detail Road', city: 'Lyon', postcode: '69001' };
    const invoice = { ...manual, address_2: 'Unit C', city: 'Lille', postcode: '59000' };
    for (const [type, address] of [['shipping', manual], ['billing', invoice]]) {
        await prepareAddress(page, type, address);
        await field(page, type, 'city').fill(address.city);
        await field(page, type, 'postcode').fill(address.postcode);
        const option = await suggestion(page, type, address.address_1, shipping);
        const input = field(page, type, 'address_1');
        const reply = page.waitForResponse(selectionPattern);
        if (type === 'shipping') {
            await option.click();
        } else {
            await input.press('ArrowDown');
            await input.press('Enter');
        }
        const response = await reply;
        expect(response.status()).toBe(503);
        expect(await response.text()).not.toContain(fixtureKey);
        await expect(page.locator('.suggestions-list:visible')).toHaveCount(0);
        await expect(input).toBeEditable();
        for (const [name, value] of Object.entries(address)) {
            await expect(field(page, type, name)).toHaveValue(value);
        }
    }
    await submit(page, { shipping: manual, billing: invoice });
    expect(lookups.map(call => [call.action, call.type])).toEqual([
        ['search', 'shipping'], ['select', 'shipping'],
        ['search', 'billing'], ['select', 'billing'],
    ]);
});

checkout('ignores selected details when the country changes in flight', async ({ page, lookups }) => {
    await prepareAddress(page, 'shipping', shipping);
    const option = await suggestion(page, 'shipping', '10 Rue', shipping);
    const country = field(page, 'shipping', 'country');
    await page.route(selectionPattern, async route => {
        const response = await route.fetch();
        await country.selectOption('US', { force: true });
        await route.fulfill({ response });
    }, { times: 1 });
    const [reply] = await Promise.all([page.waitForResponse(selectionPattern), option.click()]);
    expect(reply.ok()).toBe(true);
    expect(await reply.json()).toMatchObject({ country: 'FR', address_1: shipping.address_1 });
    await expect(page.locator('.suggestions-list:visible')).toHaveCount(0);
    await expect(country).toHaveValue('US');
    const street = field(page, 'shipping', 'address_1');
    await expect(street).toHaveValue('10 Rue');
    await expect(street).toBeEditable();
    await expect(field(page, 'shipping', 'address_2')).toHaveValue(shipping.address_2);
    await expect(field(page, 'shipping', 'city')).toHaveValue('');
    await expect(field(page, 'shipping', 'postcode')).toHaveValue('');
    expect(lookups.map(call => [call.action, call.country])).toEqual([['search', 'FR'], ['select', 'FR']]);
});
