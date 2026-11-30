// TASK-005: equipment catalog search and filter (screen 'catalog').
import { html, formatDate, formData } from '../lib/ui.js';

const STATUS_OPTIONS = ['', 'Available', 'In use', 'Out of service', 'Retired'];
const EMPTY_MESSAGE = 'No equipment matches your search — clear filters or ask a lab manager to add equipment';

// FR-008: query string built only from the non-empty/non-false filters, each value encoded.
export function buildEquipmentQuery(filters = {}) {
  const { text, category, location, status, includeRetired } = filters;
  const parts = [];
  if (text) parts.push('text=' + encodeURIComponent(text));
  if (category) parts.push('category=' + encodeURIComponent(category));
  if (location) parts.push('location=' + encodeURIComponent(location));
  if (status) parts.push('status=' + encodeURIComponent(status));
  if (includeRetired) parts.push('includeRetired=' + encodeURIComponent('true'));
  return parts.join('&');
}

// FR-008: results table rows, or the empty-state message when there are none.
export function renderEquipmentRows(items) {
  if (!items || items.length === 0) {
    return html`<tr><td colspan="6"><p class="empty">${EMPTY_MESSAGE}</p></td></tr>`;
  }
  return items.map(item => html`
    <tr data-id="${item.id}" class="equipment-row">
      <td>${item.assetTag}</td>
      <td>${item.name}</td>
      <td>${item.category}</td>
      <td>${item.location}</td>
      <td><span class="badge">${item.status}</span></td>
      <td>${formatDate(item.calibrationDueDate)}</td>
    </tr>`);
}

export default {
  id: 'equipment-search',
  screen: 'catalog',
  title: 'Search catalog',
  order: 1,
  async mount(element, ctx) {
    const filters = { text: '', category: '', location: '', status: '', includeRetired: false };

    function renderShell(bodyHtml) {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h2>Search catalog</h2>
            <p>Find equipment by name, asset tag, category, location or status.</p>
          </div>
          <form id="equipment-search-form" class="stack">
            <div class="row">
              <label class="field">Name or asset tag
                <input type="text" name="text" value="${filters.text}" placeholder="e.g. drill or TR-00001">
              </label>
              <label class="field">Category
                <input type="text" name="category" value="${filters.category}">
              </label>
              <label class="field">Location
                <input type="text" name="location" value="${filters.location}">
              </label>
              <label class="field">Status
                <select name="status">
                  ${STATUS_OPTIONS.map(opt => html`<option value="${opt}" ${opt === filters.status ? 'selected' : ''}>${opt === '' ? 'Any status' : opt}</option>`)}
                </select>
              </label>
            </div>
            <div class="row spread">
              <label class="row"><input type="checkbox" name="includeRetired" ${filters.includeRetired ? 'checked' : ''}> Include retired</label>
              <button type="submit" class="btn primary">Search</button>
            </div>
          </form>
        </div>
        <div class="card">
          <table class="table">
            <thead>
              <tr>
                <th>Asset tag</th><th>Name</th><th>Category</th><th>Location</th><th>Status</th><th>Calibration due date</th>
              </tr>
            </thead>
            <tbody id="equipment-results">${bodyHtml}</tbody>
          </table>
        </div>`;
    }

    async function search() {
      renderShell(html`<tr><td colspan="6"><p class="empty">Searching catalog…</p></td></tr>`);
      try {
        const items = await ctx.api.get('/api/equipment?' + buildEquipmentQuery(filters));
        renderShell(renderEquipmentRows(items));
      } catch (err) {
        renderShell(html`<tr><td colspan="6"><p class="error">${err.message}</p></td></tr>`);
        ctx.toast(err.message, 'error');
      }
      bindRowClicks();
      bindForm();
    }

    function bindRowClicks() {
      const body = element.querySelector('#equipment-results');
      if (!body) return;
      body.addEventListener('click', e => {
        const row = e.target.closest('tr[data-id]');
        if (!row) return;
        ctx.events.emit('equipment:selected', { id: row.dataset.id });
      });
    }

    function bindForm() {
      const form = element.querySelector('#equipment-search-form');
      if (!form) return;
      form.addEventListener('submit', e => {
        e.preventDefault();
        const values = formData(form);
        filters.text = values.text || '';
        filters.category = values.category || '';
        filters.location = values.location || '';
        filters.status = values.status || '';
        filters.includeRetired = Boolean(values.includeRetired);
        search();
      });
    }

    const off = ctx.events.on('equipment:refresh', () => search());
    await search();
    return off;
  },
};
