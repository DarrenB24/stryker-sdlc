// Account management for lab managers: create accounts, change roles, deactivate accounts.
import { HttpError, requireFields } from '../lib/router.js';
import { hashPassword, audit } from '../lib/accounts.js';
import { requireRole } from '../routes/auth.js';

export const VALID_ROLES = ['researcher', 'technician', 'lab_manager', 'auditor'];
const ROLE_ERROR = `Invalid role: must be one of ${VALID_ROLES.join(', ')}`;

// passwordHash is never returned to a client.
function toUser(user) {
  if (!user) return user;
  const { passwordHash, ...rest } = user;
  return rest;
}

export default function register(router, store) {
  const users = store.collection('users');

  router.get('/api/users', (req) => {
    requireRole(req, store, ['lab_manager']);
    return users.all().map(toUser);
  });

  router.post('/api/users', (req) => {
    const actor = requireRole(req, store, ['lab_manager']);
    requireFields(req.body, ['email', 'password', 'role']);
    const { email, password, role } = req.body;
    // FR-003: role must be one of the four valid roles
    if (!VALID_ROLES.includes(role)) throw new HttpError(400, ROLE_ERROR);
    // FR-003: email must not already be used by another account
    if (users.all().some(u => u.email === email)) throw new HttpError(400, 'Email already in use');
    const after = { email, role, active: true, failedSignInCount: 0 };
    const user = users.insert({ ...after, passwordHash: hashPassword(password) });
    audit(store, { actorId: actor.id, entityType: 'user', entityId: user.id, action: 'create', before: {}, after });
    return toUser(user);
  });

  router.patch('/api/users/:id/role', (req) => {
    const actor = requireRole(req, store, ['lab_manager']);
    const user = users.get(req.params.id);
    if (!user) throw new HttpError(404, 'User not found');
    requireFields(req.body, ['role']);
    const { role } = req.body;
    if (!VALID_ROLES.includes(role)) throw new HttpError(400, ROLE_ERROR);
    const oldRole = user.role;
    const updated = users.update(user.id, { role });
    // FR-003: role change takes effect on the account's next request
    audit(store, { actorId: actor.id, entityType: 'user', entityId: user.id, action: 'update', before: { role: oldRole }, after: { role } });
    return toUser(updated);
  });

  router.post('/api/users/:id/deactivate', (req) => {
    const actor = requireRole(req, store, ['lab_manager']);
    const user = users.get(req.params.id);
    if (!user) throw new HttpError(404, 'User not found');
    const oldActive = user.active;
    // FR-003/DEC-006: deactivating leaves the account's bookings untouched
    const updated = users.update(user.id, { active: false });
    audit(store, { actorId: actor.id, entityType: 'user', entityId: user.id, action: 'update', before: { active: oldActive }, after: { active: false } });
    return toUser(updated);
  });
}
