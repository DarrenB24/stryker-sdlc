import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createApp } from '../server.js';
import { loadStaffAllowlist } from '../routes/signup.js';

function withEnv(filePath, fn) {
  const previous = process.env.STAFF_ALLOWLIST_FILE;
  process.env.STAFF_ALLOWLIST_FILE = filePath;
  return Promise.resolve()
    .then(fn)
    .finally(() => {
      if (previous === undefined) {
        delete process.env.STAFF_ALLOWLIST_FILE;
      } else {
        process.env.STAFF_ALLOWLIST_FILE = previous;
      }
    });
}

test('FR-004: loadStaffAllowlist returns an empty Set when the file does not exist', () => {
  const missingPath = path.join(os.tmpdir(), `staff-allowlist-missing-${Date.now()}-${Math.random()}.txt`);
  const result = loadStaffAllowlist(missingPath);
  assert.ok(result instanceof Set);
  assert.equal(result.size, 0);
});

test('FR-004: loadStaffAllowlist returns an empty Set when the file is empty', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'staff-allowlist-'));
  const emptyPath = path.join(dir, 'allowlist.txt');
  fs.writeFileSync(emptyPath, '');
  try {
    const result = loadStaffAllowlist(emptyPath);
    assert.ok(result instanceof Set);
    assert.equal(result.size, 0);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('FR-004: loadStaffAllowlist never throws for a missing or empty file', () => {
  assert.doesNotThrow(() => {
    loadStaffAllowlist(path.join(os.tmpdir(), `staff-allowlist-never-${Date.now()}-${Math.random()}.txt`));
  });
});

test('FR-004: createApp() starts successfully with no staff accounts when STAFF_ALLOWLIST_FILE points to a missing file', async () => {
  const missingPath = path.join(os.tmpdir(), `staff-allowlist-missing-${Date.now()}-${Math.random()}.txt`);
  await withEnv(missingPath, async () => {
    const app = await createApp();
    assert.ok(app);
  });
});

test('FR-004: createApp() starts successfully with no staff accounts when STAFF_ALLOWLIST_FILE points to an empty file', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'staff-allowlist-'));
  const emptyPath = path.join(dir, 'allowlist.txt');
  fs.writeFileSync(emptyPath, '');
  try {
    await withEnv(emptyPath, async () => {
      const app = await createApp();
      assert.ok(app);
    });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('FR-004: POST /api/accounts returns 200 isStaff:false when the allowlist file is missing', async () => {
  const missingPath = path.join(os.tmpdir(), `staff-allowlist-missing-${Date.now()}-${Math.random()}.txt`);
  await withEnv(missingPath, async () => {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', {
      email: `missingfile-${Date.now()}@example.com`,
      password: 'password123',
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.isStaff, false);
    assert.ok(res.body.accountId);
  });
});

test('FR-004: POST /api/accounts returns 200 isStaff:false when the allowlist file is empty', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'staff-allowlist-'));
  const emptyPath = path.join(dir, 'allowlist.txt');
  fs.writeFileSync(emptyPath, '');
  try {
    await withEnv(emptyPath, async () => {
      const app = await createApp();
      const res = await app.inject('POST', '/api/accounts', {
        email: `emptyfile-${Date.now()}@example.com`,
        password: 'password123',
      });
      assert.equal(res.status, 200);
      assert.equal(res.body.isStaff, false);
      assert.ok(res.body.accountId);
    });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('FR-004: POST /api/accounts still sets a session cookie when the allowlist file is missing', async () => {
  const missingPath = path.join(os.tmpdir(), `staff-allowlist-missing-${Date.now()}-${Math.random()}.txt`);
  await withEnv(missingPath, async () => {
    const app = await createApp();
    const res = await app.inject('POST', '/api/accounts', {
      email: `missingfile-cookie-${Date.now()}@example.com`,
      password: 'password123',
    });
    assert.equal(res.status, 200);
    assert.ok(res.headers['set-cookie'] || res.headers['Set-Cookie']);
  });
});
