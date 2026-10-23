// TR-042: data persistence load and write-through. Verifies that restarting the server (a fresh
// createApp/createStore pointed at the same file) retains previously created flavors and reviews,
// and that each create/edit/delete mutation is reflected in the file the store writes through to.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.js';
import { createStore } from '../lib/store.js';

async function login(app, email) {
  const res = await app.inject('POST', '/api/auth/login', { email });
  return res.body.sessionId;
}

function readFile(file) {
  return JSON.parse(readFileSync(file, 'utf8'));
}

test('TR-042: restarting the server retains previously created flavors and reviews', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-delivery-'));
  try {
    const file = join(dir, 'db.json');
    const first = await createApp({ store: createStore({ file }) });
    const staff = await login(first, 'admin@example.com');
    const flavor = await first.inject('POST', '/api/flavors', { name: 'Pistachio' }, staff);
    const member = await login(first, 'member@example.com');
    const review = await first.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 4, text: 'Great' }, member);

    const restarted = await createApp({ store: createStore({ file }) });
    const flavorAfterRestart = await restarted.inject('GET', `/api/flavors/${flavor.body.id}`);
    assert.equal(flavorAfterRestart.status, 200);
    assert.equal(flavorAfterRestart.body.name, 'Pistachio');
    assert.equal(flavorAfterRestart.body.reviews.length, 1);
    assert.equal(flavorAfterRestart.body.reviews[0].id, review.body.id);
    assert.equal(flavorAfterRestart.body.reviews[0].rating, 4);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('TR-042: creating a flavor writes through to the persisted file immediately', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-delivery-'));
  try {
    const file = join(dir, 'db.json');
    const app = await createApp({ store: createStore({ file }) });
    const staff = await login(app, 'admin@example.com');
    const flavor = await app.inject('POST', '/api/flavors', { name: 'Mango Sorbet' }, staff);

    const onDisk = readFile(file);
    assert.ok(onDisk.flavors.some(f => f.id === flavor.body.id && f.name === 'Mango Sorbet'));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('TR-042: editing a flavor writes the new field values through to the persisted file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-delivery-'));
  try {
    const file = join(dir, 'db.json');
    const app = await createApp({ store: createStore({ file }) });
    const staff = await login(app, 'admin@example.com');
    const flavor = await app.inject('POST', '/api/flavors', { name: 'Vanilla' }, staff);
    await app.inject('PUT', `/api/flavors/${flavor.body.id}`, { description: 'Classic bean' }, staff);

    const onDisk = readFile(file);
    const stored = onDisk.flavors.find(f => f.id === flavor.body.id);
    assert.equal(stored.description, 'Classic bean');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('TR-042: deleting (removing) a review writes the permanent removal through to the persisted file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-delivery-'));
  try {
    const file = join(dir, 'db.json');
    const app = await createApp({ store: createStore({ file }) });
    const staff = await login(app, 'admin@example.com');
    const flavor = await app.inject('POST', '/api/flavors', { name: 'Coconut' }, staff);
    const member = await login(app, 'member@example.com');
    const review = await app.inject('POST', '/api/reviews', { flavor_id: flavor.body.id, rating: 3 }, member);

    await app.inject('DELETE', `/api/reviews/${review.body.id}`, {}, staff);

    const onDisk = readFile(file);
    assert.ok(!onDisk.reviews.some(r => r.id === review.body.id));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('TR-042: sessions are persisted across a restart alongside flavors and reviews', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'scoops-delivery-'));
  try {
    const file = join(dir, 'db.json');
    const first = await createApp({ store: createStore({ file }) });
    const sessionId = await login(first, 'member@example.com');

    const restarted = await createApp({ store: createStore({ file }) });
    const me = await restarted.inject('GET', '/api/me', {}, sessionId);
    assert.equal(me.status, 200);
    assert.equal(me.body.email, 'member@example.com');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
