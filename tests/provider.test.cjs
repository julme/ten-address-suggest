const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { webcrypto } = require('node:crypto');

test('Block calls isolate sessions, preserve units, and reject stale selections', async () => {
	const fields = new Map();
	const listeners = {};
	const requests = [];
	const document = {
		getElementById: id => fields.get(id),
		addEventListener: (event, fn) => { listeners[event] = fn; }
	};
	for (const [prefix, country] of [['billing-', 'FR'], ['shipping-', 'US']]) {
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
	fields.get('billing-country').value = 'US';
	listeners.change({ target: fields.get('billing-country') });
	assert.deepEqual(Object.keys(await provider.select(billing[0].id)), []);
	assert.equal(requests.length, 3);
	fields.get('billing-country').value = 'FR';
	const old = provider.search('123', 'FR', 'billing');
	fields.get('billing-address_1').value = '1234';
	const latest = provider.search('1234', 'FR', 'billing');
	assert.equal((await old).length, 0);
	assert.equal((await latest).length, 1);
});

for (const blocks of [false, true]) {
	test(`${blocks ? 'Block' : 'Classic'} checkout ignores obsolete and failed selections`, async () => {
		const prefix = blocks ? 'billing-' : 'billing_';
		const street = { value: '123' };
		const country = { value: 'FR' };
		const fields = { [prefix + 'address_1']: street, [prefix + 'country']: country };
		const document = { getElementById: id => fields[id], addEventListener() {} };
		let provider;
		const window = {
			crypto: webcrypto, tenAddressSuggest: { billing: ['FR'], searchUrl: 'search', selectUrl: 'select' },
			wc: { addressAutocomplete: {
				isBlocksContext: () => blocks,
				registerAddressAutocompleteProvider: value => { provider = value; }
			} }
		};
		let selections = 0;
		const fetch = async url => {
			if (url === 'search') return { ok: true, json: async () => [{ id: 'place' }] };
			selections++;
			if (selections === 1) return { ok: false, status: 503 };
			country.value = 'US';
			return { ok: true, json: async () => ({ country: 'FR', city: 'Paris' }) };
		};
		runInNewContext(readFileSync(require.resolve('../assets/provider.js'), 'utf8'), { window, document, fetch, setTimeout });
		async function expectNoChange(id) {
			const result = await provider.select(id);
			if (blocks) assert.deepEqual(Object.keys(result), []);
			else assert.equal(result, null);
		}
		const [first] = await provider.search('123', 'FR', 'billing');
		street.value = '1234';
		await expectNoChange(first.id); // The shopper has edited the street.
		assert.equal(selections, 0);
		street.value = '123';
		await expectNoChange(first.id); // Details return HTTP 503.
		await expectNoChange(first.id); // The failed selection is no longer available.
		assert.equal(selections, 1);
		const [second] = await provider.search('123', 'FR', 'billing');
		await expectNoChange(second.id); // The country changed during the request.
		assert.equal(selections, 2);
	});
}
