// NFR-002: with 200 requests stored, listing them responds within 1 second.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}

test('listing 200 requests takes under a second', async () => {
  for (let n = 0; n < 200; n++) {
    const res = await call('POST', '/api/requests', { title: `Load ${n} ${tag}`, requester: 'Ana', priority: 'low' });
    assert.equal(res.status, 201);
  }
  const started = performance.now();
  const listed = await call('GET', '/api/requests');
  const seconds = (performance.now() - started) / 1000;
  assert.equal(listed.status, 200);
  assert.ok(listed.body.length >= 200);
  assert.ok(seconds < 1, `took ${seconds.toFixed(3)}s`);
});
