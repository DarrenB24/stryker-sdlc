// FR-004, FR-005: Supervisor changes role, deactivates and reactivates an account.
import { sessionUser, audit } from '../lib/accounts.js';
import { HttpError } from '../lib/router.js';

const ROLES = ['technician', 'or_coordinator', 'supervisor', 'auditor'];
const safeUser = u => ({ id: u.id, email: u.email, role: u.role, active: u.active, createdAt: u.createdAt });

export default function register(router, store) {
  router.patch('/api/users/:id/role', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-004/FR-006: only a supervisor may change a role; refusals are audited
    if (!actor || actor.role !== 'supervisor') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'user', entityId: req.params.id, action: 'change_role_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    // FR-004: role must be one of the four defined roles
    if (!ROLES.includes(req.body.role)) {
      throw new HttpError(400, 'role must be one of technician, or_coordinator, supervisor, auditor');
    }

    const existing = store.collection('users').get(req.params.id);
    if (!existing) throw new HttpError(404, 'User not found');

    const oldRole = existing.role;
    const updated = store.collection('users').update(req.params.id, { role: req.body.role });
    // FR-004: record the old and new role in the audit trail
    audit(store, {
      actorId: actor.id,
      entityType: 'user',
      entityId: req.params.id,
      action: 'change_role',
      before: { role: oldRole },
      after: { role: req.body.role },
    });

    res.json({ user: safeUser(updated) });
  });

  router.post('/api/users/:id/deactivate', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-005/FR-006: only a supervisor may deactivate an account; refusals are audited
    if (!actor || actor.role !== 'supervisor') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'user', entityId: req.params.id, action: 'deactivate_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const existing = store.collection('users').get(req.params.id);
    if (!existing) throw new HttpError(404, 'User not found');

    const updated = store.collection('users').update(req.params.id, { active: false });

    // FR-005: remove every open session immediately, so the next request with it is refused rather than waiting for its normal expiry
    for (const session of store.collection('sessions').all({ userId: req.params.id })) {
      store.collection('sessions').remove(session.id);
    }

    res.json({ user: safeUser(updated) });
  });

  router.post('/api/users/:id/reactivate', (req, res) => {
    const actor = sessionUser(store, req);
    // FR-005/FR-006: only a supervisor may reactivate an account; refusals are audited
    if (!actor || actor.role !== 'supervisor') {
      audit(store, { actorId: actor?.id ?? null, entityType: 'user', entityId: req.params.id, action: 'reactivate_denied', before: {}, after: {} });
      throw new HttpError(403, 'Forbidden');
    }

    const existing = store.collection('users').get(req.params.id);
    if (!existing) throw new HttpError(404, 'User not found');

    // FR-005: reactivation allows sign-in again without creating a new account or session
    const updated = store.collection('users').update(req.params.id, { active: true });

    res.json({ user: safeUser(updated) });
  });
}
