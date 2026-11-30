// FR-013/FR-014: Technician records assembly; returns a held tray to Decontamination.
import { HttpError } from '../lib/router.js';
import { sessionUser, audit } from '../lib/accounts.js';

const HELD_STATUSES = ['needsRepair', 'needsReprocessing', 'quarantined'];

export default function register(router, store) {
  router.post('/api/trays/:id/assembly', (req, res) => {
    const user = sessionUser(store, req);
    // FR-013/FR-006: only a technician may record assembly; refusals are audited
    if (!user || user.role !== 'technician') {
      audit(store, { actorId: user?.id ?? null, entityType: 'tray', entityId: req.params.id, action: 'assembly_denied', before: {}, after: {} });
      return res.error(403, 'Forbidden');
    }

    const tray = store.collection('trays').get(req.params.id);
    if (!tray) throw new HttpError(404, 'Tray not found');

    // FR-013: tray must be in Decontamination to record assembly
    if (tray.status !== 'decontamination') {
      throw new HttpError(400, 'tray must be in Decontamination to record assembly');
    }

    const instruments = store.collection('trayInstruments').all({ trayId: tray.id });
    const counts = Array.isArray(req.body.counts) ? req.body.counts : [];

    // FR-013: every instrument on the tray must have a found count entry
    for (const instrument of instruments) {
      const entry = counts.find(c => c.trayInstrumentId === instrument.id);
      if (!entry) throw new HttpError(400, `missing found count for ${instrument.name}`);
    }

    // FR-013: each found count must be a whole number of 0 or more
    for (const instrument of instruments) {
      const entry = counts.find(c => c.trayInstrumentId === instrument.id);
      if (!(Number.isInteger(entry.foundCount) && entry.foundCount >= 0)) {
        throw new HttpError(400, `${instrument.name} found count must be a whole number of 0 or more`);
      }
    }

    // FR-013: assembled only if every found count matches and nothing is damaged
    const outcome = instruments.every(instrument => {
      const entry = counts.find(c => c.trayInstrumentId === instrument.id);
      return entry.foundCount === instrument.expectedCount && !entry.damaged;
    }) ? 'assembled' : 'needsRepair';

    const assemblyRecord = store.collection('assemblyRecords').insert({
      trayId: tray.id,
      performedBy: user.id,
      performedAt: new Date().toISOString(),
      outcome,
    });

    for (const instrument of instruments) {
      const entry = counts.find(c => c.trayInstrumentId === instrument.id);
      store.collection('assemblyCounts').insert({
        assemblyRecordId: assemblyRecord.id,
        trayInstrumentId: instrument.id,
        foundCount: entry.foundCount,
        damaged: Boolean(entry.damaged),
      });
    }

    const updatedTray = store.collection('trays').update(tray.id, { status: outcome });

    audit(store, {
      actorId: user.id,
      entityType: 'tray',
      entityId: tray.id,
      action: 'assembly',
      before: { status: tray.status },
      after: { status: outcome },
    });

    return { tray: updatedTray, assemblyRecord };
  });

  router.post('/api/trays/:id/decontaminate', (req, res) => {
    const user = sessionUser(store, req);
    // FR-014/FR-006: only a technician may return a tray to Decontamination; refusals are audited
    if (!user || user.role !== 'technician') {
      audit(store, { actorId: user?.id ?? null, entityType: 'tray', entityId: req.params.id, action: 'decontaminate_denied', before: {}, after: {} });
      return res.error(403, 'Forbidden');
    }

    const tray = store.collection('trays').get(req.params.id);
    if (!tray) throw new HttpError(404, 'Tray not found');

    // FR-014: tray must be Needs repair, Needs reprocessing or Quarantined
    if (!HELD_STATUSES.includes(tray.status)) {
      throw new HttpError(400, 'tray must be Needs repair, Needs reprocessing or Quarantined');
    }

    const updatedTray = store.collection('trays').update(tray.id, { status: 'decontamination' });

    audit(store, {
      actorId: user.id,
      entityType: 'tray',
      entityId: tray.id,
      action: 'decontaminate',
      before: { status: tray.status },
      after: { status: 'decontamination' },
    });

    return { tray: updatedTray };
  });
}
