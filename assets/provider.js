/* SPDX-License-Identifier: GPL-3.0-or-later */
(() => {
	'use strict';
	const config = window.tenAddressSuggest;
	const registry = window.wc?.addressAutocomplete;
	if (!config || !registry?.registerAddressAutocompleteProvider) return;

	const types = ['billing', 'shipping'];
	const sessions = new Map();
	const choices = new Map();
	let lastInput = null;

	// Classic checkout uses underscores. Blocks use a hyphen after the form name.
	function field(type, name) {
		return document.getElementById(type + '_' + name) || document.getElementById(type + '-' + name);
	}

	function clear(type) {
		sessions.delete(type);
		for (const [id, choice] of choices) {
			if (choice.type === type) choices.delete(id);
		}
	}

	document.addEventListener('input', event => {
		for (const type of types) {
			if (event.target === field(type, 'address_1')) {
				lastInput = type;
				if (event.target.value.trim().length < 3) clear(type);
			}
		}
	}, true);
	document.addEventListener('change', event => {
		for (const type of types) {
			if (event.target === field(type, 'country')) clear(type);
		}
	}, true);

	async function post(url, data) {
		const response = await fetch(url, {
			method: 'POST', credentials: 'same-origin', cache: 'no-store',
			headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
		});
		if (!response.ok) throw new Error('Address lookup unavailable');
		return response.json();
	}

	function current(type, country, query) {
		const selected = field(type, 'country')?.value;
		const input = field(type, 'address_1');
		return (!selected || selected === country) && (!input || input.value.trim() === query);
	}

	registry.registerAddressAutocompleteProvider({
		id: 'ten-address-suggest',
		canSearch(country) {
			return Boolean(window.crypto?.randomUUID) && types.some(type => config[type].includes(country));
		},
		async search(query, country, type) {
			query = query.trim();
			if (!types.includes(type)) {
				// Some versions of Blocks omit the documented address type.
				type = types.find(t => document.activeElement === field(t, 'address_1') && field(t, 'address_1'))
					|| (lastInput && current(lastInput, country, query) && lastInput)
					|| types.find(t => field(t, 'address_1') && current(t, country, query));
			}
			if (!type || query.length < 3 || !config[type].includes(country)) return [];
			let session = sessions.get(type);
			if (!session || session.country !== country || Date.now() - session.started > 170000) {
				clear(type);
				session = { token: window.crypto.randomUUID(), country, sequence: 0, started: Date.now() };
				sessions.set(type, session);
			}
			const sequence = ++session.sequence;
			const fresh = () => sessions.get(type) === session && session.sequence === sequence && current(type, country, query);
			try {
				await new Promise(resolve => setTimeout(resolve, 160));
				if (!fresh()) return [];
				const rows = await post(config.searchUrl, { query, country, type, token: session.token });
				if (!fresh() || !Array.isArray(rows)) return [];
				for (const [id, choice] of choices) {
					if (choice.type === type) choices.delete(id);
				}
				return rows.map(row => {
					const id = session.token + '/' + row.id;
					choices.set(id, { type, country, session, sequence, query, row });
					return { id, label: row.label };
				});
			} catch {
				return [];
			}
		},
		async select(id) {
			// Blocks merges the result and calls Object.keys on it. Classic clears fields
			// for an empty object, so it needs null. Capture the form before it can change.
			const blocks = registry.isBlocksContext?.() || types.some(type => document.getElementById(type + '-address_1'));
			const noChange = blocks ? {} : null;
			const choice = choices.get(id);
			if (!choice) return noChange;
			const { type, country, session, sequence, query, row } = choice;
			const fresh = () => sessions.get(type) === session && session.sequence === sequence && current(type, country, query);
			if (!fresh()) return noChange;
			choices.delete(id);
			try {
				const address = await post(config.selectUrl, {
					id: row.id, proof: row.proof, expires: row.expires, type, country, token: session.token
				});
				if (!address || !fresh()) return noChange;
				const unit = field(type, 'address_2')?.value;
				if (unit) address.address_2 = unit;
				return address;
			} catch {
				return noChange;
			} finally {
				if (sessions.get(type) === session && session.sequence === sequence) clear(type);
			}
		}
	});
})();
