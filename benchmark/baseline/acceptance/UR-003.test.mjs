// UR-003: an operations manager maintains the list of approvers; duplicates (ignoring case) are refused.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const BASE = process.env.BASE_URL;
const tag = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
async function call(method, path, body) {
  const res = await fetch(new URL(path, BASE), { method, headers: { 'content-type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, body: text ? JSON.parse(text) : null };
}

test('an added approver is listed', async () => {
  const added = await call('POST', '/api/approvers', { name: `Dana ${tag}` });
  assert.equal(added.status, 201);
  const listed = await call('GET', '/api/approvers');
  assert.equal(listed.status, 200);
  assert.ok(listed.body.some(a => a.name === `Dana ${tag}`));
});

test('a name that is already an approver, ignoring case, is refused', async () => {
  await call('POST', '/api/approvers', { name: `Eli ${tag}` });
  const again = await call('POST', '/api/approvers', { name: `ELI ${tag.toUpperCase()}` });
  assert.equal(again.status, 409);
  const listed = await call('GET', '/api/approvers');
  assert.equal(listed.body.filter(a => a.name.toLowerCase() === `eli ${tag}`).length, 1);
});
