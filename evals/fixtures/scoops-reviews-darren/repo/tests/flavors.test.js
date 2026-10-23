import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import {
  formatRating,
  renderFlavorCard,
  renderFilterBar,
  renderCatalogState,
  renderFlavorDetail,
  renderFlavorForm,
} from '../public/features/flavors.js';

const TAGS = [
  'dairy-free',
  'vegan',
  'gluten-free',
  'nut-free',
  'sugar-free',
  'seasonal',
  'classic',
  'limited-edition',
];

let seq = 0;
function nextSeq() {
  seq += 1;
  return seq;
}

function cookieFromResponse(res) {
  const headers = res.headers || {};
  let setCookie;
  for (const key of Object.keys(headers)) {
    if (key.toLowerCase() === 'set-cookie') {
      setCookie = headers[key];
      break;
    }
  }
  assert.ok(setCookie, 'expected a Set-Cookie header on the response');
  const raw = Array.isArray(setCookie) ? setCookie[0] : setCookie;
  const match = /sid=([^;]+)/.exec(raw);
  assert.ok(match, 'expected a sid cookie value');
  return `sid=${match[1]}`;
}

async function signup(app, email, displayName, password = 'password123') {
  const res = await app.inject('POST', '/api/auth/signup', { email, password, displayName });
  assert.equal(res.status, 201, `signup failed: ${JSON.stringify(res.body)}`);
  return { member: res.body, cookie: cookieFromResponse(res) };
}

async function makeStaff(app) {
  const n = nextSeq();
  return signup(app, 'staff@scoops.test', `Staff${n}`);
}

async function makeMember(app) {
  const n = nextSeq();
  return signup(app, `member${n}@test.example`, `Member${n}`);
}

function sampleFlavorBody(overrides = {}) {
  const n = nextSeq();
  return {
    name: `Flavor ${n}`,
    description: `Description for flavor ${n}`,
    tags: ['classic'],
    ...overrides,
  };
}

async function createFlavor(app, cookie, overrides = {}) {
  const body = sampleFlavorBody(overrides);
  const res = await app.inject('POST', '/api/flavors', body, { cookie });
  assert.equal(res.status, 201, `create flavor failed: ${JSON.stringify(res.body)}`);
  return res.body;
}

function withQuery(path, params) {
  const qs = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`)
    .join('&');
  return qs ? `${path}?${qs}` : path;
}

function insertReview(app, { flavorId, memberId, rating, text = 'Great!', status = 'visible' }) {
  return app.store.collection('reviews').insert({ flavorId, memberId, rating, text, status });
}

// ---------------------------------------------------------------------------
// GET /api/tags
// ---------------------------------------------------------------------------

test('GET /api/tags returns the fixed vocabulary in order', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/tags');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.tags, TAGS);
});

// ---------------------------------------------------------------------------
// POST /api/flavors - AC-002.1, AC-002.4, AC-002.5, AC-002.6, AC-002.7
// ---------------------------------------------------------------------------

test('POST /api/flavors requires authentication (401)', async () => {
  const app = await createApp();
  const before = await app.inject('GET', '/api/flavors');
  const res = await app.inject('POST', '/api/flavors', sampleFlavorBody());
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'You must be signed in to manage the catalog.');
  const after = await app.inject('GET', '/api/flavors');
  assert.equal(after.body.length, before.body.length);
});

test('POST /api/flavors requires staff (403) and makes no change', async () => {
  const app = await createApp();
  const { cookie } = await makeMember(app);
  const before = await app.inject('GET', '/api/flavors');
  const res = await app.inject('POST', '/api/flavors', sampleFlavorBody(), { cookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Only staff can manage the catalog.');
  const after = await app.inject('GET', '/api/flavors');
  assert.equal(after.body.length, before.body.length);
});

test('POST /api/flavors as staff creates an active flavor that appears in the catalog (AC-002.1)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const body = sampleFlavorBody({ name: 'Mint Chip', description: 'Minty and chippy', tags: ['classic', 'seasonal'] });
  const res = await app.inject('POST', '/api/flavors', body, { cookie });
  assert.equal(res.status, 201);
  assert.equal(res.body.name, 'Mint Chip');
  assert.equal(res.body.description, 'Minty and chippy');
  assert.deepEqual(res.body.tags, ['classic', 'seasonal']);
  assert.equal(res.body.status, 'active');
  assert.ok(res.body.id);
  assert.ok(res.body.createdAt);

  const list = await app.inject('GET', '/api/flavors');
  assert.equal(list.status, 200);
  assert.ok(list.body.some((f) => f.id === res.body.id && f.name === 'Mint Chip'));
});

test('POST /api/flavors rejects missing name (AC-002.7)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const before = await app.inject('GET', '/api/flavors');
  const res = await app.inject('POST', '/api/flavors', sampleFlavorBody({ name: '' }), { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Name is required.');
  const after = await app.inject('GET', '/api/flavors');
  assert.equal(after.body.length, before.body.length);
});

test('POST /api/flavors rejects missing description', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const res = await app.inject('POST', '/api/flavors', sampleFlavorBody({ description: '' }), { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Description is required.');
});

test('POST /api/flavors rejects empty tags array', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const res = await app.inject('POST', '/api/flavors', sampleFlavorBody({ tags: [] }), { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Select at least one tag.');
});

test('POST /api/flavors rejects a tag not in the fixed vocabulary (AC-002.6)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const before = await app.inject('GET', '/api/flavors');
  const res = await app.inject('POST', '/api/flavors', sampleFlavorBody({ tags: ['not-a-real-tag'] }), { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'One or more selected tags are not valid.');
  const after = await app.inject('GET', '/api/flavors');
  assert.equal(after.body.length, before.body.length);
});

// ---------------------------------------------------------------------------
// GET /api/flavors - browse/search/filter/sort - AC-003.x, AC-005.x
// ---------------------------------------------------------------------------

test('GET /api/flavors lists all active flavors with name, description and tags (AC-003.1)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const a = await createFlavor(app, cookie, { name: 'Vanilla Bean', description: 'Classic vanilla', tags: ['classic'] });
  const b = await createFlavor(app, cookie, { name: 'Strawberry Swirl', description: 'Fruity', tags: ['seasonal'] });

  const res = await app.inject('GET', '/api/flavors');
  assert.equal(res.status, 200);
  assert.equal(res.body.length, 2);
  const names = res.body.map((f) => f.name).sort();
  assert.deepEqual(names, ['Strawberry Swirl', 'Vanilla Bean']);
  const found = res.body.find((f) => f.id === a.id);
  assert.equal(found.description, 'Classic vanilla');
  assert.deepEqual(found.tags, ['classic']);
  void b;
});

test('GET /api/flavors excludes archived flavors (AC-003.2)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const del = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });
  assert.equal(del.status, 200);

  const res = await app.inject('GET', '/api/flavors');
  assert.equal(res.status, 200);
  assert.ok(!res.body.some((f) => f.id === flavor.id));
});

test('GET /api/flavors returns an empty array with no error when the catalog is empty (AC-003.3)', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/flavors');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body, []);
});

test('GET /api/flavors search matches name substring case-insensitively (AC-005.1)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  await createFlavor(app, cookie, { name: 'Vanilla Bean', description: 'd' });
  await createFlavor(app, cookie, { name: 'Chocolate Fudge', description: 'd' });

  const res = await app.inject('GET', withQuery('/api/flavors', { q: 'VANILLA' }));
  assert.equal(res.status, 200);
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].name, 'Vanilla Bean');

  const none = await app.inject('GET', withQuery('/api/flavors', { q: 'nonexistentterm' }));
  assert.deepEqual(none.body, []);
});

test('GET /api/flavors tag filter matches any selected tag (OR) (AC-005.2)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const a = await createFlavor(app, cookie, { name: 'A', tags: ['vegan'] });
  const b = await createFlavor(app, cookie, { name: 'B', tags: ['nut-free'] });
  const c = await createFlavor(app, cookie, { name: 'C', tags: ['dairy-free'] });

  const res = await app.inject('GET', withQuery('/api/flavors', { tags: 'vegan,nut-free' }));
  assert.equal(res.status, 200);
  const ids = res.body.map((f) => f.id).sort();
  assert.deepEqual(ids.sort(), [a.id, b.id].sort());
  assert.ok(!ids.includes(c.id));
});

test('GET /api/flavors minRating excludes unrated flavors and flavors below threshold (AC-005.3)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const rated = await createFlavor(app, cookie, { name: 'Rated High' });
  const lowRated = await createFlavor(app, cookie, { name: 'Rated Low' });
  const unrated = await createFlavor(app, cookie, { name: 'Unrated' });

  insertReview(app, { flavorId: rated.id, memberId: reviewer.id, rating: 5 });
  insertReview(app, { flavorId: lowRated.id, memberId: reviewer.id, rating: 2 });

  const res = await app.inject('GET', withQuery('/api/flavors', { minRating: '4' }));
  assert.equal(res.status, 200);
  const ids = res.body.map((f) => f.id);
  assert.ok(ids.includes(rated.id));
  assert.ok(!ids.includes(lowRated.id));
  assert.ok(!ids.includes(unrated.id));
});

test('GET /api/flavors sort=rating orders by average rating descending with unrated last (AC-005.4)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const low = await createFlavor(app, cookie, { name: 'Low Rated' });
  const high = await createFlavor(app, cookie, { name: 'High Rated' });
  const unrated = await createFlavor(app, cookie, { name: 'No Reviews' });

  insertReview(app, { flavorId: low.id, memberId: reviewer.id, rating: 2 });
  insertReview(app, { flavorId: high.id, memberId: reviewer.id, rating: 5 });

  const res = await app.inject('GET', withQuery('/api/flavors', { sort: 'rating' }));
  assert.equal(res.status, 200);
  const ids = res.body.map((f) => f.id);
  const highIdx = ids.indexOf(high.id);
  const lowIdx = ids.indexOf(low.id);
  const unratedIdx = ids.indexOf(unrated.id);
  assert.ok(highIdx < lowIdx, 'higher rated flavor should sort before lower rated');
  assert.ok(lowIdx < unratedIdx, 'unrated flavor should sort after rated flavors');
});

test('GET /api/flavors sort=popularity orders by visible review count descending (AC-005.5)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const popular = await createFlavor(app, cookie, { name: 'Popular' });
  const lessPopular = await createFlavor(app, cookie, { name: 'Less Popular' });

  insertReview(app, { flavorId: popular.id, memberId: reviewer.id, rating: 4 });
  insertReview(app, { flavorId: popular.id, memberId: reviewer.id, rating: 5 });
  insertReview(app, { flavorId: popular.id, memberId: reviewer.id, rating: 3 });
  insertReview(app, { flavorId: lessPopular.id, memberId: reviewer.id, rating: 4 });

  const res = await app.inject('GET', withQuery('/api/flavors', { sort: 'popularity' }));
  assert.equal(res.status, 200);
  const ids = res.body.map((f) => f.id);
  assert.ok(ids.indexOf(popular.id) < ids.indexOf(lessPopular.id));
  const popularEntry = res.body.find((f) => f.id === popular.id);
  assert.equal(popularEntry.reviewCount, 3);
});

test('GET /api/flavors computes avgRating rounded to 1 decimal and excludes hidden/removed reviews', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const flavor = await createFlavor(app, cookie);

  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 4 });
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 4 });
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 5 });
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 1, status: 'hidden' });
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 1, status: 'removed' });

  const res = await app.inject('GET', '/api/flavors');
  const entry = res.body.find((f) => f.id === flavor.id);
  assert.equal(entry.avgRating, 4.3);
  assert.equal(entry.reviewCount, 3);
});

// ---------------------------------------------------------------------------
// GET /api/flavors/:id - detail - AC-004.x
// ---------------------------------------------------------------------------

test('GET /api/flavors/:id 404s for a missing flavor (AC-004.4)', async () => {
  const app = await createApp();
  const res = await app.inject('GET', '/api/flavors/does-not-exist');
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'This flavor could not be found.');
});

test('GET /api/flavors/:id 404s for an archived flavor (AC-004.4)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });
  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'This flavor could not be found.');
});

test('GET /api/flavors/:id with no reviews shows null avgRating, zero count, empty list (AC-004.1)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.avgRating, null);
  assert.equal(res.body.reviewCount, 0);
  assert.deepEqual(res.body.reviews, []);
});

test('GET /api/flavors/:id shows name, description, tags, average rating, and visible reviews (AC-004.2)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const flavor = await createFlavor(app, cookie, {
    name: 'Pistachio',
    description: 'Nutty and green',
    tags: ['classic', 'nut-free'],
  });
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 5, text: 'Loved it' });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.name, 'Pistachio');
  assert.equal(res.body.description, 'Nutty and green');
  assert.deepEqual(res.body.tags, ['classic', 'nut-free']);
  assert.equal(res.body.avgRating, 5);
  assert.equal(res.body.reviewCount, 1);
  assert.equal(res.body.reviews.length, 1);
  assert.equal(res.body.reviews[0].authorDisplayName, reviewer.displayName);
  assert.equal(res.body.reviews[0].rating, 5);
  assert.equal(res.body.reviews[0].text, 'Loved it');
});

test('GET /api/flavors/:id excludes hidden/removed reviews from list, average and count for visitors (AC-004.3)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const flavor = await createFlavor(app, cookie);
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 5, text: 'visible one' });
  const hidden = insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 1, text: 'hidden one', status: 'hidden' });
  const removed = insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 1, text: 'removed one', status: 'removed' });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.reviews.length, 1);
  assert.equal(res.body.reviewCount, 1);
  assert.equal(res.body.avgRating, 5);
  assert.ok(!res.body.reviews.some((r) => r.id === hidden.id));
  assert.ok(!res.body.reviews.some((r) => r.id === removed.id));
});

test('GET /api/flavors/:id includes hidden reviews for staff but still excludes removed, and avg/count stay visible-only', async () => {
  const app = await createApp();
  const { cookie: staffCookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const flavor = await createFlavor(app, staffCookie);
  insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 5 });
  const hidden = insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 1, status: 'hidden' });
  const removed = insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 1, status: 'removed' });

  const res = await app.inject('GET', `/api/flavors/${flavor.id}`, undefined, { cookie: staffCookie });
  assert.equal(res.status, 200);
  assert.ok(res.body.reviews.some((r) => r.id === hidden.id));
  assert.ok(!res.body.reviews.some((r) => r.id === removed.id));
  assert.equal(res.body.avgRating, 5);
  assert.equal(res.body.reviewCount, 1);
});

test('GET /api/flavors/:id canEdit is true only for the author viewing their own visible review', async () => {
  const app = await createApp();
  const { cookie: staffCookie } = await makeStaff(app);
  const { member: author, cookie: authorCookie } = await makeMember(app);
  const { cookie: otherCookie } = await makeMember(app);
  const flavor = await createFlavor(app, staffCookie);
  const review = insertReview(app, { flavorId: flavor.id, memberId: author.id, rating: 4 });

  const asAuthor = await app.inject('GET', `/api/flavors/${flavor.id}`, undefined, { cookie: authorCookie });
  const authorsView = asAuthor.body.reviews.find((r) => r.id === review.id);
  assert.equal(authorsView.canEdit, true);

  const asOther = await app.inject('GET', `/api/flavors/${flavor.id}`, undefined, { cookie: otherCookie });
  const othersView = asOther.body.reviews.find((r) => r.id === review.id);
  assert.equal(othersView.canEdit, false);

  const anonymous = await app.inject('GET', `/api/flavors/${flavor.id}`);
  const anonView = anonymous.body.reviews.find((r) => r.id === review.id);
  assert.equal(anonView.canEdit, false);
});

// ---------------------------------------------------------------------------
// PATCH /api/flavors/:id - AC-002.2, AC-002.4, AC-002.5
// ---------------------------------------------------------------------------

test('PATCH /api/flavors/:id requires authentication (401)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { name: 'New Name' });
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'You must be signed in to manage the catalog.');
});

test('PATCH /api/flavors/:id requires staff (403) and makes no change', async () => {
  const app = await createApp();
  const { cookie: staffCookie } = await makeStaff(app);
  const { cookie: memberCookie } = await makeMember(app);
  const flavor = await createFlavor(app, staffCookie, { name: 'Original Name' });
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { name: 'New Name' }, { cookie: memberCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Only staff can manage the catalog.');
  const check = await app.inject('GET', `/api/flavors/${flavor.id}`);
  assert.equal(check.body.name, 'Original Name');
});

test('PATCH /api/flavors/:id updates name, description and tags, reflected in the catalog (AC-002.2)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie, { name: 'Old Name', description: 'Old desc', tags: ['classic'] });

  const res = await app.inject(
    'PATCH',
    `/api/flavors/${flavor.id}`,
    { name: 'New Name', description: 'New desc', tags: ['vegan', 'seasonal'] },
    { cookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.id, flavor.id);
  assert.equal(res.body.name, 'New Name');
  assert.equal(res.body.description, 'New desc');
  assert.deepEqual(res.body.tags, ['vegan', 'seasonal']);
  assert.equal(res.body.status, 'active');
  assert.ok(res.body.updatedAt);

  const list = await app.inject('GET', '/api/flavors');
  const entry = list.body.find((f) => f.id === flavor.id);
  assert.equal(entry.name, 'New Name');
  assert.equal(entry.description, 'New desc');
  assert.deepEqual(entry.tags, ['vegan', 'seasonal']);
});

test('PATCH /api/flavors/:id partial update leaves other fields unchanged', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie, { name: 'Old Name', description: 'Old desc', tags: ['classic'] });

  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { name: 'New Name' }, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.name, 'New Name');
  assert.equal(res.body.description, 'Old desc');
  assert.deepEqual(res.body.tags, ['classic']);
});

test('PATCH /api/flavors/:id validates blank name', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { name: '   ' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Name is required.');
});

test('PATCH /api/flavors/:id validates blank description', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { description: '' }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Description is required.');
});

test('PATCH /api/flavors/:id validates empty tags array', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { tags: [] }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Select at least one tag.');
});

test('PATCH /api/flavors/:id validates invalid tag', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { tags: ['bogus-tag'] }, { cookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'One or more selected tags are not valid.');
});

test('PATCH /api/flavors/:id 404s for a missing flavor', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const res = await app.inject('PATCH', '/api/flavors/does-not-exist', { name: 'X' }, { cookie });
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'This flavor could not be found.');
});

test('PATCH /api/flavors/:id 404s for an archived flavor', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });
  const res = await app.inject('PATCH', `/api/flavors/${flavor.id}`, { name: 'X' }, { cookie });
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'This flavor could not be found.');
});

// ---------------------------------------------------------------------------
// DELETE /api/flavors/:id - AC-002.3, AC-002.4, AC-002.5
// ---------------------------------------------------------------------------

test('DELETE /api/flavors/:id requires authentication (401)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`);
  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'You must be signed in to manage the catalog.');
  const list = await app.inject('GET', '/api/flavors');
  assert.ok(list.body.some((f) => f.id === flavor.id));
});

test('DELETE /api/flavors/:id requires staff (403) and makes no change', async () => {
  const app = await createApp();
  const { cookie: staffCookie } = await makeStaff(app);
  const { cookie: memberCookie } = await makeMember(app);
  const flavor = await createFlavor(app, staffCookie);
  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie: memberCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Only staff can manage the catalog.');
  const list = await app.inject('GET', '/api/flavors');
  assert.ok(list.body.some((f) => f.id === flavor.id));
});

test('DELETE /api/flavors/:id archives the flavor, removes it from catalog, retains the record and reviews (AC-002.3)', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const { member: reviewer } = await makeMember(app);
  const flavor = await createFlavor(app, cookie);
  const review = insertReview(app, { flavorId: flavor.id, memberId: reviewer.id, rating: 4, text: 'nice' });

  const res = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });
  assert.equal(res.status, 200);
  assert.equal(res.body.id, flavor.id);
  assert.equal(res.body.status, 'archived');
  assert.ok(res.body.archivedAt);

  const list = await app.inject('GET', '/api/flavors');
  assert.ok(!list.body.some((f) => f.id === flavor.id));

  const stored = app.store.collection('flavors').get(flavor.id);
  assert.equal(stored.status, 'archived');

  const storedReview = app.store.collection('reviews').get(review.id);
  assert.equal(storedReview.rating, 4);
  assert.equal(storedReview.text, 'nice');
  assert.equal(storedReview.status, 'visible');
});

test('DELETE /api/flavors/:id 404s for a missing flavor', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const res = await app.inject('DELETE', '/api/flavors/does-not-exist', undefined, { cookie });
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'This flavor could not be found.');
});

test('DELETE /api/flavors/:id 404s for an already archived flavor', async () => {
  const app = await createApp();
  const { cookie } = await makeStaff(app);
  const flavor = await createFlavor(app, cookie);
  const first = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });
  assert.equal(first.status, 200);
  const second = await app.inject('DELETE', `/api/flavors/${flavor.id}`, undefined, { cookie });
  assert.equal(second.status, 404);
  assert.equal(second.body.error, 'This flavor could not be found.');
});

// ---------------------------------------------------------------------------
// UI pure functions: public/features/flavors.js
// ---------------------------------------------------------------------------

test('formatRating returns "No ratings yet" when avgRating is null', () => {
  assert.equal(formatRating(null, 0), 'No ratings yet');
});

test('formatRating includes the rating to one decimal and a pluralized review count', () => {
  const many = formatRating(4.3, 12);
  assert.ok(many.includes('4.3'));
  assert.ok(many.includes('12 reviews'));

  const one = formatRating(5, 1);
  assert.ok(one.includes('5.0'));
  assert.ok(one.includes('1 review'));
  assert.ok(!one.includes('1 reviews'));
});

test('renderFlavorCard includes id, name, description, tag badges and the formatted rating', () => {
  const flavor = {
    id: 'flavor-1',
    name: 'Vanilla Bean',
    description: 'Classic and creamy',
    tags: ['classic', 'vegan'],
    avgRating: 4.5,
    reviewCount: 2,
  };
  const html = renderFlavorCard(flavor);
  assert.ok(html.includes('data-id="flavor-1"'));
  assert.ok(html.includes('Vanilla Bean'));
  assert.ok(html.includes('Classic and creamy'));
  assert.ok(html.includes('class="badge"'));
  assert.ok(html.includes('classic'));
  assert.ok(html.includes('vegan'));
  assert.ok(html.includes(formatRating(4.5, 2)));
});

test('renderFlavorCard shows "No ratings yet" for an unrated flavor', () => {
  const html = renderFlavorCard({
    id: 'flavor-2',
    name: 'Mystery',
    description: 'Unknown',
    tags: ['seasonal'],
    avgRating: null,
    reviewCount: 0,
  });
  assert.ok(html.includes('No ratings yet'));
});

test('renderFilterBar includes a search input with name="q" and the current value', () => {
  const html = renderFilterBar({ tags: TAGS, q: 'mint', selectedTags: [], minRating: '', sort: '' });
  assert.ok(html.includes('id="search-input"'));
  assert.ok(html.includes('<input'));
  assert.ok(html.includes('name="q"'));
  assert.ok(html.includes('value="mint"'));
});

test('renderFilterBar renders a checkbox per tag, checked when selected', () => {
  const html = renderFilterBar({ tags: TAGS, q: '', selectedTags: ['vegan'], minRating: '', sort: '' });
  for (const tag of TAGS) {
    assert.ok(html.includes(`<input type="checkbox" name="tags" value="${tag}"`), `expected checkbox for ${tag}`);
  }
  const veganIdx = html.indexOf('value="vegan"');
  const veganTagEnd = html.indexOf('>', veganIdx);
  const veganTag = html.slice(html.lastIndexOf('<', veganIdx), veganTagEnd + 1);
  assert.ok(veganTag.includes('checked'));

  const dairyIdx = html.indexOf('value="dairy-free"');
  const dairyTagEnd = html.indexOf('>', dairyIdx);
  const dairyTag = html.slice(html.lastIndexOf('<', dairyIdx), dairyTagEnd + 1);
  assert.ok(!dairyTag.includes('checked'));
});

test('renderFilterBar includes a min-rating select with id and name as independent attributes (no order assumed)', () => {
  const html = renderFilterBar({ tags: TAGS, q: '', selectedTags: [], minRating: '3', sort: '' });
  assert.ok(html.includes('id="min-rating-select"'));
  assert.ok(html.includes('<select name="minRating"'));
  assert.ok(html.includes('Any'));
  for (const n of ['1', '2', '3', '4', '5']) {
    assert.ok(html.includes(`value="${n}"`), `expected option value="${n}"`);
  }
});

test('renderFilterBar includes a sort select with id and name as independent attributes (no order assumed)', () => {
  const html = renderFilterBar({ tags: TAGS, q: '', selectedTags: [], minRating: '', sort: 'popularity' });
  assert.ok(html.includes('id="sort-select"'));
  assert.ok(html.includes('<select name="sort"'));
  assert.ok(html.includes('value="rating"'));
  assert.ok(html.includes('Rating'));
  assert.ok(html.includes('value="popularity"'));
  assert.ok(html.includes('Popularity'));
});

test('renderCatalogState loading shows a spinner', () => {
  const html = renderCatalogState({ status: 'loading' });
  assert.ok(html.includes('class="spinner"'));
});

test('renderCatalogState error shows the exact message and a retry button', () => {
  const html = renderCatalogState({ status: 'error' });
  assert.ok(html.includes('Unable to load flavors right now. Please try again.'));
  assert.ok(html.includes('id="retry-btn"'));
});

test('renderCatalogState empty with active filters shows the filtered empty message', () => {
  const html = renderCatalogState({ status: 'empty', filtersActive: true });
  assert.ok(html.includes('No flavors match your search yet. Try a different search or clear your filters.'));
});

test('renderCatalogState empty with no active filters shows the catalog-empty message', () => {
  const html = renderCatalogState({ status: 'empty', filtersActive: false });
  assert.ok(html.includes('No flavors in the catalog yet. Add the first one to get started.'));
});

test('renderCatalogState ready renders a grid containing every flavor card', () => {
  const flavors = [
    { id: '1', name: 'A', description: 'descA', tags: ['classic'], avgRating: 4, reviewCount: 2 },
    { id: '2', name: 'B', description: 'descB', tags: ['vegan'], avgRating: null, reviewCount: 0 },
  ];
  const html = renderCatalogState({ status: 'ready', flavors });
  assert.ok(html.includes('class="grid"'));
  assert.ok(html.includes(renderFlavorCard(flavors[0])));
  assert.ok(html.includes(renderFlavorCard(flavors[1])));
});

test('renderFlavorDetail includes name, description, tag chips, formatted rating and reviews', () => {
  const flavor = {
    id: 'f1',
    name: 'Pistachio',
    description: 'Nutty and green',
    tags: ['classic', 'nut-free'],
    avgRating: 4.5,
    reviewCount: 2,
    reviews: [
      { id: 'r1', authorDisplayName: 'Alex', rating: 5, text: 'Delicious', status: 'visible', createdAt: '2024-01-01T00:00:00.000Z', canEdit: false },
      { id: 'r2', authorDisplayName: 'Sam', rating: 4, text: 'Pretty good', status: 'hidden', createdAt: '2024-01-02T00:00:00.000Z', canEdit: false },
    ],
  };
  const html = renderFlavorDetail(flavor, { isStaff: true });
  assert.ok(html.includes('Pistachio'));
  assert.ok(html.includes('Nutty and green'));
  assert.ok(html.includes('class="badge"'));
  assert.ok(html.includes('classic'));
  assert.ok(html.includes('nut-free'));
  assert.ok(html.includes(formatRating(4.5, 2)));
  assert.ok(html.includes('Alex'));
  assert.ok(html.includes('5 ★'));
  assert.ok(html.includes('Delicious'));
  assert.ok(html.includes('Sam'));
  assert.ok(html.includes('4 ★'));
  assert.ok(html.includes('Pretty good'));
});

test('renderFlavorDetail shows a "hidden" badge for hidden reviews only when isStaff is true', () => {
  const flavor = {
    id: 'f1',
    name: 'Pistachio',
    description: 'Nutty',
    tags: ['classic'],
    avgRating: null,
    reviewCount: 0,
    reviews: [
      { id: 'r2', authorDisplayName: 'Sam', rating: 4, text: 'Pretty good', status: 'hidden', createdAt: '2024-01-02T00:00:00.000Z', canEdit: false },
    ],
  };
  const staffHtml = renderFlavorDetail(flavor, { isStaff: true });
  assert.match(staffHtml, /class="badge[^"]*"[^>]*>[^<]*hidden/);

  const visitorHtml = renderFlavorDetail(flavor, { isStaff: false });
  assert.ok(!visitorHtml.includes('hidden'));
});

test('renderFlavorDetail shows "No ratings yet" and no reviews for a flavor with zero reviews', () => {
  const flavor = { id: 'f1', name: 'Empty', description: 'd', tags: ['classic'], avgRating: null, reviewCount: 0, reviews: [] };
  const html = renderFlavorDetail(flavor, { isStaff: false });
  assert.ok(html.includes('No ratings yet'));
});

test('renderFlavorForm includes the form id, name input, description textarea and tag checkboxes', () => {
  const html = renderFlavorForm({ tagOptions: TAGS, values: { name: 'Mint', description: 'Fresh', tags: ['classic'] } });
  assert.ok(html.includes('id="flavor-form"'));
  assert.ok(html.includes('<input'));
  assert.ok(html.includes('name="name"'));
  assert.ok(html.includes('value="Mint"'));
  assert.ok(html.includes('<textarea name="description"'));
  assert.ok(html.includes('Fresh'));
  for (const tag of TAGS) {
    assert.ok(html.includes(`<input type="checkbox" name="tags" value="${tag}"`));
  }
  const classicIdx = html.indexOf('value="classic"');
  const classicEnd = html.indexOf('>', classicIdx);
  const classicTag = html.slice(html.lastIndexOf('<', classicIdx), classicEnd + 1);
  assert.ok(classicTag.includes('checked'));
  assert.ok(html.includes('Save'));
});

test('renderFlavorForm shows validation errors for name, description and tags', () => {
  const html = renderFlavorForm({
    tagOptions: TAGS,
    values: {},
    errors: {
      name: 'Name is required.',
      description: 'Description is required.',
      tags: 'Select at least one tag.',
    },
  });
  assert.ok(html.includes('Name is required.'));
  assert.ok(html.includes('Description is required.'));
  assert.ok(html.includes('Select at least one tag.'));
});
