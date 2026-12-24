import { type HistoryItem, AuditExport, ReviewButtons, SimulatedHook } from './SandboxAudit';
import { useCallback, useEffect, useState } from 'react';

interface LiveRevision {
  revision_id: string;
  fix_id: string;
  version: string;
  environment: string;
  answer: string;
  status: string;
  memory_id: string | null;
  parent_revision_id: string | null;
  sync_status: string;
  sync_step: string;
}

interface LiveTicket {
  ticket_id: string;
  symptoms: string;
  version: string | null;
  environment: string | null;
}

interface LiveTrace {
  trace_id: string;
  ticket_id: string;
  fix_id: string;
  accepted: boolean;
  reason: string;
  revision_id: string | null;
  answer: string | null;
  version: string | null;
  environment: string | null;
  p_correct: number | null;
}

interface LiveReply {
  reply_id: string;
  ticket_id: string;
  usage: string | null;
  revision_id: string | null;
  version: string | null;
  environment: string | null;
}

interface LiveReviewCase {
  correction_id: string;
  ticket_id: string;
  reply_id: string;
  classification: string;
  reason: string;
}

interface SandboxState {
  review_history: HistoryItem[];
  decisions: Record<string, string>;
  isolation: {own_hit: boolean; foreign_hit: boolean} | null;
  mode: 'live_meko' | 'fake_meko';
  meko_connected: boolean;
  tenant: { tenant_id: string; datapack_id: string } | null;
  revisions: LiveRevision[];
  tickets: LiveTicket[];
  traces: LiveTrace[];
  replies: LiveReply[];
  review_queue: LiveReviewCase[];
}

export function LiveMekoView({ httpEnabled }: { httpEnabled: boolean }) {
  const [state, setState] = useState<SandboxState | null>(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string>('');
  const [error, setError] = useState<string>('');

  // Form states
  const [fixId, setFixId] = useState('csv-export');
  const [revVersion, setRevVersion] = useState('v2');
  const [revEnv, setRevEnv] = useState('cloud');
  const [revAnswer, setRevAnswer] = useState(
    'Enable background export jobs in Cloud v2 settings; local installs keep monthly batches.',
  );
  const [parentRevId, setParentRevId] = useState('');

  const [ticketId, setTicketId] = useState('LIVE-102');
  const [symptoms, setSymptoms] = useState('Large CSV export fails with gateway timeout on cloud v2');
  const [ticketVersion, setTicketVersion] = useState('v2');
  const [ticketEnv, setTicketEnv] = useState('cloud');

  const [selectedTicket, setSelectedTicket] = useState('');
  const [selectedRev, setSelectedRev] = useState('');
  const [pCorrect, setPCorrect] = useState('0.95');
  const [wrongCost, setWrongCost] = useState('5');
  const [reviewCost, setReviewCost] = useState('1');
  const [candidatesNote, setCandidatesNote] = useState('');

  const loadStatus = useCallback(async () => {
    if (!httpEnabled) return;
    setBusy(true);
    setMessage('');
    setNotice('');
    try {
      const r = await fetch('/api/live/status', { cache: 'no-store' });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const data: SandboxState = await r.json();
      setState(data);
      setError('');
    } catch {
      setState(null);
      setError('Live Meko sandbox API is unavailable. Start the local server with Live Meko configured.');
    } finally {
      setBusy(false);
    }
  }, [httpEnabled]);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  useEffect(() => {
    if (!state) return;
    if (!selectedTicket && state.tickets.length) {
      setSelectedTicket(state.tickets[0].ticket_id);
    }
    const activeRev = state.revisions.find((r) => r.status === 'active');
    if (activeRev && !state.revisions.some(r => r.revision_id === selectedRev)) {
      setSelectedRev(activeRev.revision_id);
    }
  }, [state, selectedTicket, selectedRev]);

  async function postJson(url: string, body?: unknown, successText?: string) {
    setBusy(true);
    setError('');
    setMessage('');
    setNotice('');
    try {
      const r = await fetch(url, {
        method: 'POST',
        headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) {
        const detail = typeof data.detail === 'string' ? data.detail : `Request failed (${r.status})`;
        setError(detail);
        return null;
      }
      if (data.state) {
        setState(data.state);
      } else if (data.mode) {
        setState(data);
      } else {
        await loadStatus();
      }
      const snapshot: SandboxState = data.state ?? data;
      const revision = url === '/api/live/quickstart'
        ? snapshot.revisions[0]
        : snapshot.revisions?.find(r => r.revision_id === data.revision?.revision_id);
      if (revision && (revision.sync_status !== 'done' || revision.status !== 'active')) {
        setNotice('Revision is ' + revision.status + '. Check sync status and refresh before using it.');
      } else if (url === '/api/live/quickstart') {
        if (revision && snapshot.replies.some(r => r.ticket_id === 'LIVE-101' && r.revision_id === revision.revision_id && r.usage === 'used')) {
          setMessage('LIVE-101 used the active fix. Select it under Supersede active revision to try a correction.');
        } else {
          setNotice('No matching reply recorded for LIVE-101. Check the recent traces.');
        }
      } else if (successText) setMessage(successText);
      return data;
    } catch {
      setError('Network error reaching FixRecall backend.');
      return null;
    } finally {
      setBusy(false);
    }
  }

  if (!httpEnabled) return <SimulatedHook />;
  if (!state) return <section className="state">
    {error ? <><p role="alert">{error}</p><button className="action" onClick={loadStatus}>Retry</button></>
      : <p role="status">Checking sandbox connection…</p>}
  </section>;
  const live = state.mode === 'live_meko';
  const ready = !live || state.meko_connected;
  const activeRevs = state?.revisions.filter((r) => r.status === 'active') ?? [];

  return (
    <div className="live-stack">
      <section className="signal" aria-label="Meko hook connection status">
        <div>
          <div className="eyebrow">
            MEKO HOOK / {!live ? 'FAKE MEKO' : ready ? 'LAST PROBE SUCCEEDED' : 'LAST PROBE FAILED'}
          </div>
          <h2>Test the memory lifecycle</h2>
          <p>{!live ? 'In-process simulation. No live Meko calls.'
            : ready ? 'The last connectivity check passed. Check each revision below to verify its sync outcome.'
            : 'Live Meko is configured but the connection could not be verified. Check the service and retry.'}</p>
          <div className="guide-hero-actions">
            <button className="action ghost-light" disabled={busy} onClick={loadStatus}>Refresh status</button>
            <button
              type="button"
              className="action"
              disabled={busy || !ready || !!state.revisions.length}
              onClick={() =>
                postJson(
                  '/api/live/quickstart',
                  undefined,
                )
              }
            >
              {live ? '1-Click Quickstart on Live Meko' : 'Run simulated quickstart'}
            </button>
            <button
              type="button"
              className="action ghost-light"
              disabled={busy || !ready || !!state.tenant}
              onClick={() => postJson('/api/live/provision', undefined, 'Sandbox tenant Datapack is ready.')}
            >
              Provision Datapack only
            </button>
          </div>
        </div>
        <div className="signal-route">
          <code>{state?.tenant?.tenant_id ?? 'not provisioned'}</code>
          <span aria-hidden="true">→</span>
          <code>{state?.tenant?.datapack_id ? state.tenant.datapack_id.slice(0, 14) + '…' : 'no datapack'}</code>
          <small>
            {state?.revisions.length ?? 0} revisions · {state?.tickets.length ?? 0} tickets ·{' '}
            {state?.review_queue.length ?? 0} review cases
          </small>
        </div>
      </section>

      <section className="panel padded">
        <div className="eyebrow">Tenant isolation · {live ? 'Live sandbox' : 'Fake Meko'}</div>
        <h2>Can another tenant retrieve this fix?</h2>
        <p className="muted">Run Quickstart or publish an active fix first. Search for the same memory in two separate Datapacks.</p>
        <button className="mini-btn" disabled={busy || !ready || !activeRevs.length}
          onClick={() => postJson('/api/live/isolation')}>Test tenant isolation</button>
        {state.isolation && !error && <p role="status">
          <strong>{state.isolation.foreign_hit ? 'Isolation failed' : state.isolation.own_hit ? 'Isolated in this test' : 'Inconclusive'}</strong>
          {' · '}Owner: {state.isolation.own_hit ? 'found' : 'missing'} · Other tenant: {state.isolation.foreign_hit ? 'found' : 'no match'}
        </p>}
      </section>

      {notice && <div className="verdict-banner warn" role="status">{notice}</div>}
      {message && (
        <div className="verdict-banner good" role="status">
          <strong>Done</strong>
          <span>{message}</span>
        </div>
      )}
      {error && (
        <div className="verdict-banner warn" role="alert">
          <strong>Action blocked</strong>
          <span>{error}</span>
        </div>
      )}

      <div className="inspect-grid">
        <section className="panel padded">
          <div className="eyebrow">STEP A · PUBLISH OR CORRECT MEMORY IN MEKO</div>
          <h2>Publish scoped fix / correction</h2>
          <p className="muted">
            Select an active parent to withdraw its advice and flag earlier replies. Check the ledger to confirm the replacement became active.
            {live && ' Live sync revokes the old promotion via REST and promotes the replacement via MCP.'}
          </p>
          <form
            className="live-form"
            onSubmit={async (e) => {
              e.preventDefault();
              const result = await postJson(
                '/api/live/revisions',
                {
                  fix_id: fixId,
                  version: revVersion,
                  environment: revEnv,
                  answer: revAnswer,
                  parent_revision_id: parentRevId || null,
                  auto_sync: true,
                },
                'Publication returned. Verify sync status in the revision ledger below.',
              );
              if (result) setParentRevId('');
            }}
          >
            <div className="form-row">
              <label>
                Fix ID
                <input value={fixId} onChange={(e) => setFixId(e.target.value)} required />
              </label>
              <label>
                Version
                <input value={revVersion} onChange={(e) => setRevVersion(e.target.value)} required />
              </label>
              <label>
                Environment
                <input value={revEnv} onChange={(e) => setRevEnv(e.target.value)} required />
              </label>
            </div>
            <label>
              Supersede active revision (optional — triggers Meko REST revocation + audit)
              <select
                value={parentRevId}
                onChange={(e) => {
                  const id = e.target.value;
                  setParentRevId(id);
                  const found = activeRevs.find((r) => r.revision_id === id);
                  if (found) {
                    setFixId(found.fix_id);
                    setRevVersion(found.version);
                    setRevEnv(found.environment);
                  }
                }}
              >
                <option value="">None (publish brand-new cell)</option>
                {activeRevs.map((r) => (
                  <option key={r.revision_id} value={r.revision_id}>
                    Correct {r.revision_id.slice(0, 8)} ({r.fix_id} · {r.version}/{r.environment})
                  </option>
                ))}
              </select>
            </label>
            <label>
              Approved answer text
              <textarea rows={2} value={revAnswer} onChange={(e) => setRevAnswer(e.target.value)} required />
            </label>
            <button type="submit" className="action" disabled={busy}>
              {parentRevId ? 'Publish Scoped Correction & Sync Meko' : 'Publish & Sync to Meko'}
            </button>
          </form>
        </section>

        <section className="panel padded">
          <div className="eyebrow">STEP B · CREATE TICKET &amp; TEST MEKO SEARCH + MATH GATE</div>
          <h2>Create ticket, decide &amp; record reply</h2>
          <form
            className="live-form"
            onSubmit={async (e) => {
              e.preventDefault();
              const res = await postJson(
                '/api/live/tickets',
                {
                  ticket_id: ticketId,
                  symptoms,
                  version: ticketVersion.trim() || null,
                  environment: ticketEnv.trim() || null,
                },
                `Ticket ${ticketId} created.`,
              );
              if (res) {
                setSelectedTicket(ticketId);
                setTicketId(`LIVE-${Math.floor(103 + Math.random() * 800)}`);
              }
            }}
          >
            <div className="form-row">
              <label>
                Ticket ID
                <input value={ticketId} onChange={(e) => setTicketId(e.target.value)} required />
              </label>
              <label>
                Version (blank = unknown)
                <input value={ticketVersion} onChange={(e) => setTicketVersion(e.target.value)} />
              </label>
              <label>
                Env (blank = unknown)
                <input value={ticketEnv} onChange={(e) => setTicketEnv(e.target.value)} />
              </label>
            </div>
            <label>
              Customer symptoms
              <input value={symptoms} onChange={(e) => setSymptoms(e.target.value)} required />
            </label>
            <button type="submit" className="action" disabled={busy}>
              Create Ticket
            </button>
          </form>

          <hr className="soft-hr" />

          <div className="live-form">
            <div className="form-row">
              <label>
                Ticket
                <select value={selectedTicket} onChange={(e) => setSelectedTicket(e.target.value)}>
                  <option value="">Select ticket</option>
                  {(state?.tickets ?? []).map((t) => (
                    <option key={t.ticket_id} value={t.ticket_id}>
                      {t.ticket_id} ({t.version ?? 'null'}/{t.environment ?? 'null'})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Candidate revision
                <select value={selectedRev} onChange={(e) => setSelectedRev(e.target.value)}>
                  <option value="">Select revision</option>
                  {(state?.revisions ?? []).map((r) => (
                    <option key={r.revision_id} value={r.revision_id}>
                      {r.revision_id.slice(0, 8)} [{r.status}] · {r.fix_id}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="form-row">
              <label>
                p_correct
                <input value={pCorrect} onChange={(e) => setPCorrect(e.target.value)} />
              </label>
              <label>
                wrong_cost (W)
                <input value={wrongCost} onChange={(e) => setWrongCost(e.target.value)} />
              </label>
              <label>
                review_cost (H)
                <input value={reviewCost} onChange={(e) => setReviewCost(e.target.value)} />
              </label>
            </div>
            <div className="guide-hero-actions">
              <button
                type="button"
                className="action"
                disabled={busy || !selectedTicket}
                onClick={async () => {
                  setBusy(true);
                  setCandidatesNote('');
                  try {
                    setError('');
                    const r = await fetch(`/api/live/tickets/${encodeURIComponent(selectedTicket)}/candidates`);
                    if (!r.ok) throw new Error();
                    const d = await r.json();
                    setCandidatesNote(
                      `Meko search status: ${d.status} (${d.sources?.length ?? 0} eligible active source(s))`,
                    );
                  } catch {
                    setError('Candidate search failed. Check the connection and retry.');
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Search Meko Candidates
              </button>
              <button
                type="button"
                className="action"
                disabled={busy || !selectedTicket || !selectedRev}
                onClick={async () => {
                  const rev = state?.revisions.find((r) => r.revision_id === selectedRev);
                  if (!rev) return;
                  const res = await postJson(
                    `/api/live/tickets/${encodeURIComponent(selectedTicket)}/decide`,
                    {
                      fix_id: rev.fix_id,
                      revision_id: rev.revision_id,
                      answer: rev.answer,
                      p_correct: Number(pCorrect),
                      wrong_cost: Number(wrongCost),
                      review_cost: Number(reviewCost),
                    },
                  );
                  if (res?.trace) {
                    setMessage(
                      `Decision ${res.trace.accepted ? 'ACCEPTED' : 'REJECTED'} (${res.trace.reason})`,
                    );
                  }
                }}
              >
                Run Decision Gate
              </button>
            </div>
            {candidatesNote && <small className="muted">{candidatesNote}</small>}
          </div>
        </section>
      </div>

      <div className="inspect-grid">
        <section className="panel padded">
          <div className="eyebrow">MEKO MEMORY REVISIONS ({state?.revisions.length ?? 0})</div>
          <h2>Datapack revision ledger</h2>
          {!state?.revisions.length ? (
            <p className="muted">No live revisions yet. Click 1-Click Quickstart above to seed Meko.</p>
          ) : (
            <ul className="live-list">
              {state.revisions.map((r) => (
                <li key={r.revision_id}>
                  <div>
                    <code>{r.revision_id.slice(0, 10)}</code>{' '}
                    <span className={`badge ${r.status === 'active' ? 'good' : 'warn'}`}>{r.status}</span>{' '}
                    <span className="badge neutral">
                      sync: {r.sync_status}/{r.sync_step}
                    </span>
                  </div>
                  <p>{r.answer}</p>
                  <small className="muted">
                    {r.fix_id} · {r.version}/{r.environment} · Meko ID:{' '}
                    <code>{r.memory_id ? r.memory_id.slice(0, 12) + '…' : 'pending'}</code>
                  </small>
                  {r.sync_status !== 'done' && (
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={busy}
                      onClick={() =>
                        postJson(
                          `/api/live/revisions/${encodeURIComponent(r.revision_id)}/sync`,
                          undefined,
                          'Sync step advanced.',
                        )
                      }
                    >
                      Advance Meko Sync
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel padded">
          <div className="eyebrow">LIVE EXPOSURE AUDIT ({state?.review_queue.length ?? 0})</div>
          <h2>Review queue &amp; recent traces</h2>
          <AuditExport audit={state}/>
          {state?.review_queue.length ? (
            <ul className="live-list">
              {state.review_queue.map((c) => (
                <li key={`${c.correction_id}:${c.ticket_id}`}>
                  <div>
                    <code>{c.ticket_id}</code>{' '}
                    <span className={`badge ${c.classification === 'affected' ? 'warn' : 'neutral'}`}>
                      {c.classification}
                    </span>
                  </div>
                  <small className="muted">{c.reason.replace(/_/g, ' ')}</small>
                  <ReviewButtons decision={state.decisions[`${c.correction_id}:${c.ticket_id}`]} busy={busy}
                    note onDecide={(decision, reason) => postJson('/api/live/review', {
                      ticket_id: c.ticket_id, correction_id: c.correction_id, reply_id: c.reply_id, decision, reason,
                    })}/>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">
              No exposure cases yet. Publish a scoped correction to an active revision that has a recorded reply to see live audit cases appear here.
            </p>
          )}

          {!!state.review_history?.length && <details>
            <summary>Review history ({state.review_history.length})</summary>
            <ul className="live-list">
              {state.review_history.map((entry, i) => <li key={i}>
                <strong>{entry.ticket_id} · {entry.decision}</strong>
                <small>{entry.actor} · {entry.created_at}</small>
                {entry.reason}
              </li>)}
            </ul>
          </details>}

          {!!state?.traces.length && (
            <>
              <h3 style={{ marginTop: 16 }}>Recent decision traces</h3>
              <ul className="live-list">
                {state.traces.slice(0, 5).map((tr) => (
                  <li key={tr.trace_id}>
                    <div>
                      <code>{tr.ticket_id}</code>{' '}
                      <span className={`badge ${tr.accepted ? 'good' : 'warn'}`}>
                        {tr.accepted ? 'accepted' : 'rejected'}
                      </span>{' '}
                      <small>{tr.reason}</small>
                    </div>
                    {tr.accepted && (
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={busy}
                        onClick={() =>
                          postJson(
                            `/api/live/tickets/${encodeURIComponent(tr.ticket_id)}/reply`,
                            {
                              usage: 'used',
                              trace_id: tr.trace_id,
                              revision_id: tr.revision_id,
                              confirmed_answer: tr.answer,
                              version: tr.version,
                              environment: tr.environment,
                            },
                            `Reply receipt recorded for ${tr.ticket_id} using ${tr.revision_id?.slice(0, 8)}.`,
                          )
                        }
                      >
                        Record “Used” Reply Receipt
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
