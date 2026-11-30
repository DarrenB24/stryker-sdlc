// FR-012/FR-014: my bookings — upcoming (with cancel) and past, on the 'my-bookings' screen.
import { html } from '../lib/ui.js';

export function renderMyBookings({ upcoming = [], past = [] } = {}) {
  return html`
    <div class="card">
      <div class="section-head"><h2>Upcoming bookings</h2></div>
      ${upcoming.length === 0
        ? html`<p class="empty">No upcoming bookings — browse the catalog to book equipment</p>`
        : html`<table class="table"><thead><tr><th>Item</th><th>Start</th><th>End</th><th>Status</th><th></th></tr></thead>
            <tbody>${upcoming.map(
              b => html`<tr>
                <td>${b.itemName} (${b.assetTag})</td>
                <td>${b.startDisplay}</td>
                <td>${b.endDisplay}</td>
                <td>${b.flagged
                  ? html`<span class="badge amber">Flagged</span> ${b.flagReason}`
                  : html`<span class="badge green">Active</span>`}</td>
                <td><button type="button" class="btn ghost" data-cancel-id="${b.id}">Cancel</button></td>
              </tr>`
            )}</tbody></table>`}
    </div>
    <div class="card">
      <div class="section-head"><h2>Past bookings</h2></div>
      ${past.length === 0
        ? html`<p class="empty">No past bookings yet</p>`
        : html`<table class="table"><thead><tr><th>Item</th><th>Start</th><th>End</th><th>Outcome</th></tr></thead>
            <tbody>${past.map(
              b => html`<tr>
                <td>${b.itemName} (${b.assetTag})</td>
                <td>${b.startDisplay}</td>
                <td>${b.endDisplay}</td>
                <td>${b.status === 'cancelled'
                  ? html`<span class="badge red">Cancelled</span>`
                  : html`<span class="badge green">Completed</span>`}</td>
              </tr>`
            )}</tbody></table>`}
    </div>
  `;
}

export default {
  id: 'bookings-self-service-my-bookings',
  screen: 'my-bookings',
  title: 'My bookings',
  order: 10,
  async mount(element, ctx) {
    element.innerHTML = html`<p class="loading">Loading your bookings…</p>`;

    async function load() {
      try {
        const data = await ctx.api.get('/api/bookings/mine');
        element.innerHTML = renderMyBookings(data);
        wire();
      } catch (err) {
        element.innerHTML = html`<p class="error">${err.message}</p>`;
      }
    }

    function wire() {
      element.querySelectorAll('[data-cancel-id]').forEach(button => {
        button.addEventListener('click', async () => {
          const id = button.getAttribute('data-cancel-id');
          try {
            await ctx.api.post('/api/bookings/' + id + '/cancel');
            ctx.toast('Booking cancelled', 'success');
            load();
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      });
    }

    await load();
  },
};
