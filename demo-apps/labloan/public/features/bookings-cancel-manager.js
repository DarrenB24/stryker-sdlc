// TASK-010: lab manager cancels any booking with a reason (screen 'catalog').
import { html, formData } from '../lib/ui.js';

// FR-013/FR-015: pure render of the cancel form, with an optional inline error.
export function renderCancelForm({ error } = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Cancel this booking</h2>
        <p>Cancel any booking on behalf of a user. The reason you give is shown to the booker.</p>
      </div>
      <form id="manager-cancel-form" class="stack">
        <label class="field">Booking ID
          <input type="text" name="bookingId" required>
        </label>
        <label class="field">Reason
          <textarea name="reason" rows="3" required></textarea>
        </label>
        ${error ? html`<p class="error">${error}</p>` : ''}
        <div class="row spread">
          <button type="submit" class="btn primary">Confirm cancel</button>
        </div>
      </form>
    </div>`;
}

// FR-015: the inline check run before the confirm() dialog is even shown.
export function isReasonBlank(reason) {
  if (reason === undefined || reason === null) return true;
  return String(reason).trim() === '';
}

export default {
  id: 'bookings-cancel-manager',
  screen: 'catalog',
  title: 'Cancel this booking',
  order: 50,
  async mount(element, ctx) {
    function render(state) {
      element.innerHTML = renderCancelForm(state);
      bindForm();
    }

    function bindForm() {
      const form = element.querySelector('#manager-cancel-form');
      if (!form) return;
      form.addEventListener('submit', async e => {
        e.preventDefault();
        const { bookingId, reason } = formData(form);

        // FR-015: blank reason (or missing booking id) is refused before any dialog or API call.
        if (isReasonBlank(reason) || isReasonBlank(bookingId)) {
          render({ error: 'Enter a reason to cancel this booking.' });
          return;
        }

        // FR-015: a second, explicit confirmation is required before the cancellation is sent.
        if (!confirm('Cancel this booking? The booker will see your reason.')) {
          return;
        }

        try {
          await ctx.api.post('/api/bookings/' + bookingId + '/manager-cancel', { reason });
          ctx.toast('Booking cancelled; the reason is shown to the booker', 'success');
          render();
          ctx.events.emit('booking:cancelled', { id: bookingId });
        } catch (err) {
          render({ error: err.message });
          ctx.toast(err.message, 'error');
        }
      });
    }

    render();
  },
};
