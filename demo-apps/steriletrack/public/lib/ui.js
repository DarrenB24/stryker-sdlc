// Helpers every feature module may import:  import { html, raw, api, formData, formatDate } from '../lib/ui.js';
// Nothing here touches the DOM when imported, so feature modules that import it still load under
// node --test (keep a feature's pure logic - validation, formatting, rendering to an HTML string -
// in exported functions and test those directly).

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
}

// Markup html`` produced (or raw() vouched for). Interpolating one of these strings again inserts it
// as-is, so html`` results nest; any other value is escaped. Identical text is identical safe markup.
const SAFE = new Set();
function markSafe(markup) {
  SAFE.add(markup);
  if (SAFE.size > 20000) SAFE.delete(SAFE.values().next().value);
  return markup;
}

// Marks trusted markup so html`` does not escape it.
export function raw(markup) {
  return markSafe(String(markup));
}

// Tagged template that returns an HTML string. Interpolated values are escaped, except html``/raw()
// results; arrays are rendered item by item, so pass rows.map(r => html`...`) directly (no .join('')).
export function html(strings, ...values) {
  const render = value => (Array.isArray(value) ? value.map(render).join('') : typeof value === 'string' && SAFE.has(value) ? value : escapeHtml(value));
  return markSafe(strings.reduce((out, part, i) => out + part + (i < values.length ? render(values[i]) : ''), ''));
}

export function formatDate(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

// JSON fetch wrapper. Rejects with Error(message from the server's {error}) on a non-2xx response.
async function request(method, path, body) {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) throw new Error((data && data.error) || `${method} ${path} failed (${response.status})`);
  return data;
}
export const api = {
  get: path => request('GET', path),
  post: (path, body = {}) => request('POST', path, body),
  put: (path, body = {}) => request('PUT', path, body),
  patch: (path, body = {}) => request('PATCH', path, body),
  del: path => request('DELETE', path),
};

// A <form>'s named fields as an object; numeric inputs become numbers and checkboxes booleans.
export function formData(form) {
  const out = {};
  for (const field of form.elements) {
    if (!field.name || field.disabled) continue;
    if (field.type === 'checkbox') out[field.name] = field.checked;
    else if (field.type === 'number' || field.type === 'range') out[field.name] = field.value === '' ? null : Number(field.value);
    else if (field.type === 'radio') { if (field.checked) out[field.name] = field.value; }
    else out[field.name] = field.value;
  }
  return out;
}

// A tiny event bus so one feature can refresh when another changes shared data.
const listeners = new Map();
export const events = {
  on(name, fn) {
    if (!listeners.has(name)) listeners.set(name, new Set());
    listeners.get(name).add(fn);
    return () => listeners.get(name)?.delete(fn);
  },
  emit(name, detail) {
    for (const fn of listeners.get(name) || []) fn(detail);
  },
};
