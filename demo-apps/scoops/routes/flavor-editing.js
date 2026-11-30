// Staff can add and edit flavors (FR-009, FR-010).
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser } from '../lib/accounts.js';

function requireStaff(store, req) {
  const user = sessionUser(store, req);
  if (!user) throw new HttpError(401, 'Sign-in required');
  if (!user.isStaff) throw new HttpError(403, 'Staff privileges required');
  return user;
}

function parseTags(raw) {
  return raw === undefined ? undefined : String(raw).split(',').map(t => t.trim()).filter(Boolean);
}

export default function register(router, store) {
  router.post('/api/flavors', (req) => {
    // FR-009: must be signed in and staff before anything else
    requireStaff(store, req);
    requireFields(req.body, ['name', 'description']);
    if (String(req.body.name).length > 200) throw new HttpError(400, 'Name must be 200 characters or fewer');
    if (String(req.body.description).length > 2000) throw new HttpError(400, 'Description must be 2000 characters or fewer');
    const tags = parseTags(req.body.tags) ?? [];
    const flavor = store.collection('flavors').insert({
      name: String(req.body.name),
      description: String(req.body.description),
      tags,
    });
    return { flavor };
  });

  router.put('/api/flavors/:id', (req) => {
    // FR-010: must be signed in and staff before the existence check
    requireStaff(store, req);
    const existing = store.collection('flavors').get(req.params.id);
    if (!existing) throw new HttpError(404, 'Flavor not found');

    const patch = {};
    if ('name' in req.body) {
      const name = req.body.name === undefined || req.body.name === null ? '' : String(req.body.name).trim();
      if (!name) throw new HttpError(400, 'Missing required field: name');
      if (String(req.body.name).length > 200) throw new HttpError(400, 'Name must be 200 characters or fewer');
      patch.name = String(req.body.name);
    }
    if ('description' in req.body) {
      const description = req.body.description === undefined || req.body.description === null ? '' : String(req.body.description).trim();
      if (!description) throw new HttpError(400, 'Missing required field: description');
      if (String(req.body.description).length > 2000) throw new HttpError(400, 'Description must be 2000 characters or fewer');
      patch.description = String(req.body.description);
    }
    if ('tags' in req.body) {
      patch.tags = parseTags(req.body.tags);
    }

    const flavor = store.collection('flavors').update(req.params.id, patch);
    return { flavor };
  });
}
