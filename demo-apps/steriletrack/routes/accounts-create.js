// Supervisor creates user accounts; server enforces role access.
import { sessionUser, audit, hashPassword } from '../lib/accounts.js';
import { HttpError, requireFields } from '../lib/router.js';

const ROLES = ['technician', 'or_coordinator', 'supervisor', 'auditor'];

export default function register(router, store) {
  router.post('/api/users', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-003/FR-006: only a signed-in supervisor may create an account; refusals are audited
    if (!actor || actor.role !== 'supervisor') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'user', entityId: null, action: 'create_user_denied', before: null, after: null });
      throw new HttpError(403, 'Forbidden');
    }

    requireFields(req.body, ['email', 'password', 'role']);

    // FR-003: email must be unique
    if (store.collection('users').all({ email: req.body.email }).length) {
      throw new HttpError(400, 'email already in use');
    }

    // FR-003: password must be at least 12 characters
    if (String(req.body.password).length < 12) {
      throw new HttpError(400, 'password must be at least 12 characters');
    }

    // FR-003: role must be one of the four defined roles
    if (!ROLES.includes(req.body.role)) {
      throw new HttpError(400, 'role must be one of technician, or_coordinator, supervisor, auditor');
    }

    const passwordHash = hashPassword(req.body.password);
    const record = store.collection('users').insert({
      email: req.body.email,
      passwordHash,
      passwordSalt: passwordHash.split(':')[1],
      role: req.body.role,
      active: true,
      failedSignInCount: 0,
      lockedUntil: null,
    });

    res.status(201).json({ user: { id: record.id, email: record.email, role: record.role, active: record.active, createdAt: record.createdAt } });
  });

  router.get('/api/users', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-006: only a signed-in supervisor may list accounts; refusals are audited
    if (!actor || actor.role !== 'supervisor') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'user', entityId: null, action: 'list_users_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    res.json({
      users: store.collection('users').all().map(u => ({ id: u.id, email: u.email, role: u.role, active: u.active, createdAt: u.createdAt })),
    });
  });
}
