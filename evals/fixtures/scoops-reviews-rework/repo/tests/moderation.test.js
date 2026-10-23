import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createApp } from '../server.js';
import { renderAccessDenied, renderModerationTable } from '../public/features/moderation.js';

const STAFF_EMAIL = 'staff@example.com';
const allowlistPath = path.join(
  os.tmpdir(),
  `moderation-staff-allowlist-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2)}.json`
);
fs.writeFileSync(allowlistPath, JSON.stringify([STAFF_EMAIL]));
const previousEnv = process.env.STAFF_ALLOWLIST_FILE;
process.env.STAFF_ALLOWLIST_FILE = allowlistPath;

test.after(() => {
  if (previousEnv === undefined) delete process.env.STAFF_ALLOWLIST_FILE;
  else process.env.STAFF_ALLOWLIST_FILE = previousEnv;
  fs.rmSync(allowlistPath, { force: true });
});

function extractSid(res) {
  const raw = res.headers['set-cookie'] ?? res.headers['Set-Cookie'];
  const cookieStr = Array.isArray(raw) ? raw[0] : raw;
  const match = /sid=([^;]+)/.exec(cookieStr ?? '');
  return match ? match[1] : '';
}

async function signupMember(app, email, displayName, password = 'password123') {
  const res = await app.inject('POST', '/api/auth/signup', { email, password, displayName });
  assert.equal(res.status, 201, `signup failed for ${email}: ${JSON.stringify(res.body)}`);
  const sid = extractSid(res);
  return { member: res.body.member, cookie: `sid=${sid}` };
}

function insertFlavor(app, overrides = {}) {
  return app.store.collection('flavors').insert({
    name: 'Vanilla Bean',
    description: 'Classic vanilla',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
    ...overrides,
  });
}

async function submitReview(app, cookie, flavorId, rating, text) {
  const res = await app.inject('POST', '/api/reviews', { flavorId, rating, text }, { cookie });
  assert.equal(res.status, 201, `review submit failed: ${JSON.stringify(res.body)}`);
  return res.body.review;
}

async function setupStaffAndFlavor(app) {
  const staff = await signupMember(app, STAFF_EMAIL, 'StaffPerson');
  const flavor = insertFlavor(app);
  return { staff, flavor };
}

// ---------- GET /api/moderation/reviews ----------

test('GET /api/moderation/reviews returns 403 when signed out', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/moderation/reviews');
  assert.equal(res.status, 403);
  assert.ok(res.body.error);
});

test('GET /api/moderation/reviews returns 403 for a signed-in non-staff member', async () => {
  const app = await createApp();
  const { cookie } = await signupMember(app, 'nobody@example.com', 'RegularMember');
  const res = await app.inject('GET', '/api/moderation/reviews', undefined, { cookie });
  assert.equal(res.status, 403);
  assert.ok(res.body.error);
});

test('GET /api/moderation/reviews returns reviews of every status with documented fields', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const authorA = await signupMember(app, 'author-a@example.com', 'AuthorA');
  const authorB = await signupMember(app, 'author-b@example.com', 'AuthorB');

  const reviewA = await submitReview(app, authorA.cookie, flavor.id, 4, 'Great flavor');
  const reviewB = await submitReview(app, authorB.cookie, flavor.id, 2, 'Meh');

  await app.inject('POST', `/api/moderation/reviews/${reviewA.id}/hide`, {}, { cookie: staff.cookie });
  await app.inject('POST', `/api/moderation/reviews/${reviewB.id}/remove`, {}, { cookie: staff.cookie });

  const res = await app.inject('GET', '/api/moderation/reviews', undefined, { cookie: staff.cookie });
  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.reviews));
  assert.equal(res.body.reviews.length, 2);

  const statuses = res.body.reviews.map((r) => r.status).sort();
  assert.deepEqual(statuses, ['hidden', 'removed']);

  for (const review of res.body.reviews) {
    assert.ok('id' in review);
    assert.ok('flavorId' in review);
    assert.equal(review.flavorName, flavor.name);
    assert.ok(['AuthorA', 'AuthorB'].includes(review.authorDisplayName));
    assert.ok('rating' in review);
    assert.ok('text' in review);
    assert.ok('status' in review);
    assert.ok('moderationReason' in review);
    assert.ok('moderatedAt' in review);
    assert.ok('createdAt' in review);
  }
});

test('GET /api/moderation/reviews reflects null moderationReason/moderatedAt for unmoderated reviews', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'author@example.com', 'AuthorC');
  await submitReview(app, author.cookie, flavor.id, 5, 'Perfect');

  const res = await app.inject('GET', '/api/moderation/reviews', undefined, { cookie: staff.cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.reviews.length, 1);
  assert.equal(res.body.reviews[0].status, 'visible');
  assert.equal(res.body.reviews[0].moderationReason, null);
  assert.equal(res.body.reviews[0].moderatedAt, null);
});

// ---------- hide ----------

test('hide returns 403 for non-staff', async () => {
  const app = await createApp();
  const { flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'author1@example.com', 'AuthorD');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: author.cookie });
  assert.equal(res.status, 403);
  assert.ok(res.body.error);
});

test('hide returns 403 for signed-out requester', async () => {
  const app = await createApp();
  const { flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'author2@example.com', 'AuthorE');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {});
  assert.equal(res.status, 403);
});

test('hide returns 404 for a missing review id', async () => {
  const app = await createApp();
  const { staff } = await setupStaffAndFlavor(app);
  const res = await app.inject('POST', '/api/moderation/reviews/does-not-exist/hide', {}, { cookie: staff.cookie });
  assert.equal(res.status, 404);
  assert.ok(res.body.error);
});

test('hide returns 400 when review is already hidden', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'author3@example.com', 'AuthorF');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const first = await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: staff.cookie });
  assert.equal(first.status, 200);

  const second = await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: staff.cookie });
  assert.equal(second.status, 400);
  assert.ok(second.body.error);
});

test('hide returns 400 when review is already removed', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'author4@example.com', 'AuthorG');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  await app.inject('POST', `/api/moderation/reviews/${review.id}/remove`, {}, { cookie: staff.cookie });
  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: staff.cookie });
  assert.equal(res.status, 400);
  assert.ok(res.body.error);
});

test('hide sets status/moderationReason/moderatedAt and recalculates the flavor excluding it', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const authorA = await signupMember(app, 'hidea@example.com', 'HideAuthorA');
  const authorB = await signupMember(app, 'hideb@example.com', 'HideAuthorB');

  const reviewA = await submitReview(app, authorA.cookie, flavor.id, 4, 'good');
  await submitReview(app, authorB.cookie, flavor.id, 2, 'bad');

  const res = await app.inject(
    'POST',
    `/api/moderation/reviews/${reviewA.id}/hide`,
    { reason: 'off-topic' },
    { cookie: staff.cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.review.status, 'hidden');
  assert.equal(res.body.review.moderationReason, 'off-topic');
  assert.ok(res.body.review.moderatedAt);

  const detail = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
  assert.equal(detail.status, 200);
  assert.equal(detail.body.flavor.reviewCount, 1);
  assert.equal(detail.body.flavor.averageRating, 2);
});

test('hide without a reason sets moderationReason to null', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'noreason@example.com', 'NoReasonAuthor');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: staff.cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.review.moderationReason, null);
});

// ---------- unhide ----------

test('unhide returns 403 for non-staff', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'unhide1@example.com', 'UnhideAuthorA');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');
  await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: staff.cookie });

  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/unhide`, undefined, { cookie: author.cookie });
  assert.equal(res.status, 403);
});

test('unhide returns 404 for a missing review id', async () => {
  const app = await createApp();
  const { staff } = await setupStaffAndFlavor(app);
  const res = await app.inject('POST', '/api/moderation/reviews/missing/unhide', undefined, { cookie: staff.cookie });
  assert.equal(res.status, 404);
});

test('unhide returns 400 when review is not currently hidden', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'unhide2@example.com', 'UnhideAuthorB');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/unhide`, undefined, { cookie: staff.cookie });
  assert.equal(res.status, 400);
  assert.ok(res.body.error);
});

test('unhide restores status to visible and recalculates the flavor including it', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const authorA = await signupMember(app, 'unhide3a@example.com', 'UnhideAuthorC');
  const authorB = await signupMember(app, 'unhide3b@example.com', 'UnhideAuthorD');

  const reviewA = await submitReview(app, authorA.cookie, flavor.id, 4, 'good');
  await submitReview(app, authorB.cookie, flavor.id, 2, 'bad');

  await app.inject('POST', `/api/moderation/reviews/${reviewA.id}/hide`, { reason: 'spam' }, { cookie: staff.cookie });

  const res = await app.inject('POST', `/api/moderation/reviews/${reviewA.id}/unhide`, undefined, { cookie: staff.cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.review.status, 'visible');
  assert.equal(res.body.review.moderationReason, 'spam');
  assert.ok(res.body.review.moderatedAt);

  const detail = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
  assert.equal(detail.status, 200);
  assert.equal(detail.body.flavor.reviewCount, 2);
  assert.equal(detail.body.flavor.averageRating, 3);
});

// ---------- remove ----------

test('remove returns 403 for non-staff', async () => {
  const app = await createApp();
  const { flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'remove1@example.com', 'RemoveAuthorA');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/remove`, {}, { cookie: author.cookie });
  assert.equal(res.status, 403);
});

test('remove returns 404 for a missing review id', async () => {
  const app = await createApp();
  const { staff } = await setupStaffAndFlavor(app);
  const res = await app.inject('POST', '/api/moderation/reviews/missing/remove', {}, { cookie: staff.cookie });
  assert.equal(res.status, 404);
});

test('remove returns 400 when review is already removed', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'remove2@example.com', 'RemoveAuthorB');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  const first = await app.inject('POST', `/api/moderation/reviews/${review.id}/remove`, {}, { cookie: staff.cookie });
  assert.equal(first.status, 200);

  const second = await app.inject('POST', `/api/moderation/reviews/${review.id}/remove`, {}, { cookie: staff.cookie });
  assert.equal(second.status, 400);
});

test('remove succeeds on a visible review, recalculates the flavor excluding it, and returns an empty body', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const authorA = await signupMember(app, 'remove3a@example.com', 'RemoveAuthorC');
  const authorB = await signupMember(app, 'remove3b@example.com', 'RemoveAuthorD');

  const reviewA = await submitReview(app, authorA.cookie, flavor.id, 5, 'great');
  await submitReview(app, authorB.cookie, flavor.id, 1, 'bad');

  const res = await app.inject('POST', `/api/moderation/reviews/${reviewA.id}/remove`, { reason: 'abuse' }, { cookie: staff.cookie });
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, {});

  const detail = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
  assert.equal(detail.status, 200);
  assert.equal(detail.body.flavor.reviewCount, 1);
  assert.equal(detail.body.flavor.averageRating, 1);
});

test('remove succeeds on a hidden review and recalculates the flavor excluding it', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'remove4@example.com', 'RemoveAuthorE');
  const review = await submitReview(app, author.cookie, flavor.id, 3, 'ok');

  await app.inject('POST', `/api/moderation/reviews/${review.id}/hide`, {}, { cookie: staff.cookie });
  const res = await app.inject('POST', `/api/moderation/reviews/${review.id}/remove`, {}, { cookie: staff.cookie });
  assert.equal(res.status, 200);

  const detail = await app.inject('GET', `/api/catalog/flavors/${flavor.id}`);
  assert.equal(detail.status, 200);
  assert.equal(detail.body.flavor.reviewCount, 0);
  assert.equal(detail.body.flavor.averageRating, null);
});

test('after removal, the original author can submit a new review on the same flavor', async () => {
  const app = await createApp();
  const { staff, flavor } = await setupStaffAndFlavor(app);
  const author = await signupMember(app, 'resubmit@example.com', 'ResubmitAuthor');

  const review = await submitReview(app, author.cookie, flavor.id, 3, 'first attempt');
  const removeRes = await app.inject('POST', `/api/moderation/reviews/${review.id}/remove`, {}, { cookie: staff.cookie });
  assert.equal(removeRes.status, 200);

  const resubmitRes = await app.inject(
    'POST',
    '/api/reviews',
    { flavorId: flavor.id, rating: 5, text: 'second attempt' },
    { cookie: author.cookie }
  );
  assert.equal(resubmitRes.status, 201);
  assert.equal(resubmitRes.body.review.status, 'visible');
});

// ---------- public UI render helpers ----------

test('renderAccessDenied contains the staff-access-required message', () => {
  const html = renderAccessDenied();
  assert.match(html, /Staff access required/);
});

test('renderModerationTable renders an empty state when there are no reviews', () => {
  const html = renderModerationTable([]);
  assert.match(html, /card/);
  assert.match(html, /empty/);
  assert.match(html, /No reviews to moderate/);
});

test('renderModerationTable renders a visible review with hide and remove actions', () => {
  const review = {
    id: 'rev-1',
    flavorId: 'fl-1',
    flavorName: 'Mint Chip',
    authorDisplayName: 'Jamie',
    rating: 4,
    text: 'Tasty',
    status: 'visible',
    moderationReason: null,
    moderatedAt: null,
    createdAt: new Date().toISOString(),
  };
  const html = renderModerationTable([review]);
  assert.match(html, /table/);
  assert.ok(html.includes('Mint Chip'));
  assert.ok(html.includes('Jamie'));
  assert.ok(html.includes('4'));
  assert.ok(html.includes('Tasty'));
  assert.match(html, /badge/);
  assert.ok(html.includes('visible'));
  assert.ok(html.includes('data-id="rev-1"'));
  assert.ok(html.includes('<input type="text" name="reason" data-id="rev-1">'));
  assert.ok(html.includes('data-action="hide-review"'));
  assert.ok(html.includes('>Hide<'));
  assert.ok(html.includes('data-action="remove-review"'));
  assert.ok(html.includes('>Remove<'));
  assert.ok(!html.includes('data-action="unhide-review"'));
});

test('renderModerationTable renders a hidden review with unhide and remove actions, and its reason', () => {
  const review = {
    id: 'rev-2',
    flavorId: 'fl-2',
    flavorName: 'Cookie Dough',
    authorDisplayName: 'Alex',
    rating: 2,
    text: 'Not great',
    status: 'hidden',
    moderationReason: 'spam content',
    moderatedAt: new Date().toISOString(),
    createdAt: new Date().toISOString(),
  };
  const html = renderModerationTable([review]);
  assert.ok(html.includes('spam content'));
  assert.ok(html.includes('data-action="unhide-review"'));
  assert.ok(html.includes('>Unhide<'));
  assert.ok(html.includes('data-action="remove-review"'));
  assert.ok(html.includes('>Remove<'));
  assert.ok(!html.includes('data-action="hide-review"'));
});

test('renderModerationTable renders a removed review with no moderation actions', () => {
  const review = {
    id: 'rev-3',
    flavorId: 'fl-3',
    flavorName: 'Rocky Road',
    authorDisplayName: 'Sam',
    rating: 1,
    text: 'Terrible',
    status: 'removed',
    moderationReason: 'abuse',
    moderatedAt: new Date().toISOString(),
    createdAt: new Date().toISOString(),
  };
  const html = renderModerationTable([review]);
  assert.ok(!html.includes('data-action="hide-review"'));
  assert.ok(!html.includes('data-action="unhide-review"'));
  assert.ok(!html.includes('data-action="remove-review"'));
  assert.ok(html.includes('removed'));
});
