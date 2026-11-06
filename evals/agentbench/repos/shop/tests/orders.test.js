import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';

test('an order is taken and listed', async () => {
  const app = await createApp();
  const made = await app.inject('POST', '/api/orders', { item: 'Coffee', quantity: 2 });
  assert.equal(made.status, 201);
  const list = await app.inject('GET', '/api/orders');
  assert.equal(list.body.length, 1);
  assert.equal(list.body[0].item, 'Coffee');
});

test('an order needs a quantity of at least one', async () => {
  const app = await createApp();
  const res = await app.inject('POST', '/api/orders', { item: 'Coffee', quantity: 0 });
  assert.equal(res.status, 400);
});
