import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import {
  renderAccountSummary,
  renderFlavorDetail,
  renderReviewList,
} from '../public/features/flavor-detail.js';

test('FR-006: flavor with two visible reviews (4 and 2) returns averageRating 3 and both reviews with authorEmail', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({
    name: 'Mint Chip',
    description: 'Cool and chocolatey',
    tags: ['mint', 'chocolate'],
  });
  const user1 = app.store.collection('users').insert({
    email: 'alice@example.com',
    passwordHash: 'x',
    isStaff: false,
  });
  const user2 = app.store.collection('users').insert({
    email: 'bob@example.com',
    passwordHash: 'x',
    isStaff: false,
  });
  app.store.collection('reviews').insert({
    flavorId: flavor.id,
    accountId: user1.id,
    rating: 4,
    text: 'Great!',
    status: 'visible',
  });
  app.store.collection('reviews').insert({
    flavorId: flavor.id,
    accountId: user2.id,
    rating: 2,
    text: 'Meh',
    status: 'visible',
  });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.averageRating, 3);
  assert.equal(res.body.reviews.length, 2);
  for (const review of res.body.reviews) {
    assert.ok('id' in review);
    assert.ok('rating' in review);
    assert.ok('text' in review);
    assert.ok('createdAt' in review);
  }
  const emails = res.body.reviews.map((r) => r.authorEmail).sort();
  assert.deepEqual(emails, ['alice@example.com', 'bob@example.com']);
});

test('FR-006: flavor with zero reviews returns averageRating null and empty reviews array', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({
    name: 'Vanilla',
    description: 'Classic',
    tags: [],
  });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.averageRating, null);
  assert.deepEqual(res.body.reviews, []);
});

test('FR-006: hidden review is excluded from the review list and from the average rating', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({
    name: 'Strawberry',
    description: 'Fruity',
    tags: ['fruit'],
  });
  const visibleUser = app.store.collection('users').insert({
    email: 'visible@example.com',
    passwordHash: 'x',
    isStaff: false,
  });
  const hiddenUser = app.store.collection('users').insert({
    email: 'hidden@example.com',
    passwordHash: 'x',
    isStaff: false,
  });
  const visibleReview = app.store.collection('reviews').insert({
    flavorId: flavor.id,
    accountId: visibleUser.id,
    rating: 5,
    text: 'Love it',
    status: 'visible',
  });
  const hiddenReview = app.store.collection('reviews').insert({
    flavorId: flavor.id,
    accountId: hiddenUser.id,
    rating: 1,
    text: 'Hidden comment',
    status: 'hidden',
  });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.averageRating, 5);
  assert.equal(res.body.reviews.length, 1);
  const ids = res.body.reviews.map((r) => r.id);
  assert.ok(ids.includes(visibleReview.id));
  assert.ok(!ids.includes(hiddenReview.id));
});

test('FR-006: unknown flavor id returns 404 with exact error message', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/flavors/does-not-exist');
  assert.equal(res.status, 404);
  assert.deepEqual(res.body, { error: 'Flavor not found' });
});

test('FR-006: response returns well under 2 seconds', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({
    name: 'Pistachio',
    description: 'Nutty',
    tags: ['nuts'],
  });
  const start = Date.now();
  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  const elapsed = Date.now() - start;
  assert.equal(res.status, 200);
  assert.ok(elapsed < 2000, `expected < 2000ms, got ${elapsed}ms`);
});

test('FR-006: flavor tags array and description pass through unchanged', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({
    name: 'Coffee',
    description: 'Bold and bitter, perfect for mornings',
    tags: ['coffee', 'bitter', 'dark'],
  });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.flavor.id, flavor.id);
  assert.equal(res.body.flavor.name, 'Coffee');
  assert.equal(res.body.flavor.description, 'Bold and bitter, perfect for mornings');
  assert.deepEqual(res.body.flavor.tags, ['coffee', 'bitter', 'dark']);
});

test('FR-006: average of visible ratings 4 and 2 is shown as exactly 3', async () => {
  const app = await createApp();
  const flavor = app.store.collection('flavors').insert({
    name: 'Chocolate',
    description: 'Rich',
    tags: [],
  });
  const u1 = app.store.collection('users').insert({ email: 'a@example.com', passwordHash: 'x', isStaff: false });
  const u2 = app.store.collection('users').insert({ email: 'b@example.com', passwordHash: 'x', isStaff: false });
  app.store.collection('reviews').insert({ flavorId: flavor.id, accountId: u1.id, rating: 4, text: '', status: 'visible' });
  app.store.collection('reviews').insert({ flavorId: flavor.id, accountId: u2.id, rating: 2, text: '', status: 'visible' });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.averageRating, 3);
});

// --- UI unit tests ---

test('FR-006: renderAccountSummary shows signed-in state with email and sign-out control', () => {
  const output = renderAccountSummary({ signedIn: true, email: 'carol@example.com', isStaff: false });
  assert.ok(output.includes('Signed in as carol@example.com'));
  assert.ok(output.includes('data-signout'));
  assert.ok(output.includes('Sign out'));
});

test('FR-006: renderAccountSummary shows Staff badge only when isStaff is true', () => {
  const staffOutput = renderAccountSummary({ signedIn: true, email: 'staff@example.com', isStaff: true });
  assert.ok(staffOutput.includes('class="badge'));
  assert.ok(staffOutput.includes('Staff'));

  const nonStaffOutput = renderAccountSummary({ signedIn: true, email: 'user@example.com', isStaff: false });
  assert.ok(!nonStaffOutput.includes('Staff'));
});

test('FR-006: renderAccountSummary shows signed-out state with sign up and sign in links', () => {
  const output = renderAccountSummary(undefined);
  assert.ok(output.includes('Not signed in'));
  assert.ok(output.includes('<a') && output.includes('Sign up'));
  assert.ok(output.includes('<a') && output.includes('Sign in'));
});

test('FR-006: renderFlavorDetail shows name, description, tags as chips, and back-to-catalog control', () => {
  const output = renderFlavorDetail(
    { id: 'f1', name: 'Mango', description: 'Tropical and sweet', tags: ['tropical', 'sweet'] },
    4,
    2
  );
  assert.ok(output.includes('Mango'));
  assert.ok(output.includes('Tropical and sweet'));
  assert.ok(output.includes('class="chip"') && output.includes('tropical'));
  assert.ok(output.includes('class="chip"') && output.includes('sweet'));
  assert.ok(output.includes('data-back-to-catalog'));
  assert.ok(output.includes('Back to catalog'));
});

test('FR-006: renderFlavorDetail shows "No ratings yet" when averageRating is null', () => {
  const output = renderFlavorDetail({ id: 'f1', name: 'Plain', description: 'Simple', tags: [] }, null, 0);
  assert.ok(output.includes('No ratings yet'));
});

test('FR-006: renderFlavorDetail shows the formatted average rating line, e.g. 3.0 star from 2 reviews', () => {
  const output = renderFlavorDetail({ id: 'f1', name: 'Vanilla', description: 'Simple', tags: [] }, 3, 2);
  assert.ok(output.includes('3.0 ★ from 2 reviews'));
});

test('FR-006: renderReviewList shows the empty state when there are no reviews', () => {
  const output = renderReviewList([]);
  assert.ok(output.includes('No reviews yet — be the first to share one'));
});

test('FR-006: renderReviewList shows each review\'s author, rating, text, date, and a reserved actions slot', () => {
  const review = {
    id: 'r1',
    rating: 5,
    text: 'Delicious!',
    authorEmail: 'reviewer@example.com',
    createdAt: new Date('2026-01-01T00:00:00.000Z').toISOString(),
  };
  const output = renderReviewList([review]);
  assert.ok(output.includes('reviewer@example.com'));
  assert.ok(output.includes('5 ★'));
  assert.ok(output.includes('Delicious!'));
  assert.ok(output.includes(`data-review-id="r1"`));
  assert.ok(output.includes(`data-review-actions="r1"`));
});
