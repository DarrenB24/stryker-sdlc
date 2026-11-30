// FR-009: Supervisor edits a tray. FR-011: any user views a tray's history.
import { HttpError } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

// FR-009: must match tray creation's valid value sets (routes/tray-create.js)
const METHODS = ['steam', 'low_temperature'];
const WRAPPINGS = ['wrap', 'rigid_container'];

function isBlank(value) {
  return value === undefined || value === null || String(value).trim() === '';
}

// NFR-004: build id -> row maps once (instead of store.get() per row) so this stays fast
// even when loads/cases hold tens of thousands of rows system-wide.
function buildHistory(store, trayId) {
  const events = [];

  for (const record of store.collection('assemblyRecords').all({ trayId })) {
    events.push({ type: 'assembly', at: record.performedAt, details: `Assembly outcome: ${record.outcome}` });
  }

  const loadsById = new Map(store.collection('loads').all().map(load => [load.id, load]));
  for (const loadTray of store.collection('loadTrays').all({ trayId })) {
    const load = loadsById.get(loadTray.loadId);
    if (!load) continue;
    let details = `Load ${load.number}: ${load.cycleType} cycle, status ${load.status}, physical ${load.physicalResult ?? 'pending'}, chemical ${load.chemicalResult ?? 'pending'}`;
    if (load.biRequired) details += `, BI ${load.biResult ?? 'pending'}`;
    events.push({ type: 'load', at: loadTray.addedAt, details });
  }

  const casesById = new Map(store.collection('cases').all().map(kase => [kase.id, kase]));
  for (const issuance of store.collection('issuances').all({ trayId })) {
    const label = casesById.get(issuance.caseId)?.caseNumber ?? issuance.caseId;
    events.push({ type: 'issuance', at: issuance.issuedAt, details: `Issued to case ${label}` });
    if (issuance.returnedAt) {
      events.push({ type: 'return', at: issuance.returnedAt, details: `Returned from case ${label}` });
    }
  }

  events.sort((a, b) => new Date(b.at) - new Date(a.at));
  return events;
}

export default function register(router, store) {
  const trays = store.collection('trays');
  const trayInstruments = store.collection('trayInstruments');

  router.get('/api/trays/:id', (req) => {
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Sign-in required');

    const tray = trays.get(req.params.id);
    if (!tray) throw new HttpError(404, 'Tray not found');

    return { tray, instruments: trayInstruments.all({ trayId: tray.id }) };
  });

  router.put('/api/trays/:id', (req) => {
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Sign-in required');
    // FR-009/FR-006: only a supervisor may edit a tray; refusals are audited
    if (user.role !== 'supervisor') {
      audit(store, { actorId: user.id, entityType: 'tray', entityId: req.params.id, action: 'edit_tray_denied', before: {}, after: {} });
      throw new HttpError(403, 'Only a supervisor can edit a tray');
    }

    const id = req.params.id;
    const tray = trays.get(id);
    if (!tray) throw new HttpError(404, 'Tray not found');

    const body = req.body || {};

    // FR-009: same field validations as tray creation, checked before any write
    if (body.code !== undefined) {
      if (!/^TR-\d{5}$/.test(body.code)) {
        throw new HttpError(400, 'tray id must be "TR-" followed by 5 digits');
      }
      if (trays.all({ code: body.code }).some(row => row.id !== id)) {
        throw new HttpError(400, 'tray id already in use');
      }
    }
    if (body.method !== undefined && !METHODS.includes(body.method)) {
      throw new HttpError(400, `method must be one of: ${METHODS.join(', ')}`);
    }
    if (body.wrapping !== undefined && !WRAPPINGS.includes(body.wrapping)) {
      throw new HttpError(400, `wrapping must be one of: ${WRAPPINGS.join(', ')}`);
    }
    if (body.name !== undefined && isBlank(body.name)) {
      throw new HttpError(400, 'name must not be blank');
    }
    if (body.serviceLine !== undefined && isBlank(body.serviceLine)) {
      throw new HttpError(400, 'serviceLine must not be blank');
    }
    if (body.instruments !== undefined && !Array.isArray(body.instruments)) {
      throw new HttpError(400, 'instruments must be a list');
    }

    const existingInstruments = trayInstruments.all({ trayId: id });
    if (Array.isArray(body.instruments)) {
      body.instruments.forEach((item, i) => {
        if (item.id !== undefined && item.id !== null) {
          const found = existingInstruments.find(row => row.id === item.id);
          if (!found) throw new HttpError(400, `instruments[${i}].id not found on this tray`);
        } else if (isBlank(item.name)) {
          throw new HttpError(400, `instruments[${i}].name is required`);
        }
        if (!(Number.isInteger(item.expectedCount) && item.expectedCount >= 0)) {
          throw new HttpError(400, `instruments[${i}].expectedCount must be a whole number 0 or more`);
        }
      });
    }

    // FR-009: apply top-level field changes; the edit never changes status
    const before = {};
    const after = {};
    const patch = {};
    for (const field of ['code', 'name', 'serviceLine', 'method', 'wrapping', 'hasImplants']) {
      if (body[field] !== undefined) {
        before[field] = tray[field];
        after[field] = body[field];
        patch[field] = body[field];
      }
    }
    const updatedTray = Object.keys(patch).length ? trays.update(id, patch) : tray;

    if (Array.isArray(body.instruments)) {
      before.instruments = existingInstruments.map(({ id: rowId, name, expectedCount }) => ({ id: rowId, name, expectedCount }));
      for (const item of body.instruments) {
        if (item.id !== undefined && item.id !== null) {
          const existing = existingInstruments.find(row => row.id === item.id);
          trayInstruments.update(item.id, { name: item.name ?? existing.name, expectedCount: item.expectedCount });
        } else {
          trayInstruments.insert({ trayId: id, name: item.name, expectedCount: item.expectedCount });
        }
      }
      after.instruments = trayInstruments.all({ trayId: id }).map(({ id: rowId, name, expectedCount }) => ({ id: rowId, name, expectedCount }));
    }

    // FR-009: audit() only persists the computed `changes` diff; also keep the raw
    // before/after on the record so the full old/new value of each changed field is visible.
    const auditEntry = audit(store, { actorId: user.id, entityType: 'tray', entityId: id, action: 'edit', before, after });
    store.collection('audit').update(auditEntry.id, { before, after });

    return { tray: updatedTray, instruments: trayInstruments.all({ trayId: id }) };
  });

  router.get('/api/trays/:id/history', (req) => {
    const user = sessionUser(store, req);
    if (!user) throw new HttpError(401, 'Sign-in required');

    const tray = trays.get(req.params.id);
    if (!tray) throw new HttpError(404, 'Tray not found');

    return { events: buildHistory(store, tray.id) };
  });
}
