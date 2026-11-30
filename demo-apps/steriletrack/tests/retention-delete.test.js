import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.js';

const RETAINED_PATHS = [
  '/api/trays/nonexistent-id',
  '/api/loads/nonexistent-id',
  '/api/loads/nonexistent-id/results',
  '/api/cases/nonexistent-id',
  '/api/loads/nonexistent-id/recall',
  '/api/audit/nonexistent-id',
];

const EXPECTED_ERROR = 'Records are retained; deletion is not supported.';

for (const path of RETAINED_PATHS) {
  test(`NFR-005: DELETE ${path} without a session returns 405 and is not supported`, async () => {
    const app = await createApp();
    const res = await app.inject('DELETE', path);
    assert.equal(res.status, 405);
    assert.equal(res.body.error, EXPECTED_ERROR);
  });

  test(`NFR-005: DELETE ${path} with a session cookie still returns 405 and is not supported`, async () => {
    const app = await createApp();
    const res = await app.inject('DELETE', path, undefined, { cookie: 'sid=some-session-token' });
    assert.equal(res.status, 405);
    assert.equal(res.body.error, EXPECTED_ERROR);
  });
}

test('NFR-005: DELETE on a path these routes do not cover falls through to generic router handling', async () => {
  const app = await createApp();
  const res = await app.inject('DELETE', '/api/unknown/x');
  assert.ok(res.status === 404 || res.status === 405);
  if (res.status === 405) {
    assert.notEqual(res.body.error, EXPECTED_ERROR);
  }
});
