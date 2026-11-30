// Manager dashboard: utilisation, calibration due/overdue, open tickets for a chosen date range.
import { html, formatDate, formData } from '../lib/ui.js';

export function buildDashboardQuery({ startDate, endDate }) {
  return `startDate=${encodeURIComponent(startDate)}&endDate=${encodeURIComponent(endDate)}`;
}

// FR-021: empty state when no booking in the range gives any item non-zero utilisation.
export function renderUtilisationRows(utilisation) {
  if (!utilisation || utilisation.length === 0 || utilisation.every(u => u.bookedHours === 0)) {
    return '<tr><td colspan="3"><p class="empty">No bookings in this date range — utilisation is 0% for every item</p></td></tr>';
  }
  return html`${utilisation.map(u => html`
    <tr>
      <td>${u.name}</td>
      <td>${u.bookedHours}</td>
      <td>${u.percentage}%</td>
    </tr>
  `)}`;
}

// FR-021: items whose calibration has passed ('Overdue') or falls within the next 14 days ('Due soon').
export function renderCalibrationRows(items) {
  if (!items || items.length === 0) {
    return '<tr><td colspan="4"><p class="empty">No items due or overdue for calibration in this range</p></td></tr>';
  }
  return html`${items.map(item => html`
    <tr>
      <td>${item.assetTag}</td>
      <td>${item.name}</td>
      <td>${formatDate(item.calibrationDueDate)}</td>
      <td><span class="badge">${item.status}</span></td>
    </tr>
  `)}`;
}

// FR-021: every maintenance ticket currently Open or In progress.
export function renderTicketRows(tickets, itemsById = {}) {
  if (!tickets || tickets.length === 0) {
    return '<tr><td colspan="4"><p class="empty">No open maintenance tickets</p></td></tr>';
  }
  return html`${tickets.map(t => html`
    <tr>
      <td>${itemsById[t.itemId]?.assetTag ?? t.itemId}</td>
      <td>${t.reportedBy}</td>
      <td><span class="badge">${t.status}</span></td>
      <td>${formatDate(t.createdAt)}</td>
    </tr>
  `)}`;
}

const LOADING_ROW = colspan => `<tr><td colspan="${colspan}">Loading dashboard…</td></tr>`;

function renderShell(startDate, endDate, error) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Manager dashboard</h2>
        <p class="hint">Review utilisation, calibration status and open tickets for a date range.</p>
      </div>
      <form id="dashboard-filter-form" class="stack">
        <div class="row">
          <div class="field">
            <label for="dashboard-start">Start date</label>
            <input id="dashboard-start" name="startDate" type="date" required value="${startDate}">
          </div>
          <div class="field">
            <label for="dashboard-end">End date</label>
            <input id="dashboard-end" name="endDate" type="date" required value="${endDate}">
            <div data-role="dashboard-error">${error ? html`<p class="error">${error}</p>` : ''}</div>
          </div>
        </div>
        <button type="submit" class="btn primary">View dashboard</button>
      </form>
    </div>
    <div class="card">
      <div class="section-head">
        <h2>Utilisation</h2>
      </div>
      <table class="table">
        <thead><tr><th>Item</th><th>Booked hours</th><th>Utilisation %</th></tr></thead>
        <tbody data-role="utilisation-body">${LOADING_ROW(3)}</tbody>
      </table>
    </div>
    <div class="card">
      <div class="section-head">
        <h2>Calibration due / overdue</h2>
      </div>
      <table class="table">
        <thead><tr><th>Asset tag</th><th>Name</th><th>Calibration due date</th><th>Status</th></tr></thead>
        <tbody data-role="calibration-body">${LOADING_ROW(4)}</tbody>
      </table>
    </div>
    <div class="card">
      <div class="section-head">
        <h2>Open maintenance tickets</h2>
      </div>
      <table class="table">
        <thead><tr><th>Item</th><th>Reported by</th><th>Status</th><th>Reported date</th></tr></thead>
        <tbody data-role="tickets-body">${LOADING_ROW(4)}</tbody>
      </table>
    </div>
  `;
}

export default {
  id: 'dashboard',
  screen: 'dashboard',
  title: 'Manager dashboard',
  order: 1,
  async mount(element, ctx) {
    const today = new Date().toISOString().slice(0, 10);
    let startDate = today;
    let endDate = today;

    const setLoading = () => {
      element.querySelector('[data-role="utilisation-body"]').innerHTML = LOADING_ROW(3);
      element.querySelector('[data-role="calibration-body"]').innerHTML = LOADING_ROW(4);
      element.querySelector('[data-role="tickets-body"]').innerHTML = LOADING_ROW(4);
    };

    const showError = message => {
      const errorEl = element.querySelector('[data-role="dashboard-error"]');
      errorEl.innerHTML = message ? html`<p class="error">${message}</p>` : '';
    };

    const load = async () => {
      setLoading();
      showError(null);
      try {
        const result = await ctx.api.get('/api/dashboard?' + buildDashboardQuery({ startDate, endDate }));
        const itemsById = Object.fromEntries(result.utilisation.map(u => [u.itemId, u]));
        element.querySelector('[data-role="utilisation-body"]').innerHTML = renderUtilisationRows(result.utilisation);
        element.querySelector('[data-role="calibration-body"]').innerHTML = renderCalibrationRows(result.dueOrOverdueItems);
        element.querySelector('[data-role="tickets-body"]').innerHTML = renderTicketRows(result.openTickets, itemsById);
      } catch (err) {
        showError(err.message);
        ctx.toast(err.message, 'error');
      }
    };

    const render = () => {
      element.innerHTML = renderShell(startDate, endDate, null);
      element.querySelector('#dashboard-filter-form').addEventListener('submit', e => {
        e.preventDefault();
        const data = formData(e.target);
        startDate = data.startDate;
        endDate = data.endDate;
        load();
      });
    };

    render();
    await load();
  },
};
