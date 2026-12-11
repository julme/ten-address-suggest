const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { webcrypto } = require('node:crypto');

test('classic and block calls isolate sessions, preserve units, and reject stale selections', async () => {
	const fields = new Map();
	const listeners = {};
	const requests = [];
	const document = {
		getElementById: id => fields.get(id),
		addEventListener: (event, fn) => { listeners[event] = fn; }
	};
	for (const [prefix, country] of [['billing_', 'FR'], ['shipping-', 'US']]) {
		fields.set(prefix + 'address_1', { value: '123' });
		fields.set(prefix + 'country', { value: country });
		fields.set(prefix + 'address_2', { value: 'Unit B' });
	}
	let provider;
	const window = {
		crypto: webcrypto, tenAddressSuggest: { billing: ['FR'], shipping: ['US'], searchUrl: 'search', selectUrl: 'select' },
		wc: { addressAutocomplete: { registerAddressAutocompleteProvider: value => { provider = value; } } }
	};
	const fetch = async (url, options) => {
		const data = JSON.parse(options.body);
		requests.push({ url, ...data });
		return { ok: true, json: async () => url === 'search' ? [{ id: 'SamePlace', label: 'Example', proof: 'test', expires: 10 }] : { country: data.country, address_2: '' } };
	};
	runInNewContext(readFileSync(require.resolve('../assets/provider.js'), 'utf8'), { window, document, fetch, setTimeout });
	assert.equal(provider.canSearch('FR'), true);
	assert.equal(provider.canSearch('ZA'), false);
	document.activeElement = fields.get('shipping-address_1');
	const [billing, shipping] = await Promise.all([provider.search('123', 'FR', 'billing'), provider.search('123', 'US')]);
	assert.notEqual(billing[0].id, shipping[0].id);
	assert.equal((await provider.select(shipping[0].id)).address_2, 'Unit B');
	assert.equal(requests[2].token, requests[1].token);
	fields.get('billing_country').value = 'US';
	listeners.change({ target: fields.get('billing_country') });
	assert.equal(await provider.select(billing[0].id), null);
	assert.equal(requests.length, 3);
	fields.get('billing_country').value = 'FR';
	const old = provider.search('123', 'FR', 'billing');
	fields.get('billing_address_1').value = '1234';
	const latest = provider.search('1234', 'FR', 'billing');
	assert.equal((await old).length, 0);
	assert.equal((await latest).length, 1);
});
