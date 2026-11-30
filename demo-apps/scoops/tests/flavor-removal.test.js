import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import {
  confirmMessage,
  renderDeleteButton,
  renderErrorBanner,
} from '../public/features/flavor-removal.js';

async function makeUser(app, { isStaff }) {
  const user = app.store.collection('users').insert({
    email: `user-${Math.random().toString(36).slice(2)}@example.com`,
    passwordHash: hashPassword('whatever12'),
    isStaff,
  });
  const { token } = startSession(app.store, user.id);
  return { user, cookie: 'sid=' + token };
}

test('FR-011: staff deletes a flavor with reviews -> 200 {}, flavor and its reviews gone, other reviews untouched', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, { isStaff: true });

  const flavor = app.store.collection('flavors').insert({ name: 'Mint', description: 'Minty' });
  const otherFlavor = app.store.collection('flavors').insert({ name: 'Vanilla', description: 'Plain' });

  const r1 = app.store.collection('reviews').insert({ flavorId: flavor.id, accountId: 'acct-1', rating: 5, status: 'visible' });
  const r2 = app.store.collection('reviews').insert({ flavorId: flavor.id, accountId: 'acct-2', rating: 4, status: 'visible' });
  const otherReview = app.store.collection('reviews').insert({ flavorId: otherFlavor.id, accountId: 'acct-3', rating: 3, status: 'visible' });

  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});

  const remainingFlavors = app.store.collection('flavors').all();
  assert.ok(!remainingFlavors.find((f) => f.id === flavor.id));
  assert.ok(remainingFlavors.find((f) => f.id === otherFlavor.id));

  const remainingReviews = app.store.collection('reviews').all();
  assert.ok(!remainingReviews.find((r) => r.id === r1.id));
  assert.ok(!remainingReviews.find((r) => r.id === r2.id));
  assert.ok(remainingReviews.find((r) => r.id === otherReview.id));
});

test('FR-011: staff deletes a flavor with no reviews -> 200 {}, flavor gone, no error', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, { isStaff: true });

  const flavor = app.store.collection('flavors').insert({ name: 'Chocolate', description: 'Rich' });

  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});

  const remainingFlavors = app.store.collection('flavors').all();
  assert.ok(!remainingFlavors.find((f) => f.id === flavor.id));
});

test('FR-011: visitor not signed in -> 401 {error}', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({ name: 'Strawberry', description: 'Sweet' });

  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, {});

  assert.equal(res.status, 401);
  assert.equal(typeof res.body.error, 'string');
  assert.ok(res.body.error.length > 0);

  const remainingFlavors = app.store.collection('flavors').all();
  assert.ok(remainingFlavors.find((f) => f.id === flavor.id));
});

test('FR-011: signed-in non-staff account -> 403 {error}', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, { isStaff: false });
  const flavor = app.store.collection('flavors').insert({ name: 'Pistachio', description: 'Nutty' });

  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });

  assert.equal(res.status, 403);
  assert.equal(typeof res.body.error, 'string');
  assert.ok(res.body.error.length > 0);

  const remainingFlavors = app.store.collection('flavors').all();
  assert.ok(remainingFlavors.find((f) => f.id === flavor.id));
});

test('FR-011: nonexistent flavor id -> 404 {error}', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, { isStaff: true });

  const flavor = app.store.collection('flavors').insert({ name: 'Coffee', description: 'Bitter' });

  const res = await app.inject('DELETE', `/api/flavors/does-not-exist-123`, undefined, { cookie });

  assert.equal(res.status, 404);
  assert.equal(typeof res.body.error, 'string');
  assert.ok(res.body.error.length > 0);

  const remainingFlavors = app.store.collection('flavors').all();
  assert.ok(remainingFlavors.find((f) => f.id === flavor.id));
});

test('FR-011: nonexistent flavor id against an empty store -> 404 {error}', async () => {
  const app = await createApp();
  const { cookie } = await makeUser(app, { isStaff: true });

  const res = await app.inject('DELETE', `/api/flavors/some-unknown-id`, undefined, { cookie });

  assert.equal(res.status, 404);
  assert.equal(typeof res.body.error, 'string');
  assert.ok(res.body.error.length > 0);
});

test('FR-012: confirmMessage with reviewCount > 0 includes the warning and count', () => {
  assert.equal(
    confirmMessage(3),
    'Delete this flavor? Its 3 reviews will also be permanently deleted.'
  );
});

test('FR-012: confirmMessage with reviewCount of 0 returns plain confirmation', () => {
  assert.equal(confirmMessage(0), 'Delete this flavor?');
});

test('FR-012: confirmMessage with undefined reviewCount returns plain confirmation', () => {
  assert.equal(confirmMessage(undefined), 'Delete this flavor?');
});

test('FR-012: confirmMessage with null reviewCount returns plain confirmation', () => {
  assert.equal(confirmMessage(null), 'Delete this flavor?');
});

test('FR-012: confirmMessage with negative reviewCount returns plain confirmation', () => {
  assert.equal(confirmMessage(-1), 'Delete this flavor?');
});

test('FR-012: renderDeleteButton includes the delete data attribute, danger class, and Delete text', () => {
  const html = renderDeleteButton({ id: 'abc', reviewCount: 2 });
  assert.ok(html.includes('data-delete-flavor="abc"'));
  assert.ok(html.includes('class="btn danger small"'));
  assert.ok(html.includes('Delete'));
});

test('FR-012: renderErrorBanner includes error class and the exact failure message', () => {
  const message = 'Could not delete flavor — try again';
  const html = renderErrorBanner(message);
  assert.ok(html.includes('class="error"'));
  assert.ok(html.includes(message));
});
