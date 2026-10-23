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
  if (file && existsSync(file)) {
    try { data = JSON.parse(readFileSync(file, 'utf8')) || {}; } catch { data = {}; }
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
        save();
        return clone(row);
      },
      update(id, patch) {
        const row = rows().find(r => r.id === id);
        if (!row) return undefined;
        Object.assign(row, patch, { id, createdAt: row.createdAt, updatedAt: new Date().toISOString() });
        save();
        return clone(row);
      },
      remove(id) {
        const before = rows().length;
        data[name] = rows().filter(row => row.id !== id);
        if (data[name].length !== before) { save(); return true; }
        return false;
      },
      clear() {
        data[name] = [];
        save();
      },
    };
  }

  return { collection, snapshot: () => clone(data) };
}
