import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { hashPassword, startSession } from '../lib/accounts.js';
import {
  CONFIRM_MESSAGE,
  renderStaffDeleteButton,
} from '../public/features/review-removal.js';

async function makeUser(app, { email, isStaff = false }) {
  return app.store.collection('users').insert({
    email,
    passwordHash: hashPassword('password123'),
    isStaff,
  });
}

function cookieFor(app, userId) {
  const { token } = startSession(app.store, userId);
  return { cookie: 'sid=' + token };
}

test('FR-015/NFR-003: DELETE /api/reviews/:id returns 401 when no session cookie is sent', async () => {
  const app = await createApp();
  const author = await makeUser(app, { email: 'author@example.com' });
  const review = app.store.collection('reviews').insert({
    flavorId: 'flavor-1',
    accountId: author.id,
    rating: 4,
    text: 'Great flavor',
    status: 'visible',
  });

  const res = await app.inject('DELETE', `/api/reviews/${review.id}`);

  assert.equal(res.status, 401);
  assert.deepEqual(res.body, { error: 'Not signed in' });
});

test('FR-015/FR-018: DELETE /api/reviews/:id returns 403 when caller is a different, non-staff member', async () => {
  const app = await createApp();
  const author = await makeUser(app, { email: 'author@example.com' });
  const other = await makeUser(app, { email: 'other@example.com' });
  const review = app.store.collection('reviews').insert({
    flavorId: 'flavor-1',
    accountId: author.id,
    rating: 4,
    text: 'Great flavor',
    status: 'visible',
  });

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${review.id}`,
    undefined,
    cookieFor(app, other.id)
  );

  assert.equal(res.status, 403);
  assert.deepEqual(res.body, { error: 'Not permitted to delete this review' });
});

test('FR-015/FR-018: DELETE /api/reviews/:id returns 404 for an unknown review id', async () => {
  const app = await createApp();
  const user = await makeUser(app, { email: 'someone@example.com' });

  const res = await app.inject(
    'DELETE',
    '/api/reviews/does-not-exist',
    undefined,
    cookieFor(app, user.id)
  );

  assert.equal(res.status, 404);
  assert.deepEqual(res.body, { error: 'Review not found' });
});

test('FR-015: DELETE /api/reviews/:id returns 200 {} when the author deletes their own visible review, and it is permanently removed', async () => {
  const app = await createApp();
  const author = await makeUser(app, { email: 'author@example.com' });
  const review = app.store.collection('reviews').insert({
    flavorId: 'flavor-1',
    accountId: author.id,
    rating: 5,
    text: 'Loved it',
    status: 'visible',
  });

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${review.id}`,
    undefined,
    cookieFor(app, author.id)
  );

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});
  assert.equal(app.store.collection('reviews').get(review.id), undefined);
});

test('FR-018: DELETE /api/reviews/:id returns 200 {} when staff deletes another member\'s hidden review, and it is permanently removed', async () => {
  const app = await createApp();
  const author = await makeUser(app, { email: 'author@example.com' });
  const staff = await makeUser(app, { email: 'staff@example.com', isStaff: true });
  const review = app.store.collection('reviews').insert({
    flavorId: 'flavor-1',
    accountId: author.id,
    rating: 1,
    text: 'Hidden review',
    status: 'hidden',
  });

  const res = await app.inject(
    'DELETE',
    `/api/reviews/${review.id}`,
    undefined,
    cookieFor(app, staff.id)
  );

  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});
  assert.equal(app.store.collection('reviews').get(review.id), undefined);
});

test('FR-019: CONFIRM_MESSAGE is the exact permanent-delete confirmation text', () => {
  assert.equal(CONFIRM_MESSAGE, 'Delete this review? This cannot be undone.');
});

test('FR-018: renderStaffDeleteButton returns a Delete button with data-delete-review for a staff session', () => {
  const review = { id: 'review-123' };
  const session = { signedIn: true, isStaff: true };

  const html = renderStaffDeleteButton(review, session);

  assert.ok(html.includes('data-delete-review="review-123"'));
  assert.ok(html.includes('Delete'));
});

test('FR-015/FR-018: renderStaffDeleteButton returns an empty string for a non-staff or missing session', () => {
  const review = { id: 'review-123' };

  assert.equal(renderStaffDeleteButton(review, { signedIn: true, isStaff: false }), '');
  assert.equal(renderStaffDeleteButton(review, undefined), '');
});

test('FR-018: renderStaffDeleteButton returns an empty string when review is missing an id', () => {
  const session = { signedIn: true, isStaff: true };

  assert.equal(renderStaffDeleteButton(undefined, session), '');
  assert.equal(renderStaffDeleteButton({}, session), '');
});
