// FR-027: a static panel noting retention, co-located with the audit trail on the 'audit' screen.
import { html } from '../lib/ui.js';

export default {
  id: 'retention',
  screen: 'audit',
  title: 'Retention',
  order: 100,
  async mount(element, ctx) {
    element.innerHTML = html`
      <div class="card">
        <div class="section-head"><h3>Retention</h3></div>
        <p>Records are retained — trays, loads, cases, recalls and audit records are never deleted.</p>
      </div>
    `;
  },
};
