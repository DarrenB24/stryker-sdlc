import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';
import { startSession } from '../lib/accounts.js';
import { renderAddForm, renderEditForm } from '../public/features/flavor-editing.js';

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function createStaffHeaders(app, email = 'staff@example.com') {
  const user = app.store.collection('users').insert({ email, passwordHash: 'x', isStaff: true });
  const { token } = startSession(app.store, user.id);
  return { cookie: 'sid=' + token };
}

async function createNonStaffHeaders(app, email = 'regular@example.com') {
  const user = app.store.collection('users').insert({ email, passwordHash: 'x', isStaff: false });
  const { token } = startSession(app.store, user.id);
  return { cookie: 'sid=' + token };
}

test('FR-009: staff POST /api/flavors with name, description and tags creates the flavor', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    name: 'Vanilla Bean',
    description: 'Classic vanilla bean flavor.',
    tags: 'sweet, classic, dairy',
  }, headers);

  assert.equal(res.status, 200);
  assert.equal(res.body.flavor.name, 'Vanilla Bean');
  assert.equal(res.body.flavor.description, 'Classic vanilla bean flavor.');
  assert.ok(Array.isArray(res.body.flavor.tags));
  assert.deepEqual(res.body.flavor.tags, ['sweet', 'classic', 'dairy']);
  assert.ok(res.body.flavor.id);

  const stored = app.store.collection('flavors').get(res.body.flavor.id);
  assert.ok(stored);
  assert.equal(stored.name, 'Vanilla Bean');
});

test('FR-009: staff POST /api/flavors with zero tags creates the flavor with an empty tags array', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    name: 'Plain',
    description: 'No tags here.',
  }, headers);

  assert.equal(res.status, 200);
  assert.deepEqual(res.body.flavor.tags, []);
});

test('FR-009: signed-out visitor POST /api/flavors is refused with 401', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/flavors', {
    name: 'Mint',
    description: 'Mint flavor.',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign-in required');
});

test('FR-009: signed-in non-staff account POST /api/flavors is refused with 403', async () => {
  const app = await createApp();
  const headers = await createNonStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    name: 'Mint',
    description: 'Mint flavor.',
  }, headers);

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff privileges required');
});

test('FR-009: POST /api/flavors missing name is rejected with 400 and a clear error message', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    description: 'No name here.',
  }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: name');
});

test('FR-009: POST /api/flavors missing description is rejected with 400 and a clear error message', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    name: 'Strawberry',
  }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: description');
});

test('FR-009: POST /api/flavors missing both name and description is rejected with 400 listing both fields', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {}, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required fields: name, description');
});

test('FR-009: POST /api/flavors with a name over 200 characters is rejected with 400', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    name: 'x'.repeat(201),
    description: 'Valid description.',
  }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Name must be 200 characters or fewer');
});

test('FR-009: POST /api/flavors with a description over 2000 characters is rejected with 400', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const res = await app.inject('POST', '/api/flavors', {
    name: 'Valid Name',
    description: 'y'.repeat(2001),
  }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Description must be 2000 characters or fewer');
});

test('FR-010: staff PUT /api/flavors/:id updates name, description and tags, refreshing updatedAt', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const createRes = await app.inject('POST', '/api/flavors', {
    name: 'Original',
    description: 'Original description.',
    tags: 'a,b',
  }, headers);
  const flavorId = createRes.body.flavor.id;
  const originalUpdatedAt = createRes.body.flavor.updatedAt;

  await wait(5);

  const putRes = await app.inject('PUT', '/api/flavors/' + flavorId, {
    name: 'Updated Name',
    description: 'Updated description.',
    tags: 'c, d, e',
  }, headers);

  assert.equal(putRes.status, 200);
  assert.equal(putRes.body.flavor.name, 'Updated Name');
  assert.equal(putRes.body.flavor.description, 'Updated description.');
  assert.deepEqual(putRes.body.flavor.tags, ['c', 'd', 'e']);
  assert.notEqual(putRes.body.flavor.updatedAt, originalUpdatedAt);

  const stored = app.store.collection('flavors').get(flavorId);
  assert.equal(stored.name, 'Updated Name');
});

test('FR-010: staff PUT /api/flavors/:id with only one field leaves the others unchanged', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const createRes = await app.inject('POST', '/api/flavors', {
    name: 'Original',
    description: 'Original description.',
    tags: 'a,b',
  }, headers);
  const flavorId = createRes.body.flavor.id;

  const putRes = await app.inject('PUT', '/api/flavors/' + flavorId, {
    name: 'Only Name Changed',
  }, headers);

  assert.equal(putRes.status, 200);
  assert.equal(putRes.body.flavor.name, 'Only Name Changed');
  assert.equal(putRes.body.flavor.description, 'Original description.');
  assert.deepEqual(putRes.body.flavor.tags, ['a', 'b']);
});

test('FR-010: signed-out visitor PUT /api/flavors/:id is refused with 401', async () => {
  const app = await createApp();
  const staffHeaders = await createStaffHeaders(app);
  const createRes = await app.inject('POST', '/api/flavors', {
    name: 'Original',
    description: 'Original description.',
  }, staffHeaders);
  const flavorId = createRes.body.flavor.id;

  const res = await app.inject('PUT', '/api/flavors/' + flavorId, {
    name: 'Changed',
  });

  assert.equal(res.status, 401);
  assert.equal(res.body.error, 'Sign-in required');
});

test('FR-010: signed-in non-staff account PUT /api/flavors/:id is refused with 403', async () => {
  const app = await createApp();
  const staffHeaders = await createStaffHeaders(app);
  const createRes = await app.inject('POST', '/api/flavors', {
    name: 'Original',
    description: 'Original description.',
  }, staffHeaders);
  const flavorId = createRes.body.flavor.id;

  const nonStaffHeaders = await createNonStaffHeaders(app);
  const res = await app.inject('PUT', '/api/flavors/' + flavorId, {
    name: 'Changed',
  }, nonStaffHeaders);

  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff privileges required');
});

test('FR-010: PUT /api/flavors/:id on a nonexistent id (staff, signed-in) returns 404', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);

  const res = await app.inject('PUT', '/api/flavors/does-not-exist', {
    name: 'Changed',
  }, headers);

  assert.equal(res.status, 404);
});

test('FR-010: PUT /api/flavors/:id on a nonexistent id while signed out still returns 401, not 404', async () => {
  const app = await createApp();

  const res = await app.inject('PUT', '/api/flavors/does-not-exist', {
    name: 'Changed',
  });

  assert.equal(res.status, 401);
});

test('FR-010: PUT /api/flavors/:id on a nonexistent id while signed in but not staff still returns 403, not 404', async () => {
  const app = await createApp();
  const headers = await createNonStaffHeaders(app);

  const res = await app.inject('PUT', '/api/flavors/does-not-exist', {
    name: 'Changed',
  }, headers);

  assert.equal(res.status, 403);
});

test('FR-010: PUT /api/flavors/:id with a blank name is rejected with 400', async () => {
  const app = await createApp();
  const headers = await createStaffHeaders(app);
  const createRes = await app.inject('POST', '/api/flavors', {
    name: 'Original',
    description: 'Original description.',
  }, headers);
  const flavorId = createRes.body.flavor.id;

  const res = await app.inject('PUT', '/api/flavors/' + flavorId, {
    name: '   ',
  }, headers);

  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Missing required field: name');
});

test('FR-009: renderAddForm contains the add-flavor form fields and button', () => {
  const html = renderAddForm();
  assert.match(html, /<form data-add-flavor-form>/);
  assert.match(html, /name="name"/);
  assert.match(html, /name="description"/);
  assert.match(html, /name="tags"/);
  assert.match(html, /Add flavor/);
});

test('FR-009: renderAddForm shows a field-error for name under the Name field', () => {
  const html = renderAddForm({ name: 'Name must be 200 characters or fewer' });
  assert.match(html, /class="field-error"/);
  assert.ok(html.includes('Name must be 200 characters or fewer'));
});

test('FR-009: renderAddForm shows a field-error for description under the Description field', () => {
  const html = renderAddForm({ description: 'Missing required field: description' });
  assert.match(html, /class="field-error"/);
  assert.ok(html.includes('Missing required field: description'));
});

test('FR-010: renderEditForm contains the edit-flavor form fields, values, save and cancel buttons', () => {
  const flavor = {
    id: 'flavor-123',
    name: 'Chocolate',
    description: 'Rich chocolate flavor.',
    tags: ['sweet', 'cocoa'],
  };
  const html = renderEditForm(flavor);

  assert.match(html, /<form data-edit-flavor-form data-id="flavor-123">/);
  assert.match(html, /name="name"/);
  assert.ok(html.includes('Chocolate'));
  assert.ok(html.includes('Rich chocolate flavor.'));
  assert.match(html, /name="tags"/);
  assert.ok(html.includes('sweet, cocoa'));
  assert.match(html, /Save changes/);
  assert.match(html, /<button type="button" data-cancel-edit>Cancel<\/button>/);
});

test('FR-010: renderEditForm shows field-error text when errors are provided', () => {
  const flavor = {
    id: 'flavor-123',
    name: 'Chocolate',
    description: 'Rich chocolate flavor.',
    tags: [],
  };
  const html = renderEditForm(flavor, { name: 'Missing required field: name' });

  assert.match(html, /class="field-error"/);
  assert.ok(html.includes('Missing required field: name'));
});
