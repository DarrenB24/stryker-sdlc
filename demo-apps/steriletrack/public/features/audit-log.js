// Supervisor and auditor read the immutable audit trail, filtered by tray, load and date range.
import { html, formData, formatDate } from '../lib/ui.js';

export default {
  id: 'audit-log',
  screen: 'audit',
  title: 'Audit trail',
  order: 1,
  async mount(element, ctx) {
    let records = [];
    let dateError = '';

    function render() {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <div>
              <h2>Audit filters</h2>
              <p class="muted">Narrow the trail by tray, load, or date range.</p>
            </div>
          </div>
          <form id="audit-filter-form" class="stack">
            <div class="row">
              <label class="field">
                <span>Tray</span>
                <input name="trayId" type="text" placeholder="Tray id" />
              </label>
              <label class="field">
                <span>Load</span>
                <input name="loadId" type="text" placeholder="Load id" />
              </label>
              <label class="field">
                <span>Start date</span>
                <input name="startDate" type="date" />
              </label>
              <label class="field">
                <span>End date</span>
                <input name="endDate" type="date" />
              </label>
            </div>
            ${dateError ? html`<p class="error">${dateError}</p>` : ''}
            <div class="row">
              <button type="submit" class="btn primary">Filter</button>
            </div>
          </form>
        </div>

        <div class="card">
          <div class="section-head">
            <div>
              <h2>Audit records</h2>
            </div>
          </div>
          ${records.length === 0
            ? html`<p class="empty">No audit records match these filters.</p>`
            : html`<table class="table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>User</th>
                    <th>Record type and ID</th>
                    <th>Field changed</th>
                    <th>Old value</th>
                    <th>New value</th>
                  </tr>
                </thead>
                <tbody>
                  ${records.map(record => {
                    const rows = record.fields.length > 0 ? record.fields : [null];
                    return rows.map(field => html`<tr>
                      <td>${formatDate(record.timestamp)}</td>
                      <td>${record.userId}</td>
                      <td>${record.entityType} ${record.entityId}</td>
                      <td>${field ? field.fieldName : '—'}</td>
                      <td>${field ? field.oldValue : '—'}</td>
                      <td>${field ? field.newValue : '—'}</td>
                    </tr>`);
                  })}
                </tbody>
              </table>`}
        </div>
      `;

      element.querySelector('#audit-filter-form')?.addEventListener('submit', onFilter);
    }

    async function onFilter(event) {
      event.preventDefault();
      const form = event.target;
      const data = formData(form);
      dateError = '';

      const params = new URLSearchParams();
      for (const key of ['trayId', 'loadId', 'startDate', 'endDate']) {
        if (data[key]) params.set(key, data[key]);
      }
      const queryString = params.toString() ? '?' + params.toString() : '';

      try {
        const result = await ctx.api.get('/api/audit' + queryString);
        records = Array.isArray(result?.records) ? result.records : [];
        render();
      } catch (err) {
        dateError = err.message;
        records = [];
        render();
      }
    }

    async function refresh() {
      try {
        const result = await ctx.api.get('/api/audit');
        records = Array.isArray(result?.records) ? result.records : [];
      } catch {
        records = [];
      }
      render();
    }

    await refresh();
  },
};
