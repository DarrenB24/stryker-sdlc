// FR-013/FR-014: Technician records assembly; returns a held tray to Decontamination.
import { html } from '../lib/ui.js';

export const HELD_STATUSES = ['needsRepair', 'needsReprocessing', 'quarantined'];

// FR-014: only held statuses may be sent back to Decontamination
export function canSendToDecontamination(tray) {
  return Boolean(tray) && HELD_STATUSES.includes(tray.status);
}

export function renderSection(tray, instruments) {
  if (!tray) {
    return html`<div class="card">
      <div class="section-head">
        <h2>Assembly & decontamination</h2>
      </div>
      <p class="empty">Select a tray above to record assembly or send it to Decontamination.</p>
    </div>`;
  }

  const rows = instruments.map(instrument => html`<div class="row">
    <span>${instrument.name}</span>
    <div class="field">
      <label for="found-${instrument.id}">Found count</label>
      <input id="found-${instrument.id}" name="foundCount-${instrument.id}" type="number" min="0" step="1">
    </div>
    <div class="field">
      <label><input type="checkbox" name="damaged-${instrument.id}"> Damaged</label>
    </div>
  </div>`);

  return html`<div class="card">
    <div class="section-head">
      <h2>Assembly & decontamination</h2>
    </div>
    <div class="row">
      <button type="button" class="btn primary" data-action="record-assembly">Record assembly</button>
      ${canSendToDecontamination(tray) ? html`<button type="button" class="btn ghost" data-action="send-decontamination">Send to decontamination</button>` : ''}
    </div>
    <form data-role="assembly-form" hidden>
      <div class="stack">${rows}</div>
      <p class="small error" data-form-error hidden></p>
      <div class="row">
        <button type="submit" class="btn primary">Save assembly</button>
      </div>
    </form>
  </div>`;
}

export default {
  id: 'tray-assembly',
  screen: 'trays',
  title: 'Assembly & decontamination',
  order: 50,
  async mount(element, ctx) {
    let tray = null;
    let instruments = [];

    function render() {
      element.innerHTML = renderSection(tray, instruments);
      if (!tray) return;

      const recordButton = element.querySelector('[data-action="record-assembly"]');
      const form = element.querySelector('[data-role="assembly-form"]');
      recordButton.addEventListener('click', () => { form.hidden = !form.hidden; });

      const sendButton = element.querySelector('[data-action="send-decontamination"]');
      if (sendButton) {
        sendButton.addEventListener('click', async () => {
          try {
            const result = await ctx.api.post('/api/trays/' + tray.id + '/decontaminate');
            tray = result.tray;
            ctx.toast('Tray returned to Decontamination', 'success');
            ctx.events.emit('tray:selected', tray.id);
            ctx.events.emit('trays:changed');
            render();
          } catch (err) {
            ctx.toast(err.message, 'error');
          }
        });
      }

      form.addEventListener('submit', async event => {
        event.preventDefault();
        const formError = element.querySelector('[data-form-error]');
        const counts = instruments.map(instrument => ({
          trayInstrumentId: instrument.id,
          foundCount: Number(element.querySelector(`[name="foundCount-${instrument.id}"]`).value),
          damaged: Boolean(element.querySelector(`[name="damaged-${instrument.id}"]`).checked),
        }));
        try {
          const result = await ctx.api.post('/api/trays/' + tray.id + '/assembly', { counts });
          tray = result.tray;
          if (tray.status === 'assembled') {
            ctx.toast('Assembly recorded — tray is now Assembled', 'success');
          } else {
            ctx.toast('Assembly recorded — tray needs repair and cannot be put in a load', 'success');
          }
          ctx.events.emit('tray:selected', tray.id);
          ctx.events.emit('trays:changed');
          render();
        } catch (err) {
          formError.hidden = false;
          formError.textContent = err.message;
          ctx.toast(err.message, 'error');
        }
      });
    }

    render();

    const off = ctx.events.on('tray:selected', async trayId => {
      const result = await ctx.api.get('/api/trays/' + trayId);
      tray = result.tray;
      instruments = result.instruments;
      render();
    });

    return () => off();
  },
};
