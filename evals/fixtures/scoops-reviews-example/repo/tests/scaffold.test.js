// Smoke tests for the scaffold the Code Factory starts from. Feature tests follow the same pattern:
// build the app in memory with createApp() and call app.inject(method, path, body).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { createStore } from '../lib/store.js';
import { html } from '../public/lib/ui.js';

test('health endpoint responds', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/health');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { ok: true });
});

test('unknown routes return 404 with an error message', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/does-not-exist');
  assert.equal(res.status, 404);
  assert.equal(res.body.error.code, 'NOT_FOUND');
  assert.match(res.body.error.message, /No route/);
});

test('store collections insert, filter, update and remove records', () => {
  const items = createStore().collection('items');
  const a = items.insert({ name: 'A', done: false });
  items.insert({ name: 'B', done: true });
  assert.ok(a.id);
  assert.equal(items.all({ done: false }).length, 1);
  assert.equal(items.update(a.id, { done: true }).done, true);
  assert.equal(items.remove(a.id), true);
  assert.equal(items.get(a.id), undefined);
});

test('html escapes interpolated values and nests its own results', () => {
  assert.equal(html`<b>${'<x>'}</b>`, '<b>&lt;x&gt;</b>');
  const items = ['<a>', 'b'].map(text => html`<li>${text}</li>`);
  assert.equal(html`<ul>${items}</ul>`, '<ul><li>&lt;a&gt;</li><li>b</li></ul>');
});
