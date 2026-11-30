// Tray search/filter region of the 'trays' screen (FR-010, FR-012, FR-017).
import { html, formData, events } from '../lib/ui.js';

export const STATUS_OPTIONS = [
  ['decontamination', 'Decontamination'],
  ['assembled', 'Assembled'],
  ['inLoad', 'In load'],
  ['sterile', 'Sterile'],
  ['issued', 'Issued'],
  ['needsRepair', 'Needs repair'],
  ['needsReprocessing', 'Needs reprocessing'],
  ['quarantined', 'Quarantined'],
  ['expired', 'Expired'],
];

export function buildQuery({ text, status, serviceLine }) {
  const out = {};
  if (!(text === '' || text === null || text === undefined)) out.text = text;
  if (!(status === '' || status === null || status === undefined)) out.status = status;
  if (!(serviceLine === '' || serviceLine === null || serviceLine === undefined)) out.serviceLine = serviceLine;
  return out;
}

export function statusLabel(status) {
  const found = STATUS_OPTIONS.find(([value]) => value === status);
  return found ? found[1] : status;
}

export function statusBadgeClass(status) {
  if (status === 'sterile') return 'green';
  if (['expired', 'quarantined', 'needsRepair', 'needsReprocessing'].includes(status)) return 'red';
  if (status === 'issued' || status === 'inLoad') return 'accent';
  return '';
}

export function formatExpiry(sterileExpiryDate) {
  if (!sterileExpiryDate) return '—';
  return new Date(sterileExpiryDate).toLocaleDateString(undefined, { dateStyle: 'medium' });
}

export function renderEmptyState() {
  return html`<p class="empty">No trays match your search — clear the filters, or add a tray below.</p>`;
}

export function renderLoading() {
  return html`<p class="muted">Searching trays…</p>`;
}

export function renderRows(trays) {
  return html`${trays.map(tray => html`<tr data-id="${tray.id}">
    <td>${tray.code}</td>
    <td>${tray.name}</td>
    <td>${tray.serviceLine}</td>
    <td>${tray.method}</td>
    <td>${tray.wrapping}</td>
    <td><span class="badge ${statusBadgeClass(tray.status)}">${statusLabel(tray.status)}</span></td>
    <td>${formatExpiry(tray.sterileExpiryDate)}</td>
  </tr>`)}`;
}

function toQueryString(query) {
  const params = new URLSearchParams(query);
  const string = params.toString();
  return string ? `?${string}` : '';
}

export default {
  id: 'tray-search',
  screen: 'trays',
  title: 'Tray search',
  order: 10,
  async mount(element, ctx) {
    const state = { filters: { text: '', status: '', serviceLine: '' } };

    function renderShell(resultsMarkup) {
      element.innerHTML = html`<div class="card">
        <div class="section-head">
          <div>
            <h2>Tray search</h2>
            <p>Search the tray catalog by ID, name, status or service line.</p>
          </div>
        </div>
        <form class="toolbar" data-role="filters">
          <input type="search" name="text" placeholder="Search by tray ID or name" value="${state.filters.text}" />
          <select name="status" class="field">
            <option value="">All statuses</option>
            ${STATUS_OPTIONS.map(([value, label]) => html`<option value="${value}">${label}</option>`)}
          </select>
          <input type="text" name="serviceLine" placeholder="Service line" value="${state.filters.serviceLine}" />
          <button type="submit" class="btn primary">Search</button>
        </form>
        <div data-role="results">${resultsMarkup}</div>
      </div>`;

      element.querySelector('select[name="status"]').value = state.filters.status;

      const form = element.querySelector('form[data-role="filters"]');
      form.addEventListener('submit', event => {
        event.preventDefault();
        state.filters = formData(form);
        run();
      });
    }

    function renderResults(trays) {
      const results = element.querySelector('[data-role="results"]');
      if (!results) return;
      results.innerHTML = trays.length === 0 ? renderEmptyState() : html`<table class="table">
        <thead><tr><th>Tray ID</th><th>Name</th><th>Service line</th><th>Method</th><th>Wrapping</th><th>Status</th><th>Expiry</th></tr></thead>
        <tbody>${renderRows(trays)}</tbody>
      </table>`;
      element.querySelectorAll('[data-role="results"] tbody tr[data-id]').forEach(row => {
        row.addEventListener('click', () => ctx.events.emit('tray:select', { id: row.dataset.id }));
      });
    }

    async function run() {
      renderShell(renderLoading());
      try {
        const query = toQueryString(buildQuery(state.filters));
        const { trays } = await ctx.api.get('/api/trays' + query);
        renderResults(trays);
      } catch (err) {
        renderResults([]);
        ctx.toast(err.message, 'error');
      }
    }

    const offChanged = ctx.events.on('trays:changed', run);
    await run();
    return () => offChanged();
  },
};

export const css = `
  tbody tr[data-id] { cursor: pointer; }
`;
