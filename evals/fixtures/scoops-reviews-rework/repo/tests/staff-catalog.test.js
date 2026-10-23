import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';

import { createApp } from '../server.js';
import { toStaffFlavor } from '../routes/staff-catalog.js';
import {
  renderStaffFlavorsTable,
  renderAddFlavorForm,
  renderEditFlavorForm,
  renderAddTagForm,
  renderStaffCatalog,
  default as staffCatalogFeature,
} from '../public/features/staff-catalog.js';

const STAFF_EMAIL = 'staff@example.com';
const NON_STAFF_EMAIL = 'member@example.com';

const allowlistPath = path.join(os.tmpdir(), `staff-allowlist-${crypto.randomUUID()}.json`);
fs.writeFileSync(allowlistPath, JSON.stringify([STAFF_EMAIL]));
process.env.STAFF_ALLOWLIST_FILE = allowlistPath;

function futureIso(hours = 1) {
  return new Date(Date.now() + hours * 60 * 60 * 1000).toISOString();
}

function makeSession(store, email) {
  const member = store.collection('members').insert({
    email,
    passwordHash: 'salt:hash',
    displayName: email.split('@')[0],
  });
  const session = store.collection('sessions').insert({
    memberId: member.id,
    expiresAt: futureIso(),
  });
  return { member, cookie: `sid=${session.id}` };
}

async function setup() {
  const app = await createApp();
  const store = app.store;
  const staff = makeSession(store, STAFF_EMAIL);
  const nonStaff = makeSession(store, NON_STAFF_EMAIL);
  const vanillaTag = store.collection('tags').insert({ name: 'Vanilla' });
  const chocolateTag = store.collection('tags').insert({ name: 'Chocolate' });
  return { app, store, staffCookie: staff.cookie, nonStaffCookie: nonStaff.cookie, vanillaTag, chocolateTag };
}

// ---------- GET /api/staff-catalog/flavors ----------

test('GET /api/staff-catalog/flavors - 403 when not signed in', async () => {
  const { app } = await setup();
  const res = await app.inject('GET', '/api/staff-catalog/flavors');
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff access required');
});

test('GET /api/staff-catalog/flavors - 403 when signed in as non-staff', async () => {
  const { app, nonStaffCookie } = await setup();
  const res = await app.inject('GET', '/api/staff-catalog/flavors', undefined, { cookie: nonStaffCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff access required');
});

test('GET /api/staff-catalog/flavors - returns active and archived flavors with raw (non-null-forced) averageRating', async () => {
  const { app, store, staffCookie } = await setup();
  const active = store.collection('flavors').insert({
    name: 'Mint',
    description: 'Minty',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
  });
  const archived = store.collection('flavors').insert({
    name: 'Rocky Road',
    description: 'Rocky',
    status: 'archived',
    averageRating: 4.5,
    reviewCount: 0,
    tags: [],
  });

  const res = await app.inject('GET', '/api/staff-catalog/flavors', undefined, { cookie: staffCookie });
  assert.equal(res.status, 200);
  assert.ok(Array.isArray(res.body.flavors));
  const ids = res.body.flavors.map((f) => f.id);
  assert.ok(ids.includes(active.id));
  assert.ok(ids.includes(archived.id));

  const archivedOut = res.body.flavors.find((f) => f.id === archived.id);
  assert.equal(archivedOut.status, 'archived');
  // raw staff view must NOT force averageRating to null for zero-review flavors
  assert.equal(archivedOut.averageRating, 4.5);
});

// ---------- POST /api/staff-catalog/flavors ----------

test('POST /api/staff-catalog/flavors - 403 for non-staff', async () => {
  const { app, nonStaffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors',
    { name: 'Vanilla Bean', description: 'Classic' },
    { cookie: nonStaffCookie }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff access required');
});

test('POST /api/staff-catalog/flavors - 400 when name is missing', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors',
    { description: 'Classic' },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 400);
  assert.equal(typeof res.body.error, 'string');
});

test('POST /api/staff-catalog/flavors - 400 when description is missing', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors',
    { name: 'Vanilla Bean' },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 400);
  assert.equal(typeof res.body.error, 'string');
});

test('POST /api/staff-catalog/flavors - 400 for unknown tag', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors',
    { name: 'Vanilla Bean', description: 'Classic', tags: ['NotARealTag'] },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 400);
  assert.ok(res.body.error.includes('Unknown tag: NotARealTag'));
});

test('POST /api/staff-catalog/flavors - 201 creates active flavor with valid tags', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors',
    { name: 'Vanilla Bean', description: 'Classic', tags: ['Vanilla'] },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 201);
  assert.equal(res.body.flavor.name, 'Vanilla Bean');
  assert.equal(res.body.flavor.description, 'Classic');
  assert.deepEqual(res.body.flavor.tags, ['Vanilla']);
  assert.equal(res.body.flavor.status, 'active');
  assert.equal(res.body.flavor.averageRating, null);
  assert.equal(res.body.flavor.reviewCount, 0);

  const listRes = await app.inject('GET', '/api/staff-catalog/flavors', undefined, { cookie: staffCookie });
  assert.ok(listRes.body.flavors.some((f) => f.id === res.body.flavor.id));
});

test('POST /api/staff-catalog/flavors - tags defaults to empty array when omitted', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors',
    { name: 'Plain', description: 'No tags' },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 201);
  assert.deepEqual(res.body.flavor.tags, []);
});

// ---------- PUT /api/staff-catalog/flavors/:id ----------

test('PUT /api/staff-catalog/flavors/:id - 403 for non-staff', async () => {
  const { app, store, nonStaffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'Original',
    description: 'Desc',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
  });
  const res = await app.inject(
    'PUT',
    `/api/staff-catalog/flavors/${flavor.id}`,
    { name: 'Changed' },
    { cookie: nonStaffCookie }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff access required');
});

test('PUT /api/staff-catalog/flavors/:id - 404 when flavor does not exist', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'PUT',
    '/api/staff-catalog/flavors/does-not-exist',
    { name: 'Changed' },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Flavor not found');
});

test('PUT /api/staff-catalog/flavors/:id - 400 for unknown tag', async () => {
  const { app, store, staffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'Original',
    description: 'Desc',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
  });
  const res = await app.inject(
    'PUT',
    `/api/staff-catalog/flavors/${flavor.id}`,
    { tags: ['Bogus'] },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 400);
  assert.ok(res.body.error.includes('Unknown tag: Bogus'));
});

test('PUT /api/staff-catalog/flavors/:id - updates only the provided fields', async () => {
  const { app, store, staffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'Original',
    description: 'Original Desc',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: ['Vanilla'],
  });
  const res = await app.inject(
    'PUT',
    `/api/staff-catalog/flavors/${flavor.id}`,
    { name: 'Updated Name' },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.flavor.name, 'Updated Name');
  assert.equal(res.body.flavor.description, 'Original Desc');
  assert.deepEqual(res.body.flavor.tags, ['Vanilla']);
});

test('PUT /api/staff-catalog/flavors/:id - updates tags when provided', async () => {
  const { app, store, staffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'Original',
    description: 'Original Desc',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
  });
  const res = await app.inject(
    'PUT',
    `/api/staff-catalog/flavors/${flavor.id}`,
    { tags: ['Vanilla', 'Chocolate'] },
    { cookie: staffCookie }
  );
  assert.equal(res.status, 200);
  assert.deepEqual(res.body.flavor.tags.sort(), ['Chocolate', 'Vanilla']);
});

// ---------- POST /api/staff-catalog/flavors/:id/archive ----------

test('POST /api/staff-catalog/flavors/:id/archive - 403 for non-staff', async () => {
  const { app, store, nonStaffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'Original',
    description: 'Desc',
    status: 'active',
    averageRating: null,
    reviewCount: 0,
    tags: [],
  });
  const res = await app.inject(
    'POST',
    `/api/staff-catalog/flavors/${flavor.id}/archive`,
    undefined,
    { cookie: nonStaffCookie }
  );
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff access required');
});

test('POST /api/staff-catalog/flavors/:id/archive - 404 when flavor does not exist', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject(
    'POST',
    '/api/staff-catalog/flavors/does-not-exist/archive',
    undefined,
    { cookie: staffCookie }
  );
  assert.equal(res.status, 404);
  assert.equal(res.body.error, 'Flavor not found');
});

test('POST /api/staff-catalog/flavors/:id/archive - 400 when already archived', async () => {
  const { app, store, staffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'Already',
    description: 'Desc',
    status: 'archived',
    averageRating: null,
    reviewCount: 0,
    tags: [],
  });
  const res = await app.inject(
    'POST',
    `/api/staff-catalog/flavors/${flavor.id}/archive`,
    undefined,
    { cookie: staffCookie }
  );
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Flavor is already archived');
});

test('POST /api/staff-catalog/flavors/:id/archive - archives flavor and preserves it and its reviews', async () => {
  const { app, store, staffCookie } = await setup();
  const flavor = store.collection('flavors').insert({
    name: 'ToArchive',
    description: 'Desc',
    status: 'active',
    averageRating: 4,
    reviewCount: 2,
    tags: [],
  });
  const review = store.collection('reviews').insert({
    flavorId: flavor.id,
    memberId: 'some-member',
    rating: 5,
    text: 'Great!',
    status: 'visible',
  });

  const res = await app.inject(
    'POST',
    `/api/staff-catalog/flavors/${flavor.id}/archive`,
    undefined,
    { cookie: staffCookie }
  );
  assert.equal(res.status, 200);
  assert.equal(res.body.flavor.status, 'archived');

  const stillThere = store.collection('flavors').get(flavor.id);
  assert.ok(stillThere);
  assert.equal(stillThere.status, 'archived');

  const reviewStillThere = store.collection('reviews').get(review.id);
  assert.ok(reviewStillThere);
  assert.equal(reviewStillThere.flavorId, flavor.id);

  const listRes = await app.inject('GET', '/api/staff-catalog/flavors', undefined, { cookie: staffCookie });
  assert.ok(listRes.body.flavors.some((f) => f.id === flavor.id && f.status === 'archived'));
});

// ---------- POST /api/staff-catalog/tags ----------

test('POST /api/staff-catalog/tags - 403 for non-staff', async () => {
  const { app, nonStaffCookie } = await setup();
  const res = await app.inject('POST', '/api/staff-catalog/tags', { name: 'Fruity' }, { cookie: nonStaffCookie });
  assert.equal(res.status, 403);
  assert.equal(res.body.error, 'Staff access required');
});

test('POST /api/staff-catalog/tags - 400 when name is missing', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject('POST', '/api/staff-catalog/tags', {}, { cookie: staffCookie });
  assert.equal(res.status, 400);
  assert.equal(typeof res.body.error, 'string');
});

test('POST /api/staff-catalog/tags - 400 when name already exists', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject('POST', '/api/staff-catalog/tags', { name: 'Vanilla' }, { cookie: staffCookie });
  assert.equal(res.status, 400);
  assert.equal(res.body.error, 'Tag already exists');
});

test('POST /api/staff-catalog/tags - 201 creates new tag', async () => {
  const { app, staffCookie } = await setup();
  const res = await app.inject('POST', '/api/staff-catalog/tags', { name: 'Fruity' }, { cookie: staffCookie });
  assert.equal(res.status, 201);
  assert.equal(res.body.tag.name, 'Fruity');
  assert.ok(res.body.tag.id);

  const catalogTagsRes = await app.inject('GET', '/api/catalog/tags');
  assert.ok(catalogTagsRes.body.tags.some((t) => t.name === 'Fruity'));
});

// ---------- toStaffFlavor pure function ----------

test('toStaffFlavor returns the raw stored shape without null-forcing averageRating', () => {
  const flavor = {
    id: 'abc',
    name: 'Peach',
    description: 'Fuzzy',
    tags: ['Fruity'],
    status: 'active',
    averageRating: 3.3,
    reviewCount: 0,
    createdAt: 'x',
    updatedAt: 'y',
  };
  const out = toStaffFlavor(flavor);
  assert.deepEqual(out, {
    id: 'abc',
    name: 'Peach',
    description: 'Fuzzy',
    tags: ['Fruity'],
    status: 'active',
    averageRating: 3.3,
    reviewCount: 0,
  });
});

// ---------- UI pure render functions ----------

test('renderStaffFlavorsTable - empty state', () => {
  const out = renderStaffFlavorsTable([]);
  assert.ok(out.includes('card'));
  assert.ok(out.includes('empty'));
  assert.ok(out.includes('No flavors yet.'));
});

test('renderStaffFlavorsTable - renders flavor rows with badges and actions', () => {
  const flavors = [
    {
      id: 'f1',
      name: 'Strawberry',
      description: 'Sweet and red',
      tags: ['Fruity'],
      status: 'active',
      averageRating: 4.2,
      reviewCount: 3,
    },
    {
      id: 'f2',
      name: 'Old Flavor',
      description: 'Gone',
      tags: [],
      status: 'archived',
      averageRating: null,
      reviewCount: 0,
    },
  ];
  const out = renderStaffFlavorsTable(flavors);
  assert.ok(out.includes('table'));

  assert.ok(out.includes('Strawberry'));
  assert.ok(out.includes('Sweet and red'));
  assert.ok(out.includes('Fruity'));
  assert.ok(out.includes('active'));
  assert.ok(out.includes('data-action="edit-flavor"') && out.includes('data-id="f1"'));
  assert.ok(out.includes('data-action="archive-flavor"') && out.includes('data-id="f1"'));
  assert.ok(out.includes('Edit'));
  assert.ok(out.includes('Archive'));

  assert.ok(out.includes('Old Flavor'));
  assert.ok(out.includes('archived'));
  assert.ok(out.includes('data-id="f2"'));

  // archived row must not have an archive-flavor button for f2
  const archiveButtonForF2 = /data-action="archive-flavor"\s+data-id="f2"/.test(out)
    || /data-id="f2"\s+data-action="archive-flavor"/.test(out);
  assert.equal(archiveButtonForF2, false);
});

test('renderAddFlavorForm - contains form fields and tag checkboxes', () => {
  const tags = [
    { id: 't1', name: 'Vanilla' },
    { id: 't2', name: 'Chocolate' },
  ];
  const out = renderAddFlavorForm(tags);
  assert.ok(out.includes('id="add-flavor-form"'));
  assert.ok(out.includes('name="name"'));
  assert.ok(out.includes('name="description"'));
  assert.ok(out.includes('<input type="checkbox" name="tags" value="Vanilla">'));
  assert.ok(out.includes('<input type="checkbox" name="tags" value="Chocolate">'));
  assert.ok(out.includes('Vanilla'));
  assert.ok(out.includes('Chocolate'));
  assert.ok(out.includes('Add Flavor'));
});

test('renderEditFlavorForm - pre-fills values and checks existing tags', () => {
  const flavor = {
    id: 'f1',
    name: 'Strawberry',
    description: 'Sweet and red',
    tags: ['Vanilla'],
    status: 'active',
  };
  const tags = [
    { id: 't1', name: 'Vanilla' },
    { id: 't2', name: 'Chocolate' },
  ];
  const out = renderEditFlavorForm(flavor, tags);
  assert.ok(out.includes('data-id="f1"'));
  assert.ok(out.includes('name="name"') && out.includes('value="Strawberry"'));
  assert.ok(out.includes('Sweet and red'));
  assert.ok(out.includes('data-action="save-flavor"'));
  assert.ok(out.includes('Save'));

  // Vanilla checkbox must be checked, Chocolate must not
  const vanillaCheckboxMatch = out.match(/<input[^>]*name="tags"[^>]*value="Vanilla"[^>]*>/);
  assert.ok(vanillaCheckboxMatch);
  assert.ok(vanillaCheckboxMatch[0].includes('checked'));

  const chocolateCheckboxMatch = out.match(/<input[^>]*name="tags"[^>]*value="Chocolate"[^>]*>/);
  assert.ok(chocolateCheckboxMatch);
  assert.equal(chocolateCheckboxMatch[0].includes('checked'), false);
});

test('renderAddTagForm - contains form fields', () => {
  const out = renderAddTagForm();
  assert.ok(out.includes('id="add-tag-form"'));
  assert.ok(out.includes('name="name"'));
  assert.ok(out.includes('Add Tag'));
});

test('renderStaffCatalog - shows staff access required when not staff', () => {
  const out = renderStaffCatalog({ isStaff: false });
  assert.ok(out.includes('Staff access required'));
});

test('renderStaffCatalog - composes sub-renders when staff', () => {
  const flavors = [
    { id: 'f1', name: 'Strawberry', description: 'Sweet', tags: [], status: 'active', averageRating: null, reviewCount: 0 },
  ];
  const tags = [{ id: 't1', name: 'Vanilla' }];
  const out = renderStaffCatalog({ isStaff: true, flavors, tags });
  assert.ok(out.includes(renderStaffFlavorsTable(flavors)));
  assert.ok(out.includes(renderAddFlavorForm(tags)));
  assert.ok(out.includes(renderAddTagForm()));
});

test('renderStaffCatalog - shows inline edit form in place when editingId matches', () => {
  const flavors = [
    { id: 'f1', name: 'Strawberry', description: 'Sweet', tags: [], status: 'active', averageRating: null, reviewCount: 0 },
  ];
  const tags = [{ id: 't1', name: 'Vanilla' }];
  const out = renderStaffCatalog({ isStaff: true, flavors, tags, editingId: 'f1' });
  assert.ok(out.includes(renderEditFlavorForm(flavors[0], tags)));
});

test('renderStaffCatalog - surfaces error messages', () => {
  const out = renderStaffCatalog({
    isStaff: true,
    flavors: [],
    tags: [],
    errors: { addFlavor: 'Unknown tag: Bogus', addTag: 'Tag already exists' },
  });
  assert.ok(out.includes('class="error"'));
  assert.ok(out.includes('Unknown tag: Bogus'));
  assert.ok(out.includes('Tag already exists'));
});

// ---------- default export shape ----------

test('default export has the expected feature shape', () => {
  assert.equal(staffCatalogFeature.id, 'staff-catalog');
  assert.equal(staffCatalogFeature.title, 'Staff: Flavors');
  assert.equal(staffCatalogFeature.order, 20);
  assert.equal(typeof staffCatalogFeature.mount, 'function');
});

test('mount renders "Staff access required" and makes no staff-catalog calls when not staff', async () => {
  const calls = [];
  const fakeApi = {
    get: async (p) => {
      calls.push(['get', p]);
      if (p === '/api/auth/me') return { member: null, isStaff: false };
      throw new Error('unexpected call: ' + p);
    },
    post: async (p) => {
      calls.push(['post', p]);
      throw new Error('unexpected call: ' + p);
    },
    put: async (p) => {
      calls.push(['put', p]);
      throw new Error('unexpected call: ' + p);
    },
    patch: async (p) => {
      calls.push(['patch', p]);
      throw new Error('unexpected call: ' + p);
    },
    del: async (p) => {
      calls.push(['del', p]);
      throw new Error('unexpected call: ' + p);
    },
  };
  const element = { innerHTML: '' };
  const ctx = {
    api: fakeApi,
    toast: () => {},
    events: { on: () => {}, emit: () => {} },
    navigate: () => {},
  };

  const cleanup = await staffCatalogFeature.mount(element, ctx);
  assert.ok(element.innerHTML.includes('Staff access required'));
  assert.deepEqual(calls, [['get', '/api/auth/me']]);
  assert.equal(typeof cleanup, 'function');
  assert.doesNotThrow(() => cleanup());
});
