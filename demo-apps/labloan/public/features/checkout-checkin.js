// Check-out and check-in: a day-view booking is checked out to its item, and a checked-out item
// is checked back in with a condition. Mounts on the 'catalog' screen, after TASK-009's day-view table.
import { html } from '../lib/ui.js';

// Pure, DOM-free render so this can be tested under node --test. booking: Booking record or null/undefined.
export function renderCheckoutSection(booking) {
  if (!booking) {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Check out</h2>
          <p class="hint">Select an active booking to check it out.</p>
        </div>
      </div>
    `;
  }

  if (booking.status !== 'active') {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Check out</h2>
          <p class="hint">This booking cannot be checked out.</p>
        </div>
      </div>
    `;
  }

  return html`
    <div class="card">
      <div class="section-head">
        <h2>Check out</h2>
        <p class="hint">Hand this item to the booker and mark it In use.</p>
      </div>
      <button class="btn primary" data-action="checkout" data-id="${booking.id}">Check out</button>
    </div>
  `;
}

// Pure, DOM-free render. item: Equipment record or null/undefined.
export function renderCheckinForm(item) {
  if (!item || item.status !== 'in_use') {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Check in this item</h2>
          <p class="hint">Item is not currently In use.</p>
        </div>
      </div>
    `;
  }

  return html`
    <div class="card">
      <div class="section-head">
        <h2>Check in this item</h2>
        <p class="hint">Record the item's condition as it comes back.</p>
      </div>
      <form data-form="checkin">
        <div class="field">
          <label for="checkin-condition">Condition</label>
          <select name="condition" id="checkin-condition">
            <option value="OK">OK</option>
            <option value="Damaged">Damaged</option>
          </select>
        </div>
        <button type="submit" class="btn primary">Confirm check-in</button>
      </form>
    </div>
  `;
}

export default {
  id: 'checkout-checkin',
  screen: 'catalog',
  title: 'Check out / check in',
  order: 45,
  async mount(element, ctx) {
    let selectedItem = null;
    let selectedBooking = null;
    let checkoutError = '';
    let checkinError = '';

    const render = () => {
      element.innerHTML = renderCheckoutSection(selectedBooking) + renderCheckinForm(selectedItem);

      const checkoutBtn = element.querySelector('[data-action="checkout"]');
      if (checkoutBtn) {
        checkoutBtn.addEventListener('click', async () => {
          try {
            const updated = await ctx.api.post(`/api/bookings/${selectedBooking.id}/checkout`, {});
            ctx.toast('Item checked out — now In use', 'success');
            selectedItem = updated;
            checkoutError = '';
            ctx.events.emit('equipment:changed', updated);
            render();
          } catch (err) {
            ctx.toast(err.message, 'error');
            checkoutError = err.message;
            render();
          }
        });
      }

      const form = element.querySelector('[data-form="checkin"]');
      if (form) {
        form.addEventListener('submit', async (event) => {
          event.preventDefault();
          const condition = form.elements.condition.value;
          try {
            const updated = await ctx.api.post(`/api/bookings/${selectedItem.checkedOutBookingId}/checkin`, { condition });
            ctx.toast('Item checked in — OK sets it Available; Damaged sets it Out of service and opens a maintenance ticket', 'success');
            selectedItem = updated;
            checkinError = '';
            ctx.events.emit('equipment:changed', updated);
            render();
          } catch (err) {
            ctx.toast(err.message, 'error');
            checkinError = err.message;
            render();
          }
        });
      }

      if (checkoutError) {
        const card = element.querySelector('.card');
        if (card) card.insertAdjacentHTML('beforeend', html`<p class="error small">${checkoutError}</p>`);
      }
      if (checkinError) {
        const cards = element.querySelectorAll('.card');
        const card = cards[cards.length - 1];
        if (card) card.insertAdjacentHTML('beforeend', html`<p class="error small">${checkinError}</p>`);
      }
    };

    ctx.events.on('equipment:selected', item => { selectedItem = item; checkinError = ''; render(); });
    ctx.events.on('booking:selected', booking => { selectedBooking = booking; checkoutError = ''; render(); });
    render();
  },
};
