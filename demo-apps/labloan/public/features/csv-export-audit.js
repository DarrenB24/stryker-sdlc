// Records & audit trail screen: filterable read-only audit trail, plus CSV export of bookings and
// calibration history for a chosen date range.
import { html, formData } from '../lib/ui.js';

// FR-023/FR-024: UTC instant as a readable 'YYYY-MM-DD HH:MM UTC' string.
export function formatAuditTimestamp(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const pad = n => String(n).padStart(2, '0');
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())} ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`;
}

export function renderAuditFilters({ items = [], users = [] } = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Filter audit trail</h2>
        <p class="hint">Narrow the audit trail by item, user or date range.</p>
      </div>
      <form data-form="audit-filters" class="stack">
        <div class="row">
          <label class="field">Item
            <select name="itemId">
              <option value="">All items</option>
              ${items.map(item => html`<option value="${item.id}">${item.assetTag} — ${item.name}</option>`)}
            </select>
          </label>
          <label class="field">User
            <select name="userId">
              <option value="">All users</option>
              ${users.map(u => html`<option value="${u.id}">${u.label}</option>`)}
            </select>
          </label>
          <label class="field">Start date
            <input type="date" name="startDate">
          </label>
          <label class="field">End date
            <input type="date" name="endDate">
          </label>
        </div>
        <button type="submit" class="btn primary">Apply filters</button>
      </form>
    </div>
  `;
}

export function renderAuditTable({ entries = [], loading = false } = {}) {
  if (loading) {
    return html`<div class="card"><p class="empty">Loading audit trail…</p></div>`;
  }
  if (!entries || entries.length === 0) {
    return html`<div class="card"><p class="empty">No audit entries match these filters</p></div>`;
  }
  return html`
    <div class="card">
      <table class="table">
        <thead>
          <tr>
            <th>Timestamp</th><th>User</th><th>Record type</th><th>Record</th><th>Field</th><th>Old value</th><th>New value</th>
          </tr>
        </thead>
        <tbody>
          ${entries.map(entry => html`
            <tr>
              <td>${formatAuditTimestamp(entry.timestamp)}</td>
              <td>${entry.userId ?? ''}</td>
              <td>${entry.entityType ?? ''}</td>
              <td>${entry.entityId ?? ''}</td>
              <td>${entry.field ?? ''}</td>
              <td>${entry.oldValue ?? ''}</td>
              <td>${entry.newValue ?? ''}</td>
            </tr>`)}
        </tbody>
      </table>
    </div>
  `;
}

export function renderExportFilters() {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Export CSV</h2>
        <p class="hint">Choose a date range, then download bookings or calibration history as CSV.</p>
      </div>
      <form data-form="export-filters" class="stack">
        <div class="row">
          <label class="field">Start date
            <input type="date" name="startDate" required>
          </label>
          <label class="field">End date
            <input type="date" name="endDate" required>
          </label>
        </div>
        <div class="row">
          <button type="button" class="btn ghost" data-action="export-bookings">Export bookings CSV</button>
          <button type="button" class="btn ghost" data-action="export-calibrations">Export calibration history CSV</button>
        </div>
      </form>
    </div>
  `;
}

export default {
  id: 'csv-export-audit',
  screen: 'records',
  title: 'Audit trail',
  order: 10,
  async mount(element, ctx) {
    let items = [];
    let users = [];
    let entries = [];
    let loading = true;

    function render() {
      element.innerHTML = renderAuditFilters({ items, users }) + renderAuditTable({ entries, loading }) + renderExportFilters();
      bindAuditForm();
      bindExportForm();
    }

    function bindAuditForm() {
      const form = element.querySelector('[data-form="audit-filters"]');
      if (!form) return;
      form.addEventListener('submit', async e => {
        e.preventDefault();
        const values = formData(form);
        const filters = {};
        if (values.itemId) filters.itemId = values.itemId;
        if (values.userId) filters.userId = values.userId;
        if (values.startDate) filters.startDate = values.startDate;
        if (values.endDate) filters.endDate = values.endDate;

        loading = true;
        render();
        try {
          entries = await ctx.api.get('/api/audit?' + new URLSearchParams(filters));
          loading = false;
        } catch (err) {
          ctx.toast(err.message, 'error');
          loading = false;
        }
        render();
      });
    }

    function bindExportForm() {
      const form = element.querySelector('[data-form="export-filters"]');
      if (!form) return;

      const triggerDownload = path => {
        if (!form.reportValidity()) return;
        const values = formData(form);
        const params = new URLSearchParams({ startDate: values.startDate || '', endDate: values.endDate || '' });
        const link = document.createElement('a');
        link.href = `${path}?${params}`;
        link.download = '';
        document.body.appendChild(link);
        link.click();
        link.remove();
        ctx.toast('CSV download started', 'success');
      };

      const bookingsBtn = form.querySelector('[data-action="export-bookings"]');
      const calibrationsBtn = form.querySelector('[data-action="export-calibrations"]');
      if (bookingsBtn) bookingsBtn.addEventListener('click', () => triggerDownload('/api/exports/bookings'));
      if (calibrationsBtn) calibrationsBtn.addEventListener('click', () => triggerDownload('/api/exports/calibrations'));
    }

    try {
      items = await ctx.api.get('/api/equipment?includeRetired=true');
    } catch {
      items = [];
    }
    try {
      entries = await ctx.api.get('/api/audit');
      users = [...new Set(entries.map(e => e.userId))].map(id => ({ id, label: id }));
    } catch {
      entries = [];
      users = [];
    }
    loading = false;
    render();
  },
};
