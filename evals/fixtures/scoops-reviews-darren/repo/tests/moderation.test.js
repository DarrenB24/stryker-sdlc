import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';

function getSetCookieHeader(res) {
  const headers = res.headers || {};
  return headers['set-cookie'] || headers['Set-Cookie'] || headers['Set-cookie'];
}

function extractCookieValue(setCookieHeader, name) {
  const value = Array.isArray(setCookieHeader) ? setCookieHeader.join(';') : setCookieHeader;
  if (!value) return undefined;
  const match = new RegExp(`${name}=([^;]*)`).exec(value);
  return match ? match[1] : undefined;
}

async function signup(app, overrides = {}) {
  const body = {
    email: 'member@example.com',
    password: 'password123',
    displayName: 'Member One',
    ...overrides,
  };
  const res = await app.inject('POST', '/api/auth/signup', body);
  const token = extractCookieValue(getSetCookieHeader(res), 'sid');
  return { res, token };
}

async function createStaffSession(app) {
  const { token } = await signup(app, { email: 'staff@scoops.test', displayName: 'Staffer' });
  return token;
}

async function createMemberSession(app) {
  const { token } = await signup(app, { email: 'member@example.com', displayName: 'Member One' });
  return token;
}

function insertReview(app, overrides = {}) {
  return app.store.collection('reviews').insert({
    flavorId: 'f1',
    memberId: 'm1',
    rating: 4,
    text: 'Great',
    status: 'visible',
    ...overrides,
  });
}

// --- AC-008.1: hide ---------------------------------------------------------

test('hide: staff hides a visible review with an optional reason', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, { reason: 'Inappropriate language' }, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { id: review.id, status: 'hidden' });

  const updated = app.store.collection('reviews').get(review.id);
  assert.equal(updated.status, 'hidden');
  assert.equal(updated.moderationReason, 'Inappropriate language');
  assert.ok(updated.moderatedBy);
  assert.ok(updated.moderatedAt);
  assert.ok(updated.updatedAt);
});

test('hide: without a reason stores moderationReason as null', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 200);
  const updated = app.store.collection('reviews').get(review.id);
  assert.equal(updated.moderationReason, null);
});

// --- AC-008.2: unhide --------------------------------------------------------

test('unhide: staff unhides a hidden review, returning it to visible', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'hidden' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/unhide`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { id: review.id, status: 'visible' });

  const updated = app.store.collection('reviews').get(review.id);
  assert.equal(updated.status, 'visible');
  assert.ok(updated.moderatedBy);
  assert.ok(updated.moderatedAt);
});

test('unhide: on a visible review returns 400 with a clear error', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'visible' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/unhide`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'This review is not currently hidden.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'visible');
});

// --- AC-008.3: remove --------------------------------------------------------

test('remove: staff removes a visible review permanently, optionally with a reason', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'visible' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/remove`, { reason: 'Spam' }, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, { id: review.id, status: 'removed' });

  const updated = app.store.collection('reviews').get(review.id);
  assert.equal(updated.status, 'removed');
  assert.equal(updated.moderationReason, 'Spam');
  assert.ok(updated.moderatedBy);
  assert.ok(updated.moderatedAt);
});

test('remove: staff removes a hidden review permanently', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'hidden' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/remove`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'removed');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'removed');
});

// --- AC-008.4: removal is permanent ------------------------------------------

test('hide: on an already-removed review returns 400 and leaves status unchanged', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'removed' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'This review has already been removed.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'removed');
});

test('unhide: on an already-removed review returns 400 and leaves status unchanged', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'removed' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/unhide`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'This review is not currently hidden.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'removed');
});

test('remove: on an already-removed review returns 400 and leaves status unchanged', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app, { status: 'removed' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/remove`, {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'This review has already been removed.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'removed');
});

// --- AC-008.5: non-staff is forbidden -----------------------------------------

test('hide: a signed-in non-staff member gets 403 and no change is made', async () => {
  const app = await createApp();
  const memberToken = await createMemberSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {}, { cookie: `sid=${memberToken}` });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Only staff can moderate reviews.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'visible');
});

test('unhide: a signed-in non-staff member gets 403 and no change is made', async () => {
  const app = await createApp();
  const memberToken = await createMemberSession(app);
  const review = insertReview(app, { status: 'hidden' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/unhide`, {}, { cookie: `sid=${memberToken}` });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Only staff can moderate reviews.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'hidden');
});

test('remove: a signed-in non-staff member gets 403 and no change is made', async () => {
  const app = await createApp();
  const memberToken = await createMemberSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/remove`, {}, { cookie: `sid=${memberToken}` });

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Only staff can moderate reviews.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'visible');
});

// --- No session -----------------------------------------------------------

test('hide: without a session cookie returns 401', async () => {
  const app = await createApp();
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, {});

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'You must be signed in.');
});

test('unhide: without a session cookie returns 401', async () => {
  const app = await createApp();
  const review = insertReview(app, { status: 'hidden' });

  const res = await app.inject('POST', `/api/reviews/${review.id}/unhide`, {});

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'You must be signed in.');
});

test('remove: without a session cookie returns 401', async () => {
  const app = await createApp();
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/remove`, {});

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'You must be signed in.');
});

// --- Unknown review id --------------------------------------------------------

test('hide: unknown review id returns 404', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);

  const res = await app.inject('POST', '/api/reviews/does-not-exist/hide', {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Review not found.');
});

test('unhide: unknown review id returns 404', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);

  const res = await app.inject('POST', '/api/reviews/does-not-exist/unhide', {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Review not found.');
});

test('remove: unknown review id returns 404', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);

  const res = await app.inject('POST', '/api/reviews/does-not-exist/remove', {}, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Review not found.');
});

// --- Reason length validation -------------------------------------------------

test('hide: a reason longer than 500 characters is rejected', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, { reason: 'x'.repeat(501) }, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Reason must be 500 characters or fewer.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'visible');
});

test('remove: a reason longer than 500 characters is rejected', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/remove`, { reason: 'x'.repeat(501) }, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Reason must be 500 characters or fewer.');
  assert.equal(app.store.collection('reviews').get(review.id).status, 'visible');
});

test('hide: a 500-character reason is accepted', async () => {
  const app = await createApp();
  const staffToken = await createStaffSession(app);
  const review = insertReview(app);

  const res = await app.inject('POST', `/api/reviews/${review.id}/hide`, { reason: 'x'.repeat(500) }, { cookie: `sid=${staffToken}` });

  assert.equal(res.status, 200);
  assert.equal(app.store.collection('reviews').get(review.id).moderationReason, 'x'.repeat(500));
});
