// TASK-005: equipment catalog search and filter.
//   GET /api/equipment?text=&category=&location=&status=&includeRetired=
import { HttpError } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

// routes/auth.js does not exist yet in this worktree, so the sign-in guard is defined locally,
// reusing the shared sessionUser() lookup rather than reimplementing session storage.
function requireUser(store, req) {
  const user = sessionUser(store, req);
  if (!user) throw new HttpError(401, 'Sign in required');
  return user;
}

export default function register(router, store) {
  router.get('/api/equipment', (req, res) => {
    requireUser(store, req);
    const { text, category, location, status, includeRetired } = req.query || {};
    const needle = String(text || '').trim().toLowerCase();
    const normalize = s => String(s || '').trim().toLowerCase().replace(/[\s-]+/g, '_');

    // FR-008: partial match on name/assetTag, exact match on category/location/status, retired excluded by default.
    const items = store.collection('equipment').all().filter(item => {
      if (needle && !(String(item.name || '').toLowerCase().includes(needle) || String(item.assetTag || '').toLowerCase().includes(needle))) return false;
      if (category && item.category !== category) return false;
      if (location && item.location !== location) return false;
      if (status && item.status !== status) return false;
      if (normalize(item.status) === 'retired' && includeRetired !== 'true') return false;
      return true;
    });

    res.json(items);
  });
}
