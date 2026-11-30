// FR-008: Supervisor adds a tray to the catalog.
import { HttpError, requireFields } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

export default function register(router, store) {
  router.post('/api/trays', (req, res) => {
    const user = sessionUser(store, req);
    // FR-008/FR-006: only a supervisor may add a tray; refusals are audited
    if (!user || user.role !== 'supervisor') {
      audit(store, { actorId: user?.id ?? null, entityType: 'tray', entityId: null, action: 'create_tray_denied', before: {}, after: {} });
      return res.error(403, 'Forbidden');
    }

    requireFields(req.body, ['code', 'name', 'serviceLine', 'method', 'wrapping']);

    const { code, name, serviceLine, method, wrapping, instruments } = req.body;

    // FR-008: an instrument list is required
    if (!Array.isArray(instruments) || instruments.length === 0) {
      throw new HttpError(400, 'instrument list is required');
    }

    // FR-008: tray id must match the TR- plus 5-digit pattern
    if (!/^TR-\d{5}$/.test(code)) {
      throw new HttpError(400, 'tray id must be "TR-" followed by 5 digits');
    }

    // FR-008: tray id must be unique
    if (store.collection('trays').all({ code }).length > 0) {
      throw new HttpError(400, 'tray id already in use');
    }

    // FR-008: method must be steam or low_temperature
    if (!['steam', 'low_temperature'].includes(method)) {
      throw new HttpError(400, 'method must be steam or low_temperature');
    }

    // FR-008: wrapping must be wrap or rigid_container
    if (!['wrap', 'rigid_container'].includes(wrapping)) {
      throw new HttpError(400, 'wrapping must be wrap or rigid_container');
    }

    // FR-008: each instrument's expected count must be a whole number of 0 or more
    for (const item of instruments) {
      if (!(Number.isInteger(item.expectedCount) && item.expectedCount >= 0)) {
        throw new HttpError(400, `${item.name} expected count must be a whole number of 0 or more`);
      }
    }

    const tray = store.collection('trays').insert({
      code,
      name,
      serviceLine,
      method,
      wrapping,
      hasImplants: Boolean(req.body.hasImplants),
      status: 'decontamination',
      currentLoadId: null,
      currentCaseId: null,
      sterileExpiryDate: null,
    });

    const createdInstruments = instruments.map(item =>
      store.collection('trayInstruments').insert({ trayId: tray.id, name: item.name, expectedCount: item.expectedCount })
    );

    audit(store, { actorId: user.id, entityType: 'tray', entityId: tray.id, action: 'create', before: null, after: tray });

    res.status(201);
    return { tray, instruments: createdInstruments };
  });
}
