import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import { canHideReview, renderHideAction, CONFIRM_MESSAGE } from '../public/features/review-hiding.js';

async function makeUser(app, { email, isStaff }) {
  return app.store.collection('users').insert({
    email,
    passwordHash: hashPassword('x'),
    isStaff,
  });
}

async function makeReview(app, overrides = {}) {
  return app.store.collection('reviews').insert({
    flavorId: 'f1',
    accountId: 'u1',
    rating: 5,
    text: 'great stuff',
    status: 'visible',
    ...overrides,
  });
}

test('FR-017: staff hides a visible review -> 200 and status becomes hidden', async () => {
  const app = await createApp();
  const staff = await makeUser(app, { email: 'staff@example.com', isStaff: true });
  const review = await makeReview(app);
  const { token } = startSession(app.store, staff.id);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, { cookie: 'sid=' + token });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.status, 'hidden');
  assert.equal(res.body.review.id, review.id);
});

test('FR-017: hiding an already-hidden review again is idempotent (no change)', async () => {
  const app = await createApp();
  const staff = await makeUser(app, { email: 'staff2@example.com', isStaff: true });
  const review = await makeReview(app);
  const { token } = startSession(app.store, staff.id);
  const headers = { cookie: 'sid=' + token };

  const first = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, headers);
  assert.equal(first.status, 200);
  assert.equal(first.body.review.status, 'hidden');
  const firstUpdatedAt = first.body.review.updatedAt;

  const second = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, headers);
  assert.equal(second.status, 200);
  assert.equal(second.body.review.status, 'hidden');
  assert.equal(second.body.review.updatedAt, firstUpdatedAt);
});

test('FR-017: not signed in -> 401', async () => {
  const app = await createApp();
  const review = await makeReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {});

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign in required');
});

test('FR-017: signed in but not staff -> 403', async () => {
  const app = await createApp();
  const nonStaff = await makeUser(app, { email: 'plain@example.com', isStaff: false });
  const review = await makeReview(app);
  const { token } = startSession(app.store, nonStaff.id);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, { cookie: 'sid=' + token });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff only');
});

test('FR-017: unknown review id -> 404', async () => {
  const app = await createApp();
  const staff = await makeUser(app, { email: 'staff3@example.com', isStaff: true });
  const { token } = startSession(app.store, staff.id);

  const res = await app.inject('POST', '/api/reviews/does-not-exist/hide', {}, { cookie: 'sid=' + token });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Review not found');
});

test('FR-017: other review fields are unchanged after hiding', async () => {
  const app = await createApp();
  const staff = await makeUser(app, { email: 'staff4@example.com', isStaff: true });
  const review = await makeReview(app, {
    flavorId: 'f-xyz',
    accountId: 'acct-abc',
    rating: 4,
    text: 'original review text',
  });
  const { token } = startSession(app.store, staff.id);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, { cookie: 'sid=' + token });

  assert.equal(res.status, 200);
  assert.equal(res.body.review.rating, 4);
  assert.equal(res.body.review.text, 'original review text');
  assert.equal(res.body.review.flavorId, 'f-xyz');
  assert.equal(res.body.review.accountId, 'acct-abc');
});

test('FR-019: CONFIRM_MESSAGE matches the required confirmation text', () => {
  assert.equal(CONFIRM_MESSAGE, 'Hide this review? It cannot later be un-hidden.');
});

test('FR-019/FR-017: canHideReview returns true only for a staff session', () => {
  assert.equal(canHideReview({ isStaff: true }), true);
  assert.equal(canHideReview({ isStaff: false }), false);
  assert.equal(canHideReview(undefined), false);
  assert.equal(canHideReview(null), false);
});

test('FR-019: renderHideAction includes the review id attribute and Hide text', () => {
  const output = renderHideAction({ id: 'r1' });
  assert.ok(output.includes('data-hide-review="r1"'));
  assert.ok(output.includes('Hide'));
});
