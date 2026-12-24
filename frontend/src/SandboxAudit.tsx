import { useState } from 'react';

type Decision = 'closed' | 'escalated';
export type HistoryItem = {
  ticket_id: string; correction_id: string; reply_id: string; decision: string;
  reason: string; actor: string; created_at: string;
};

type Audit = {
  review_history?: HistoryItem[];
  mode: string;
  review_queue: Array<{ticket_id: string; correction_id: string; reply_id: string; classification: string; reason: string}>;
  decisions: Record<string, string>;
  isolation: {own_hit: boolean; foreign_hit: boolean} | null;
};

export function auditCsv(audit: Audit) {
  const cell = (value: string) => {
    const text = /^[\s]*[=+@\-]/.test(value) ? "'" + value : value;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  const rows = audit.review_queue.map(c => [
    audit.mode, c.ticket_id, c.correction_id, c.reply_id, c.classification, c.reason,
    audit.decisions[c.correction_id + ":" + c.ticket_id] ?? 'open',
  ]);
  return [['mode','ticket','correction','reply','classification','reason','decision'], ...rows]
    .map(row => row.map(cell).join(',')).join('\r\n');
}

export function AuditExport({audit}: {audit: Audit}) {
  function save(kind: 'json' | 'csv') {
    const {mode, review_queue, decisions, isolation, review_history} = audit;
    // Deliberately exclude the rest of the sandbox (answers, symptoms and raw IDs of Datapacks).
    const report = {mode, review_queue, decisions, isolation, review_history, exported_at: new Date().toISOString()};
    const blob = kind === 'json'
      ? new Blob([JSON.stringify(report, null, 2)], {type: 'application/json'})
      : new Blob([auditCsv(report)], {type: 'text/csv;charset=utf-8'});
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `fixrecall-${mode}-audit.${kind}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  return <div className="guide-hero-actions">
    <button className="mini-btn" onClick={() => save('json')}>Export audit JSON</button>
    <button className="mini-btn" disabled={!audit.review_queue.length} onClick={() => save('csv')}>Export cases CSV</button>
  </div>;
}

export function ReviewButtons({decision, busy, onDecide, note = false}: {
  decision?: string; busy: boolean; note?: boolean; onDecide: (d: Decision, reason: string) => void;
}) {
  const [reason, setReason] = useState('');
  return <div>
    <strong role="status">Review · {decision ?? 'open'}</strong>
    {note && !decision && <div className="live-form">
      <label>Review note (optional)<input maxLength={500} value={reason} onChange={e => setReason(e.target.value)}/></label>
    </div>}
    {!decision && <div className="guide-hero-actions">
      <button className="mini-btn" disabled={busy} onClick={() => onDecide('closed', reason.trim())}>Close review</button>
      <button className="mini-btn" disabled={busy} onClick={() => onDecide('escalated', reason.trim())}>Escalate</button>
    </div>}
  </div>;
}

export function SimulatedHook() {
  const [stage, setStage] = useState(0);
  const [decision, setDecision] = useState<Decision>();
  const ticket = 'SIM-101';
  const audit: Audit = {
    mode: 'simulated',
    review_queue: stage === 2 ? [{
      ticket_id: ticket, correction_id: 'rev-02', reply_id: 'reply-01', classification: 'affected',
      reason: 'Reply used rev-01 before withdrawal',
    }] : [],
    decisions: decision ? {'rev-02:SIM-101': decision} : {},
    isolation: null,
  };
  return <div className="live-stack">
    <section className="signal">
      <div>
        <div className="eyebrow">Static preview mode</div>
        <h2>Simulated Mode · CSV export timeout</h2>
        <p>Try a correction with sample data. Nothing goes to Meko or a customer. Leaving this page resets the exercise.</p>
        <div className="guide-hero-actions">
          {stage === 0 && <button className="action" onClick={() => setStage(1)}>Publish fix &amp; record reply</button>}
          {stage === 1 && <button className="action" onClick={() => setStage(2)}>Revoke old fix &amp; publish correction</button>}
          {stage > 0 && <button className="action ghost-light" onClick={() => {setStage(0); setDecision(undefined);}}>Reset simulation</button>}
        </div>
      </div>
      <div className="signal-route" aria-live="polite">
        <code>Cloud v2</code><span>→</span><code>{decision ?? ['Draft','Reply sent','Needs review'][stage]}</code>
      </div>
    </section>
    <div className="inspect-grid">
      <section className="panel padded">
        <div className="eyebrow">01 · Revision ledger</div>
        <h2>What should support recommend?</h2>
        <ul className="live-list">
          <li><strong>rev-01 · {['draft','active','revoked'][stage]}</strong>Split large CSV files into monthly batches.</li>
          {stage > 0 && <li><strong>rev-02 · {stage === 1 ? 'proposed' : 'active'}</strong>Enable background exports for Cloud v2. Local installs still use batches.</li>}
        </ul>
      </section>
      <section className="panel padded">
        <div className="eyebrow">02 · Review queue</div>
        <h2>Who received the old advice?</h2>
        <p aria-live="polite">{['No replies yet.', 'SIM-101 used rev-01. A new fix is ready for Cloud v2.', 'SIM-101 · affected. The original reply still references rev-01.'][stage]}</p>
        {stage === 2 && <>
          <ReviewButtons decision={decision} busy={false} onDecide={setDecision}/>
          <AuditExport audit={audit}/>
        </>}
      </section>
    </div>
  </div>;
}
