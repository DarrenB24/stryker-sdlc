// FR-011: "Book this item" form for the catalog screen's item-detail region.
import { html } from '../lib/ui.js';

// Pure renderer: no DOM access, so this is directly testable under node --test.
export function renderBookForm({ itemId = '', errors = {} } = {}) {
  return html`
    <div class="card">
      <div class="section-head">
        <h3>Book this item</h3>
        <p class="small">Enter a start and end time to reserve this item.</p>
      </div>
      ${errors.general ? html`<p class="error">${errors.general}</p>` : ''}
      <form data-book-form>
        <input type="hidden" name="itemId" value="${itemId}">
        <div class="field">
          <label>Start time (America/Detroit)</label>
          <input type="datetime-local" name="startTime" required>
          ${errors.startTime ? html`<p class="error">${errors.startTime}</p>` : ''}
        </div>
        <div class="field">
          <label>End time (America/Detroit)</label>
          <input type="datetime-local" name="endTime" required>
          ${errors.endTime ? html`<p class="error">${errors.endTime}</p>` : ''}
        </div>
        <button type="submit" class="btn primary">Book</button>
      </form>
    </div>
  `;
}

// Sorts the server's message under the field it names, so the form shows it near the right input.
function classifyError(message) {
  if (message.startsWith('startTime')) return { startTime: message };
  if (message.startsWith('endTime')) return { endTime: message };
  return { general: message };
}

export default {
  id: 'bookings-create',
  screen: 'catalog',
  title: 'Book this item',
  order: 40,
  async mount(element, ctx) {
    let currentItemId = '';

    function rerender(errors = {}) {
      element.innerHTML = renderBookForm({ itemId: currentItemId, errors });
      attach();
    }

    function attach() {
      const form = element.querySelector('[data-book-form]');
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const startTime = form.elements.startTime.value;
        const endTime = form.elements.endTime.value;
        try {
          await ctx.api.post('/api/bookings', { itemId: currentItemId, startTime, endTime });
          ctx.toast('Booking confirmed for the chosen time', 'success');
          ctx.events.emit('bookings:changed', { itemId: currentItemId });
          rerender();
        } catch (err) {
          rerender(classifyError(err.message));
        }
      });
    }

    ctx.events.on('equipment:selected', ({ id }) => {
      currentItemId = id;
      rerender();
    });

    rerender();
  },
};
