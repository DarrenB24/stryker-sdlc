// Dashboard screen: date-ranged load outcomes and currently-sterile trays expiring soon.
import { html, formData } from '../lib/ui.js';

function summaryMarkup(result) {
  if (!result) {
    return html`
      <div class="card">
        <div class="section-head"><h3>Load outcomes</h3></div>
        <div class="empty">Choose a date range and select Update to see load outcomes.</div>
      </div>
      <div class="card">
        <div class="section-head"><h3>Expiring soon</h3></div>
        <div class="empty">Choose a date range and select Update to see expiring trays.</div>
      </div>
    `;
  }
  const { loadsRun, failedPercentage, traysReprocessed, expiringSoonCount } = result;
  // FR-024: zero loads run shows an explicit empty state, not an error
  const outcomes = loadsRun === 0
    ? html`<div class="empty">No loads were run in this date range — try a wider range.</div>`
    : html`
      <div class="stats">
        <div class="stat"><div class="stat-label">Loads run</div><div class="stat-value">${loadsRun}</div></div>
        <div class="stat"><div class="stat-label">Percentage failed</div><div class="stat-value">${failedPercentage}%</div></div>
        <div class="stat"><div class="stat-label">Trays sent to reprocessing</div><div class="stat-value">${traysReprocessed}</div></div>
      </div>
    `;
  return html`
    <div class="card">
      <div class="section-head"><h3>Load outcomes</h3></div>
      ${outcomes}
    </div>
    <div class="card">
      <div class="section-head"><h3>Expiring soon</h3></div>
      <div class="stats">
        <div class="stat">
          <div class="stat-label">Sterile trays expiring within 7 days</div>
          <div class="stat-value">${expiringSoonCount}</div>
        </div>
      </div>
      <button type="button" class="btn ghost" data-action="view-trays">View sterile trays</button>
    </div>
  `;
}

export default {
  id: 'dashboard',
  screen: 'dashboard',
  title: 'Dashboard',
  order: 10,
  async mount(element, ctx) {
    let lastResult = null;

    function render() {
      element.innerHTML = html`
        <div class="card">
          <div class="section-head">
            <h3>Date range</h3>
            <div class="stat-note">Both dates are required.</div>
          </div>
          <form data-form="range">
            <div class="split">
              <label class="field">Start date
                <input type="date" name="startDate" required>
              </label>
              <label class="field">End date
                <input type="date" name="endDate" required>
              </label>
            </div>
            <div class="toolbar">
              <button type="submit" class="btn primary">Update</button>
            </div>
            <div class="field-error" data-el="range-error"></div>
          </form>
        </div>
        ${summaryMarkup(lastResult)}
      `;

      const form = element.querySelector('[data-form="range"]');
      const errorEl = element.querySelector('[data-el="range-error"]');
      form.addEventListener('submit', async e => {
        e.preventDefault();
        errorEl.textContent = '';
        const { startDate, endDate } = formData(form);
        try {
          lastResult = await ctx.api.get(`/api/dashboard?startDate=${encodeURIComponent(startDate)}&endDate=${encodeURIComponent(endDate)}`);
          render();
        } catch (err) {
          // FR-024: validation error for an inverted range is shown under the date range filter
          errorEl.textContent = err.message.charAt(0).toUpperCase() + err.message.slice(1);
        }
      });

      const viewTrays = element.querySelector('[data-action="view-trays"]');
      if (viewTrays) viewTrays.addEventListener('click', () => ctx.navigate('trays'));
    }

    render();
  },
};
