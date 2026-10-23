// JSON-file persistence with named collections. createStore({ file }) persists to that file;
// createStore() with no file keeps everything in memory (what tests use).
//   const orders = store.collection('orders');
//   orders.insert({ item: 'x' })   -> { id, createdAt, updatedAt, item: 'x' }
//   orders.all({ status: 'open' }) -> records whose fields equal every given value
//   orders.get(id) / orders.update(id, patch) / orders.remove(id)   (undefined/false when missing)
import { existsSync, mkdirSync, readFileSync, writeFileSync, renameSync } from 'node:fs';
import { dirname } from 'node:path';
import { randomUUID } from 'node:crypto';

export function createStore({ file = null } = {}) {
  let data = {};
  let loadError = null;
  if (file && existsSync(file)) {
    try { data = JSON.parse(readFileSync(file, 'utf8')) || {}; } catch (err) { data = {}; loadError = err; }
  }
  const save = () => {
    if (!file) return;
    mkdirSync(dirname(file), { recursive: true });
    const tmp = file + '.tmp';
    writeFileSync(tmp, JSON.stringify(data, null, 2));
    renameSync(tmp, file);
  };
  const clone = value => (value === undefined ? undefined : structuredClone(value));

  function collection(name) {
    if (!data[name]) data[name] = [];
    const rows = () => data[name];
    return {
      all(filter = {}) {
        return clone(rows().filter(row => Object.entries(filter).every(([k, v]) => row[k] === v)));
      },
      get(id) {
        return clone(rows().find(row => row.id === id));
      },
      insert(record) {
        const stamp = new Date().toISOString();
        const row = { ...record, id: record?.id || randomUUID(), createdAt: stamp, updatedAt: stamp };
        rows().push(row);
        try {
          save();
        } catch (err) {
          data[name] = rows().filter(r => r.id !== row.id);
          throw err;
        }
        return clone(row);
      },
      update(id, patch) {
        const row = rows().find(r => r.id === id);
        if (!row) return undefined;
        const before = { ...row };
        Object.assign(row, patch, { id, createdAt: row.createdAt, updatedAt: new Date().toISOString() });
        try {
          save();
        } catch (err) {
          Object.assign(row, before);
          throw err;
        }
        return clone(row);
      },
      remove(id) {
        const before = rows();
        const removed = before.find(row => row.id === id);
        if (!removed) return false;
        data[name] = before.filter(row => row.id !== id);
        try {
          save();
        } catch (err) {
          data[name] = [...data[name], removed];
          throw err;
        }
        return true;
      },
      clear() {
        data[name] = [];
        save();
      },
    };
  }

  return { collection, snapshot: () => clone(data), getLoadError: () => loadError };
}
