// FR-019: report a fault on the selected item. Mounts on the 'catalog' screen; tracks the
// currently selected item via the 'equipment:selected' event, same as equipment-retire.js.
import { html, formData } from '../lib/ui.js';

// Pure, DOM-free render so this can be tested under node --test. item: Equipment-like object or
// null/undefined (only .id is required). viewState: { reporting, submitting }.
export function renderReportFaultSection(item, viewState = {}) {
  const { reporting = false, submitting = false } = viewState;

  if (!item) {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Report fault</h2>
          <p class="hint">Select an item in the catalog to report a fault.</p>
        </div>
      </div>
    `;
  }

  // FR-019: the Report fault control is visible to every signed-in role.
  return html`
    <div class="card">
      <div class="section-head">
        <h2>Report fault</h2>
        <p class="hint">Reporting a fault opens a maintenance ticket and takes the item out of service immediately.</p>
      </div>
      ${!reporting ? html`
        <button class="btn ghost" data-action="report-fault">Report fault</button>
      ` : html`
        <form id="report-fault-form" class="stack">
          <label class="field">Description (optional)
            <textarea name="description" rows="3"></textarea>
          </label>
          <div class="row">
            <button type="submit" class="btn primary" ${submitting ? 'disabled' : ''}>Submit</button>
            <button type="button" class="btn ghost" data-action="cancel-report-fault">Cancel</button>
          </div>
        </form>
      `}
    </div>
  `;
}

export default {
  id: 'maintenance-report',
  screen: 'catalog',
  title: 'Report fault',
  order: 26,
  async mount(element, ctx) {
    let selected = null;
    let reporting = false;
    let submitting = false;

    const render = () => {
      element.innerHTML = renderReportFaultSection(selected, { reporting, submitting });
      const reportBtn = element.querySelector('[data-action="report-fault"]');
      const cancelBtn = element.querySelector('[data-action="cancel-report-fault"]');
      const form = element.querySelector('#report-fault-form');
      if (reportBtn) reportBtn.addEventListener('click', () => { reporting = true; render(); });
      if (cancelBtn) cancelBtn.addEventListener('click', () => { reporting = false; render(); });
      if (form) form.addEventListener('submit', async e => {
        e.preventDefault();
        submitting = true;
        render();
        try {
          await ctx.api.post('/api/tickets', { itemId: selected.id, description: formData(form).description || '' });
          reporting = false;
          submitting = false;
          render();
          ctx.toast('Fault reported — the item is now Out of service and a maintenance ticket has been opened', 'success');
          ctx.events.emit('equipment:refresh');
        } catch (err) {
          submitting = false;
          render();
          ctx.toast(err.message, 'error');
        }
      });
    };

    ctx.events.on('equipment:selected', item => { selected = item; reporting = false; submitting = false; render(); });
    render();
  },
};
