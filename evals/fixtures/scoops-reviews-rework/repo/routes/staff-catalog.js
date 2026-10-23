// Staff-only flavor catalog management and tag vocabulary.
// Replicates the session/staff-allowlist mechanism from routes/auth.js (not imported, since
// auth.js only exports register(router, store)).
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { HttpError, requireFields } from '../lib/router.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

function loadStaffAllowlist() {
  const file = process.env.STAFF_ALLOWLIST_FILE || join(ROOT, 'data', 'staff-allowlist.json');
  try {
    const list = JSON.parse(readFileSync(file, 'utf8'));
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

function requireStaff(req, store) {
  const sid = req.cookies?.sid;
  const session = sid ? store.collection('sessions').get(sid) : null;
  const signedOut = !session || Date.now() > Date.parse(session.expiresAt);
  const member = signedOut ? null : store.collection('members').get(session.memberId);
  const allowlist = loadStaffAllowlist();
  const isStaff = !!member && allowlist.some(e => String(e).toLowerCase() === member.email.toLowerCase());
  if (!isStaff) throw new HttpError(403, 'Staff access required');
}

export function toStaffFlavor(flavor) {
  return {
    id: flavor.id,
    name: flavor.name,
    description: flavor.description,
    tags: flavor.tags,
    status: flavor.status,
    averageRating: flavor.averageRating,
    reviewCount: flavor.reviewCount,
  };
}

function validateTags(tags, store) {
  const names = store.collection('tags').all().map(t => t.name);
  for (const entry of tags) {
    if (!names.includes(entry)) throw new HttpError(400, 'Unknown tag: ' + entry);
  }
}

export default function register(router, store) {
  router.get('/api/staff-catalog/flavors', (req) => {
    requireStaff(req, store);
    const flavors = store.collection('flavors').all().map(toStaffFlavor);
    return { flavors };
  });

  router.post('/api/staff-catalog/flavors', (req, res) => {
    requireStaff(req, store);
    requireFields(req.body, ['name', 'description']);
    const tags = Array.isArray(req.body.tags) ? req.body.tags : [];
    validateTags(tags, store);
    const inserted = store.collection('flavors').insert({
      name: req.body.name,
      description: req.body.description,
      tags,
      status: 'active',
      averageRating: null,
      reviewCount: 0,
    });
    res.status(201).json({ flavor: toStaffFlavor(inserted) });
  });

  router.put('/api/staff-catalog/flavors/:id', (req) => {
    requireStaff(req, store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'Flavor not found');
    if (req.body.tags !== undefined) validateTags(req.body.tags, store);
    const patch = {};
    if (req.body.name !== undefined) patch.name = req.body.name;
    if (req.body.description !== undefined) patch.description = req.body.description;
    if (req.body.tags !== undefined) patch.tags = req.body.tags;
    const updated = store.collection('flavors').update(req.params.id, patch);
    return { flavor: toStaffFlavor(updated) };
  });

  router.post('/api/staff-catalog/flavors/:id/archive', (req) => {
    requireStaff(req, store);
    const flavor = store.collection('flavors').get(req.params.id);
    if (!flavor) throw new HttpError(404, 'Flavor not found');
    if (flavor.status !== 'active') throw new HttpError(400, 'Flavor is already archived');
    const updated = store.collection('flavors').update(req.params.id, { status: 'archived' });
    return { flavor: toStaffFlavor(updated) };
  });

  router.post('/api/staff-catalog/tags', (req, res) => {
    requireStaff(req, store);
    requireFields(req.body, ['name']);
    const { name } = req.body;
    if (store.collection('tags').all().some(t => t.name === name)) throw new HttpError(400, 'Tag already exists');
    const tag = store.collection('tags').insert({ name });
    res.status(201).json({ tag: { id: tag.id, name: tag.name } });
  });
}
