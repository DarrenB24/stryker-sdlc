// FR-014: an item's bookings for a chosen day, on the 'catalog' screen.
import { html } from '../lib/ui.js';

function today() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

export function renderDayBookings({ date = '', bookings = [] } = {}) {
  return html`
    <div class="card">
      <div class="section-head"><h2>Item's bookings for a day</h2><p class="hint">Pick a day to see who has this item booked.</p></div>
      <form class="toolbar" data-day-form>
        <div class="field">
          <label for="booking-day-date">Date</label>
          <input type="date" name="date" value="${date}" id="booking-day-date" required>
        </div>
        <button type="submit">View day</button>
      </form>
      ${bookings.length === 0
        ? html`<p class="empty">No bookings for this item on the chosen day</p>`
        : html`<table class="table"><thead><tr><th>Start</th><th>End</th><th>Booker</th><th>Status</th><th></th></tr></thead>
            <tbody>${bookings.map(
              b => html`<tr>
                <td>${b.startDisplay}</td>
                <td>${b.endDisplay}</td>
                <td>${b.bookerEmail}</td>
                <td>${b.status === 'cancelled'
                  ? html`<span class="badge red">Cancelled</span>`
                  : html`<span class="badge green">Active</span>`}</td>
                <td>${b.flagged ? html`<span class="badge amber">Flagged</span>` : ''}</td>
              </tr>`
            )}</tbody></table>`}
    </div>
  `;
}

export default {
  id: 'bookings-self-service-catalog',
  screen: 'catalog',
  title: "Item's bookings for a day",
  order: 40,
  async mount(element, ctx) {
    let selectedItemId = null;

    function renderPlaceholder() {
      element.innerHTML = html`<div class="card"><div class="section-head"><h2>Item's bookings for a day</h2></div><p class="empty">Select an item in the catalog to view its bookings for a day.</p></div>`;
    }

    function renderForm(date, bookings) {
      element.innerHTML = renderDayBookings({ date, bookings });
      const form = element.querySelector('[data-day-form]');
      form?.addEventListener('submit', async e => {
        e.preventDefault();
        const chosen = form.elements.date.value;
        try {
          const dayBookings = await ctx.api.get('/api/equipment/' + selectedItemId + '/bookings?date=' + chosen);
          renderForm(chosen, dayBookings);
        } catch (err) {
          ctx.toast(err.message, 'error');
        }
      });
    }

    ctx.events.on('equipment:selected', item => {
      selectedItemId = item?.id ?? item;
      if (selectedItemId) renderForm(today(), []);
    });

    renderPlaceholder();
  },
};
