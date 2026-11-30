// Equipment catalog: retire an item (with confirm). Mounts on the 'catalog' screen; tracks the
// currently selected item via the 'equipment:selected' event emitted by the catalog's detail/table region.
import { html } from '../lib/ui.js';

// Pure, DOM-free render so this can be tested under node --test. item: Equipment record or null/undefined.
// viewState: { role, confirming }.
export function renderRetireSection(item, viewState = {}) {
  const { role, confirming = false } = viewState;
  // FR-009: the Retire control is visible to lab managers only.
  if (role !== 'lab_manager') return '';

  if (!item) {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Retire equipment</h2>
          <p class="hint">Select an item in the catalog to retire it.</p>
        </div>
      </div>
    `;
  }

  if (item.status === 'retired') {
    return html`
      <div class="card">
        <div class="section-head">
          <h2>Retire equipment</h2>
          <p class="hint">This item is retired.</p>
        </div>
      </div>
    `;
  }

  return html`
    <div class="card">
      <div class="section-head">
        <h2>Retire equipment</h2>
        <p class="hint">Hide this item from the catalog by default while keeping its history.</p>
      </div>
      <button class="btn ghost" data-action="retire">Retire</button>
      ${confirming ? html`
        <div class="stack">
          <p>Retire ${item.assetTag}? It will be hidden from the catalog by default.</p>
          <div class="row">
            <button class="btn danger" data-action="confirm-retire">Confirm</button>
            <button class="btn ghost" data-action="cancel-retire">Cancel</button>
          </div>
        </div>
      ` : ''}
    </div>
  `;
}

export default {
  id: 'equipment-retire',
  screen: 'catalog',
  title: 'Retire equipment',
  order: 25,
  async mount(element, ctx) {
    let selected = null;
    let confirming = false;

    const role = ctx.role ?? (ctx.user && ctx.user.role);

    const render = () => {
      element.innerHTML = renderRetireSection(selected, { role, confirming });
      const retireBtn = element.querySelector('[data-action="retire"]');
      const confirmBtn = element.querySelector('[data-action="confirm-retire"]');
      const cancelBtn = element.querySelector('[data-action="cancel-retire"]');
      if (retireBtn) retireBtn.addEventListener('click', () => { confirming = true; render(); });
      if (cancelBtn) cancelBtn.addEventListener('click', () => { confirming = false; render(); });
      if (confirmBtn) confirmBtn.addEventListener('click', async () => {
        try {
          await ctx.api.post(`/api/equipment/${selected.id}/retire`, {});
          confirming = false;
          selected = { ...selected, status: 'retired' };
          render();
          ctx.toast('Item retired — hidden from the catalog by default; its history is kept', 'success');
          ctx.events.emit('equipment:changed', { id: selected.id, status: 'retired' });
        } catch (err) {
          ctx.toast(err.message, 'error');
          confirming = false;
          render();
        }
      });
    };

    ctx.events.on('equipment:selected', item => { selected = item; confirming = false; render(); });
    render();
  },
};
