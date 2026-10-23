// Integration-layer requirements (TR-023..TR-031): the REST catalog/search interface, the
// registration/sign-in session interface, staff role resolution and authorization enforcement,
// the consistent DEC-006 error schema, and persistence load/write failure handling.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.js';
import { createStore } from '../lib/store.js';

async function login(app, email) {
  const res = await app.inject('POST', '/api/auth/login', { email });
  return res.body.sessionId;
}

async function staffSession(app) {
  return login(app, 'admin@example.com');
}

// TR-023: catalog retrieval and flavor-by-id with average rating and visible reviews.
test('TR-023: GET /api/flavors returns an array of flavors including name, description, and tags', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  await app.inject('POST', '/api/flavors', { name: 'Vanilla', description: 'Classic', tags: ['classic'] }, staff);

  const res = await app.inject('GET', '/api/flavors');
  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body));
  assert.equal(res.body.length, 1);
  assert.equal(res.body[0].name, 'Vanilla');
  assert.equal(res.body[0].description, 'Classic');
  assert.deepEqual(res.body[0].tags, ['classic']);
});

test('TR-023: GET /api/flavors/:id returns flavor details, average rating, and visible reviews', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Strawberry', description: 'Fruity', tags: ['fruit'] }, staff);
  const alice = await login(app, 'alice@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5, text: 'Yum' }, alice);

  const res = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(res.status, 200);
  assert.equal(res.body.name, 'Strawberry');
  assert.equal(res.body.average_rating, 5);
  assert.equal(res.body.reviews.length, 1);
  assert.equal(res.body.reviews[0].rating, 5);
  assert.equal(res.body.reviews[0].text, 'Yum');
});

test('TR-023: hidden reviews are excluded from the flavor detail for visitors but included for staff', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Pistachio' }, staff);
  const alice = await login(app, 'alice@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, alice);
  await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: true }, staff);

  const asVisitor = await app.inject('GET', `/api/flavors/${flavor.body.id}`);
  assert.equal(asVisitor.body.reviews.length, 0);

  const asStaff = await app.inject('GET', `/api/flavors/${flavor.body.id}`, {}, staff);
  assert.equal(asStaff.body.reviews.length, 1);
});

// TR-024: search, filter-by-tag, filter-by-minimum-average-rating, and sort parameters.
test('TR-024: name search returns only flavors whose name matches', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const choc = await app.inject('POST', '/api/flavors', { name: 'Chocolate Chip' }, staff);
  await app.inject('POST', '/api/flavors', { name: 'Vanilla Bean' }, staff);

  const res = await app.inject('GET', '/api/flavors?name=choc');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.map(f => f.id), [choc.body.id]);
});

test('TR-024: tag filter returns only flavors containing the tag', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const vegan = await app.inject('POST', '/api/flavors', { name: 'Mint', tags: ['vegan'] }, staff);
  await app.inject('POST', '/api/flavors', { name: 'Toffee', tags: ['nutty'] }, staff);

  const res = await app.inject('GET', '/api/flavors?tags=vegan');
  assert.deepEqual(res.body.map(f => f.id), [vegan.body.id]);
});

test('TR-024: min_rating filter returns only flavors meeting the average rating threshold', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const high = await app.inject('POST', '/api/flavors', { name: 'Top Rated' }, staff);
  const low = await app.inject('POST', '/api/flavors', { name: 'Low Rated' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: high.body.id, rating: 5 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: low.body.id, rating: 2 }, bob);

  const res = await app.inject('GET', '/api/flavors?min_rating=4');
  assert.deepEqual(res.body.map(f => f.id), [high.body.id]);
});

test('TR-024: sort=rating orders flavors by average rating descending', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const low = await app.inject('POST', '/api/flavors', { name: 'Bland' }, staff);
  const high = await app.inject('POST', '/api/flavors', { name: 'Amazing' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: low.body.id, rating: 2 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: high.body.id, rating: 5 }, bob);

  const res = await app.inject('GET', '/api/flavors?sort=rating');
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.map(f => f.id), [high.body.id, low.body.id]);
});

test('TR-024: sort=popularity orders flavors by visible review count per DEC-004', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const popular = await app.inject('POST', '/api/flavors', { name: 'Crowd Favorite' }, staff);
  const quiet = await app.inject('POST', '/api/flavors', { name: 'Rarely Reviewed' }, staff);
  const alice = await login(app, 'alice@example.com');
  const bob = await login(app, 'bob@example.com');
  await app.inject('POST', '/api/reviews', { flavor_id: popular.body.id, rating: 3 }, alice);
  await app.inject('POST', '/api/reviews', { flavor_id: popular.body.id, rating: 4 }, bob);

  const res = await app.inject('GET', '/api/flavors?sort=popularity');
  assert.deepEqual(res.body.map(f => f.id), [popular.body.id, quiet.body.id]);
});

// TR-025: registration/sign-in via /api/auth/login creates a server-side session.
test('TR-025: signing in with an email and password returns 200 and a session cookie', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/auth/login', { email: 'newuser@example.com', password: 'secret123' });
  assert.ok(res.status === 200 || res.status === 201);
  assert.match(res.headers['Set-Cookie'], /sessionId=/);
  assert.ok(res.body.sessionId);
});

test('TR-025: a subsequent request with the session cookie is treated as signed-in', async () => {
  const app = await createApp();
  const signIn = await app.inject('POST', '/api/auth/login', { email: 'member2@example.com', password: 'hunter2' });
  const me = await app.inject('GET', '/api/me', {}, signIn.body.sessionId);
  assert.equal(me.status, 200);
  assert.equal(me.body.email, 'member2@example.com');
});

// TR-026: staff role resolution from the DEC-012 allowlist.
test('TR-026: an allowlisted email resolves to staff and can access staff-only endpoints', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const res = await app.inject('GET', '/api/staff/test', {}, staff);
  assert.equal(res.status, 200);
});

test('TR-026: a non-allowlisted email resolves to member and is forbidden from staff-only endpoints', async () => {
  const app = await createApp();
  const member = await login(app, 'rando@example.com');
  const res = await app.inject('GET', '/api/staff/test', {}, member);
  assert.equal(res.status, 403);
  assert.equal(res.body.error.code, 'FORBIDDEN');
});

// TR-027: member actions require authentication.
test('TR-027: creating, editing, and deleting a review without a session each return 401 per DEC-006', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Raspberry' }, staff);

  const create = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 });
  assert.equal(create.status, 401);
  assert.equal(create.body.error.code, 'UNAUTHORIZED');
  assert.equal(typeof create.body.error.message, 'string');

  const owner = await login(app, 'owner@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, owner);

  const edit = await app.inject('PUT', `/api/reviews/${review.body.id}`, { rating: 5 });
  assert.equal(edit.status, 401);
  assert.equal(edit.body.error.code, 'UNAUTHORIZED');

  const del = await app.inject('DELETE', `/api/reviews/${review.body.id}`);
  assert.equal(del.status, 401);
  assert.equal(del.body.error.code, 'UNAUTHORIZED');
});

// TR-028: staff actions require the staff role.
test('TR-028: a member session is forbidden from staff-only moderation actions; a staff session succeeds', async () => {
  const app = await createApp();
  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Caramel' }, staff);
  const author = await login(app, 'author@example.com');
  const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, author);
  const member = await login(app, 'onlooker@example.com');

  const memberHide = await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: true }, member);
  assert.equal(memberHide.status, 403);
  assert.equal(memberHide.body.error.code, 'FORBIDDEN');

  const memberRemoveFlavor = await app.inject('DELETE', `/api/flavors/${flavor.body.id}`, {}, member);
  assert.equal(memberRemoveFlavor.status, 403);
  assert.equal(memberRemoveFlavor.body.error.code, 'FORBIDDEN');

  const staffHide = await app.inject('PATCH', `/api/reviews/${review.body.id}`, { hidden: true }, staff);
  assert.equal(staffHide.status, 200);
  assert.equal(staffHide.body.hidden, true);

  const staffRemoveFlavor = await app.inject('DELETE', `/api/flavors/${flavor.body.id}`, {}, staff);
  assert.equal(staffRemoveFlavor.status, 204);
});

// TR-029: the DEC-006 error schema is consistent across validation, auth, authorization, not-found, and conflict errors.
test('TR-029: representative /api routes each return the DEC-006 error schema with the correct status', async () => {
  const app = await createApp();

  const badLogin = await app.inject('POST', '/api/auth/login', {});
  assert.equal(badLogin.status, 400);
  assert.equal(typeof badLogin.body.error.code, 'string');
  assert.equal(typeof badLogin.body.error.message, 'string');

  const noSession = await app.inject('GET', '/api/me');
  assert.equal(noSession.status, 401);
  assert.equal(typeof noSession.body.error.code, 'string');
  assert.equal(typeof noSession.body.error.message, 'string');

  const member = await login(app, 'guest@example.com');
  const forbidden = await app.inject('GET', '/api/staff/test', {}, member);
  assert.equal(forbidden.status, 403);
  assert.equal(typeof forbidden.body.error.code, 'string');
  assert.equal(typeof forbidden.body.error.message, 'string');

  const missing = await app.inject('GET', '/api/flavors/does-not-exist');
  assert.equal(missing.status, 404);
  assert.equal(typeof missing.body.error.code, 'string');
  assert.equal(typeof missing.body.error.message, 'string');

  const staff = await staffSession(app);
  const flavor = await app.inject('POST', '/api/flavors', { name: 'Lemon' }, staff);
  await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4 }, member);
  const conflict = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 5 }, member);
  assert.equal(conflict.status, 409);
  assert.equal(typeof conflict.body.error.code, 'string');
  assert.equal(typeof conflict.body.error.message, 'string');
});

// TR-030: a corrupted persistence file starts the server with an empty dataset and diagnoses mutations.
test('TR-030: the store tracks a load failure via getLoadError() instead of throwing on startup', () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-load-'));
  try {
    const file = join(dir, 'db.json');
    writeFileSync(file, '{not valid json');
    const store = createStore({ file });
    assert.ok(store.getLoadError());
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('TR-030: when persistence failed to load, GET /api/flavors returns 200 with an empty list and mutations return a 503 diagnostic', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-load-'));
  try {
    const file = join(dir, 'db.json');
    writeFileSync(file, '{not valid json');
    const store = createStore({ file });
    const app = await createApp({ store });

    const catalog = await app.inject('GET', '/api/flavors');
    assert.equal(catalog.status, 200);
    assert.deepEqual(catalog.body, []);

    const create = await app.inject('POST', '/api/auth/login', { email: 'newuser@example.com' });
    assert.ok(create.status >= 400 && create.status < 600);
    assert.equal(create.body.error.code, 'SERVICE_UNAVAILABLE');
    assert.equal(typeof create.body.error.message, 'string');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

// TR-031: a write-through failure during a mutation is reported as an error and is not applied.
test('TR-031: a write failure during a mutation returns a non-2xx DEC-006 error and the mutation is not applied', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-write-'));
  try {
    const blocker = join(dir, 'blocker');
    writeFileSync(blocker, 'not a directory');
    const file = join(blocker, 'db.json');
    const store = createStore({ file });
    const app = await createApp({ store });

    const attempt = await app.inject('POST', '/api/auth/login', { email: 'newuser@example.com' });
    assert.ok(attempt.status >= 400 && attempt.status < 600);
    assert.equal(attempt.body.error.code, 'INTERNAL_ERROR');
    assert.equal(typeof attempt.body.error.message, 'string');

    const listing = await app.inject('GET', '/api/flavors');
    assert.equal(listing.status, 200);
    assert.equal(listing.body.length, 0);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
