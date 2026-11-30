// Staff allowlist: set STAFF_ALLOWLIST_FILE to the path of a text file listing staff emails, one per
// line (blank lines ignored). Defaults to <repo-root>/data/staff-allowlist.txt. If the file is
// missing or empty at startup, the server starts with no staff accounts and logs a warning.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { HttpError, requireFields } from '../lib/router.js';
import { hashPassword, startSession } from '../lib/accounts.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
export const DEFAULT_ALLOWLIST_FILE = join(ROOT, 'data', 'staff-allowlist.txt');

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

let staffEmails = new Set();

// Reads and parses the allowlist file; never throws. Returns a Set of trimmed, lower-cased emails.
export function loadStaffAllowlist(filePath = process.env.STAFF_ALLOWLIST_FILE || DEFAULT_ALLOWLIST_FILE) {
  let lines = [];
  try {
    lines = readFileSync(filePath, 'utf8').split('\n');
  } catch {
    console.warn(`Staff allowlist file not found at ${filePath}; starting with no staff accounts.`);
    return new Set();
  }
  const emails = lines.map(line => line.trim().toLowerCase()).filter(Boolean);
  if (emails.length === 0) {
    console.warn(`Staff allowlist file at ${filePath} is empty; starting with no staff accounts.`);
    return new Set();
  }
  return new Set(emails);
}

// FR-004: staff status is determined by the most recently loaded allowlist.
export function isEmailStaff(email) {
  return staffEmails.has(String(email).trim().toLowerCase());
}

export default async function register(router, store) {
  staffEmails = loadStaffAllowlist();

  router.post('/api/accounts', (req, res) => {
    requireFields(req.body, ['email', 'password']);
    const email = String(req.body.email).trim();
    // FR-001: malformed email is rejected
    if (!EMAIL_RE.test(email)) throw new HttpError(400, 'Invalid email');
    // FR-001: password shorter than the minimum length is rejected
    if (String(req.body.password).length < 8) throw new HttpError(400, 'Password must be at least 8 characters');
    // FR-001: an already-registered email (case-insensitive) is rejected
    const exists = store.collection('users').all().some(u => u.email.toLowerCase() === email.toLowerCase());
    if (exists) throw new HttpError(400, 'Email already registered');

    const passwordHash = hashPassword(req.body.password);
    const isStaff = isEmailStaff(email);
    const user = store.collection('users').insert({ email, passwordHash, isStaff });
    const { cookie } = startSession(store, user.id);
    res.header('Set-Cookie', cookie);
    return { accountId: user.id, isStaff };
  });
}
