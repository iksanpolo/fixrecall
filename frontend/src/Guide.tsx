import { useEffect, useState } from 'react';

interface Stage {
  id: string;
  step: string;
  title: string;
  short: string;
  plain: string;
  underHood: string;
  why: string;
}

const STAGES: Stage[] = [
  {
    id: 'ticket',
    step: '01',
    title: 'Support ticket arrives',
    short: 'Capture exact scope',
    plain:
      'Think of this like checking the exact model and year of a car before giving repair advice. If the customer did not mention their software version or environment, FixRecall stops and asks instead of guessing.',
    underHood:
      'POST /tenants/{id}/tickets stores symptoms, version, and environment. Missing version or environment stays null and triggers missing_scope.',
    why: 'Prevents applying a cloud fix to an on-premise customer or an outdated release.',
  },
  {
    id: 'meko',
    step: '02',
    title: 'Scoped Meko retrieval',
    short: 'Isolated memory search',
    plain:
      'FixRecall searches only that customer organization’s private memory vault (Meko Datapack) for previously approved fixes—never peeking into another company’s records.',
    underHood:
      'LiveMeko calls MCP context_search on the tenant’s bound datapack_id, then intersects [fixrecall:rev_id] markers with SQLite active revisions.',
    why: 'In our 96-case paraphrase benchmark, this achieved 93.75% recall (45/48) with 0 observed cross-tenant leaks.',
  },
  {
    id: 'gate',
    step: '03',
    title: 'Dual safety & math gate',
    short: 'Exact quote + risk math',
    plain:
      'Before an answer is allowed through, it must pass two locks: it must match an engineer-approved fix word-for-word, and the math must show that the risk of being wrong is cheaper than human review.',
    underHood:
      'reject_answer() checks exact provenance against active sources and runs expected_loss_gate((1 - p) * W <= H + e * Wr).',
    why: 'In our benchmark, raw semantic search alone produced 12 wrong auto-answers on distractors; the abstention gate is designed to block unsupported or risky replies.',
  },
  {
    id: 'receipt',
    step: '04',
    title: 'Verified reply receipt',
    short: 'Re-check & record',
    plain:
      'Like a pharmacy prescription receipt, FixRecall double-checks that the fix is still active right when the reply is confirmed, then writes down exactly which revision the customer received.',
    underHood:
      'POST /tickets/{id}/replies re-queries Meko and SQLite inside the confirmation flow, rejecting edited or withdrawn answers.',
    why: 'Creates an auditable link between each customer reply and the exact memory revision used.',
  },
  {
    id: 'correction',
    step: '05',
    title: 'Scoped correction & Meko sync',
    short: 'Revoke old, promote new',
    plain:
      'When engineers discover a better fix for cloud v2, FixRecall retires the old advice for cloud v2 only, deletes the stale promoted memory from Meko, promotes the new fix, and verifies it in a fresh session.',
    underHood:
      'Transactional outbox: SQLite withdraws parent -> REST DELETE /api/v1/promoted-memories/{id} -> MCP memory_add + memory_promote -> clean-session verify.',
    why: 'Stops stale advice from resurfacing while leaving unrelated scopes (such as on-premise) intact.',
  },
  {
    id: 'audit',
    step: '06',
    title: 'Historical exposure audit',
    short: 'Find who needs follow-up',
    plain:
      'FixRecall scans past receipts with four backend audit states (affected, verify, excluded, quarantine) and organizes the workspace Impact Map into Confirmed Affected, Needs Verification (missing logs), Excluded Controls, and After Correction.',
    underHood:
      'audit_exposure() never guesses when fields or traces are missing—incomplete records are flagged as verify instead of silently cleared.',
    why: 'Support teams follow up with the exact customers affected without spamming unaffected accounts.',
  },
];

const BENCHMARK_ARMS = [
  {
    name: 'Live Meko Datapack (semantic)',
    recall: 93.75,
    hits: '45/48',
    wrongRaw: 12,
    distractorFp: 6,
    leaks: 0,
    note: 'Highest paraphrase recall; requires FixRecall abstention gate to stop 12 raw wrong auto-answers.',
    highlight: true,
  },
  {
    name: 'SQLite FTS5 (keyword)',
    recall: 91.67,
    hits: '44/48',
    wrongRaw: 6,
    distractorFp: 3,
    leaks: 0,
    note: 'Strong keyword matching, but still produces 6 wrong auto-answers without a calibrated gate.',
    highlight: false,
  },
  {
    name: 'Character similarity (nearest)',
    recall: 0,
    hits: '0/48',
    wrongRaw: 0,
    distractorFp: 0,
    leaks: 0,
    note: 'Misses all 48 natural-language paraphrases when wording changes.',
    highlight: false,
  },
  {
    name: 'Exact SQL substring',
    recall: 0,
    hits: '0/48',
    wrongRaw: 0,
    distractorFp: 0,
    leaks: 0,
    note: 'Safe on exact repeats, but cannot match reworded customer tickets.',
    highlight: false,
  },
];

export function Guide({ onOpenLive }: { onOpenLive: () => void }) {
  const [activeIdx, setActiveIdx] = useState(0);
  const [playing, setPlaying] = useState(true);

  // Interactive Expected-Loss Gate state
  const [pCorrect, setPCorrect] = useState(0.88);
  const [wrongCost, setWrongCost] = useState(5);
  const [reviewCost, setReviewCost] = useState(1);

  // Interactive Conformal Risk Cushion state
  const [sampleSize, setSampleSize] = useState(25);
  const [observedErrors, setObservedErrors] = useState(1);
  const targetAlpha = 0.1;

  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => {
      setActiveIdx((i) => (i + 1) % STAGES.length);
    }, 4000);
    return () => clearInterval(timer);
  }, [playing]);

  const stage = STAGES[activeIdx];
  // Match backend Decimal precision so boundary cases like p=0.70, W=5, H=1.50 agree exactly.
  const wrongCostScaled = Math.round((1 - pCorrect) * 100) * Math.round(wrongCost * 100);
  const reviewCostScaled = Math.round(reviewCost * 100) * 100;
  const expectedWrongCost = wrongCostScaled / 10000;
  const gateAccepts = wrongCostScaled <= reviewCostScaled;
  const maxBar = Math.max(expectedWrongCost, reviewCost, 1);

  const clampedErrors = Math.min(observedErrors, sampleSize);
  const conformalUpper = (clampedErrors + 1) / (sampleSize + 1);
  const conformalPasses = sampleSize >= 2 && conformalUpper <= targetAlpha;
  const cushionPct = (1 / (sampleSize + 1)) * 100;

  return (
    <div className="guide-stack">
      <section className="signal guide-hero" aria-label="Plain-language summary">
        <div>
          <div className="eyebrow">PLAIN-LANGUAGE GUIDE / HOW FIXRECALL WORKS</div>
          <h2>A safety recall ledger for AI support memory</h2>
          <p>
            Imagine a pharmacy updating dosage advice for one batch of medicine. You would never guess which patients received the old label—you check the exact receipt ledger. FixRecall brings that same discipline to AI customer support powered by Meko collective memory.
          </p>
          <div className="guide-hero-actions">
            <button type="button" className="action" onClick={onOpenLive}>
              Test Live Meko Hook <span aria-hidden="true">↗</span>
            </button>
            <button
              type="button"
              className="action ghost-light"
              onClick={() => setPlaying((v) => !v)}
            >
              {playing ? 'Pause flow animation' : 'Play flow animation'}
            </button>
          </div>
        </div>
        <div className="hero-stats" aria-label="Key verified metrics">
          <div>
            <strong>93.75%</strong>
            <small>Meko paraphrase recall (45/48)</small>
          </div>
          <div>
            <strong>0</strong>
            <small>Cross-tenant leaks</small>
          </div>
          <div>
            <strong>4</strong>
            <small>Honest audit states</small>
          </div>
        </div>
      </section>

      <section className="panel padded" aria-labelledby="flow-heading">
        <div className="flow-head">
          <div>
            <div className="eyebrow">01 / ANIMATED ARCHITECTURE WALKTHROUGH</div>
            <h2 id="flow-heading">How a ticket and correction move through FixRecall &amp; Meko</h2>
          </div>
          <div className="flow-controls">
            <button
              type="button"
              className="mini-btn"
              onClick={() => {
                setPlaying(false);
                setActiveIdx((i) => (i - 1 + STAGES.length) % STAGES.length);
              }}
            >
              ← Prev
            </button>
            <button
              type="button"
              className="mini-btn"
              onClick={() => setPlaying((v) => !v)}
            >
              {playing ? 'Pause' : 'Auto-play'}
            </button>
            <button
              type="button"
              className="mini-btn"
              onClick={() => {
                setPlaying(false);
                setActiveIdx((i) => (i + 1) % STAGES.length);
              }}
            >
              Next →
            </button>
          </div>
        </div>

        <div className="flow-svg-wrap" role="img" aria-label={`Animated workflow diagram highlighting step ${stage.step}: ${stage.title}`}>
          <svg viewBox="0 0 960 150" className="flow-svg" preserveAspectRatio="xMidYMid meet">
            <defs>
              <linearGradient id="pipeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#294b39" />
                <stop offset="50%" stopColor="#006e56" />
                <stop offset="100%" stopColor="#427d40" />
              </linearGradient>
            </defs>
            <line x1="80" y1="68" x2="880" y2="68" className="pipe-base" />
            <line
              x1="80"
              y1="68"
              x2="880"
              y2="68"
              className={`pipe-flow ${playing ? 'is-playing' : ''}`}
              stroke="url(#pipeGrad)"
            />
            {STAGES.map((s, idx) => {
              const cx = 80 + idx * 160;
              const isActive = idx === activeIdx;
              const isDone = idx < activeIdx;
              return (
                <g
                  key={s.id}
                  className={`flow-node ${isActive ? 'active' : ''} ${isDone ? 'done' : ''}`}
                  onClick={() => {
                    setPlaying(false);
                    setActiveIdx(idx);
                  }}
                  style={{ cursor: 'pointer' }}
                >
                  {isActive && <circle cx={cx} cy="68" r="32" className="node-pulse" />}
                  <circle cx={cx} cy="68" r="24" className="node-circle" />
                  <text x={cx} y="73" textAnchor="middle" className="node-num">
                    {s.step}
                  </text>
                  <text x={cx} y="114" textAnchor="middle" className="node-label">
                    {s.short}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="stage-pills" role="tablist" aria-label="Workflow stages">
          {STAGES.map((s, idx) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={idx === activeIdx}
              className={`stage-pill ${idx === activeIdx ? 'active' : ''}`}
              onClick={() => {
                setPlaying(false);
                setActiveIdx(idx);
              }}
            >
              <code>{s.step}</code> {s.title}
            </button>
          ))}
        </div>

        <div className="stage-detail" aria-live="polite">
          <div className="stage-card">
            <div className="eyebrow">IN PLAIN WORDS</div>
            <h3>
              Step {stage.step}: {stage.title}
            </h3>
            <p>{stage.plain}</p>
          </div>
          <div className="stage-card">
            <div className="eyebrow">UNDER THE HOOD (MEKO + SQLITE)</div>
            <p className="mono-box">
              <code>{stage.underHood}</code>
            </p>
            <div className="eyebrow" style={{ marginTop: 12 }}>
              WHY IT MATTERS
            </div>
            <p>{stage.why}</p>
          </div>
        </div>
      </section>

      <section className="panel padded" aria-labelledby="math-heading">
        <div className="eyebrow">02 / MATHEMATICAL METHODS IN BACKEND/SAFETY.PY</div>
        <h2 id="math-heading">The 4 mathematical safeguards behind FixRecall</h2>
        <p className="muted" style={{ marginBottom: 18 }}>
          Every formula below is implemented directly in <code>backend/safety.py</code>. Try moving the sliders to see how the math decides when to trust an answer versus ask a human.
        </p>

        <div className="math-grid">
          <article className="math-card">
            <div className="eyebrow">METHOD 1 · EXPECTED-LOSS GATE</div>
            <h3>When is auto-answering safer than human review?</h3>
            <div className="formula-box" aria-label="Expected loss formula">
              <code>(1 - p) · W ≤ H + e · W_r</code>
            </div>
            <p className="muted">
              <strong>Plain English:</strong> Multiply the chance of being wrong <code>(1 - p)</code> by the cost of a wrong answer <code>W</code>. Only accept automatically if eligibility is already confirmed and that expected loss is no larger than the cost of human review <code>H</code> (plus any reviewer error cost <code>e · W_r</code>). This interactive demo illustrates <code>e = 0</code> assuming eligibility is met.
            </p>

            <div className="slider-box">
              <label>
                <span>
                  Hypothetical calibrated probability <code>p</code>: <strong>{(pCorrect * 100).toFixed(0)}%</strong>
                </span>
                <input
                  type="range"
                  min="0.50"
                  max="1.00"
                  step="0.01"
                  value={pCorrect}
                  onChange={(e) => setPCorrect(Number(e.target.value))}
                />
              </label>
              <label>
                <span>
                  Wrong-answer cost <code>W</code>: <strong>{wrongCost}</strong>
                </span>
                <input
                  type="range"
                  min="1"
                  max="20"
                  step="1"
                  value={wrongCost}
                  onChange={(e) => setWrongCost(Number(e.target.value))}
                />
              </label>
              <label>
                <span>
                  Human review cost <code>H</code>: <strong>{reviewCost}</strong>
                </span>
                <input
                  type="range"
                  min="0.5"
                  max="10"
                  step="0.5"
                  value={reviewCost}
                  onChange={(e) => setReviewCost(Number(e.target.value))}
                />
              </label>
            </div>

            <div className="meter-group">
              <div className="meter-row">
                <span>
                  Expected wrong cost <code>(1-p)·W</code> = <strong>{expectedWrongCost.toFixed(2)}</strong>
                </span>
                <div className="bar-track">
                  <div
                    className={`bar-fill ${gateAccepts ? 'good' : 'warn'}`}
                    style={{ width: `${Math.min(100, (expectedWrongCost / maxBar) * 100)}%` }}
                  />
                </div>
              </div>
              <div className="meter-row">
                <span>
                  Human review cost <code>H</code> = <strong>{reviewCost.toFixed(2)}</strong>
                </span>
                <div className="bar-track">
                  <div
                    className="bar-fill neutral"
                    style={{ width: `${Math.min(100, (reviewCost / maxBar) * 100)}%` }}
                  />
                </div>
              </div>
            </div>

            <div className={`verdict-banner ${gateAccepts ? 'good' : 'warn'}`} role="status">
              <strong>{gateAccepts ? 'AUTO-ACCEPT' : 'HOLD FOR HUMAN REVIEW'}</strong>
              <span>
                {gateAccepts
                  ? `Expected mistake cost (${expectedWrongCost.toFixed(2)}) is within review budget (${reviewCost.toFixed(2)}).`
                  : `Expected mistake cost (${expectedWrongCost.toFixed(2)}) exceeds review budget (${reviewCost.toFixed(2)}); route to a human.`}
              </span>
            </div>
          </article>

          <article className="math-card">
            <div className="eyebrow">METHOD 2 · CONFORMAL RISK CONTROL</div>
            <h3>Finite-sample safety cushion (+1 worst case)</h3>
            <div className="formula-box" aria-label="Conformal risk formula">
              <code>R̂(t) = (∑ L_i(t) + 1) / (n + 1) ≤ α</code>
            </div>
            <p className="muted">
              <strong>Plain English:</strong> Before selecting a confidence cutoff <code>t</code> on <code>n</code> exchangeable calibration tickets (with an independently fixed model and grid), FixRecall adds one imaginary worst-case mistake (<code>+1</code>) to both numerator and denominator. This selects a threshold targeting marginal expected loss <code>≤ α</code>; if one threshold fails, the backend checks stricter grid thresholds before rejecting all.
            </p>

            <div className="slider-box">
              <label>
                <span>
                  Calibration sample size <code>n</code>: <strong>{sampleSize}</strong>
                </span>
                <input
                  type="range"
                  min="2"
                  max="120"
                  step="1"
                  value={sampleSize}
                  onChange={(e) => setSampleSize(Number(e.target.value))}
                />
              </label>
              <label>
                <span>
                  Observed errors <code>∑ L_i</code>: <strong>{clampedErrors}</strong>
                </span>
                <input
                  type="range"
                  min="0"
                  max="10"
                  step="1"
                  value={clampedErrors}
                  onChange={(e) => setObservedErrors(Number(e.target.value))}
                />
              </label>
            </div>

            <div className="verdict-banner neutral" role="status">
              <strong>
                R̂(t) = {conformalUpper.toFixed(3)} vs target α = {targetAlpha.toFixed(2)}
              </strong>
              <span>
                Safety cushion <code>1/(n+1)</code> = {cushionPct.toFixed(1)}% ·{' '}
                {conformalPasses
                  ? 'This threshold meets the marginal selection criterion (≤ α).'
                  : 'This threshold fails; backend checks stricter grid thresholds or rejects all.'}
              </span>
            </div>
          </article>

          <article className="math-card">
            <div className="eyebrow">METHOD 3 · RECENCY DRIFT &amp; KISH ESS</div>
            <h3>Forgetting stale calibration after a release shift</h3>
            <div className="formula-box" aria-label="Drift and Kish ESS formulas">
              <code>w_i = 2^((t_i - t_max) / half_life)</code>
              <code>ESS = (∑ w_i)² / (∑ w_i²)</code>
            </div>
            <p className="muted">
              <strong>Plain English:</strong> Every <code>half_life</code> period, older tickets lose half their relative weight, and the weighted risk check still includes the <code>+1</code> pseudo-observation penalty. <strong>Kish Effective Sample Size (ESS)</strong> measures how evenly weights are spread across examples (default floor <code>min_effective_n = 2</code>, configurable higher); if ESS is below the floor, FixRecall rejects all.
            </p>
            <p className="muted">
              <strong>Honest limit:</strong> Kish ESS measures weight spread, not absolute freshness (equally old tickets can still have high ESS, so absolute age must be checked separately). This is a recency heuristic, not a distribution-free guarantee under drift or label delay (see <code>stress.py</code>).
            </p>
          </article>

          <article className="math-card">
            <div className="eyebrow">METHOD 4 · FOUR-STATE AUDIT LOGIC</div>
            <h3>Never treating missing evidence as safe</h3>
            <div className="audit-matrix">
              <div>
                <span className="badge warn">quarantine</span>
                <span>Unknown tenant identity — never look up or serve.</span>
              </div>
              <div>
                <span className="badge neutral">excluded</span>
                <span>Any explicit contradiction in tenant, version, environment, revision, or known non-use—even if other fields are missing.</span>
              </div>
              <div>
                <span className="badge warn">verify</span>
                <span>No contradiction, but usage, trace, or scope field is missing/unknown—flag for human check.</span>
              </div>
              <div>
                <span className="badge good">affected</span>
                <span>Confirmed use of the superseded revision inside the exact corrected scope.</span>
              </div>
            </div>
          </article>
        </div>
      </section>

      <section className="panel padded" aria-labelledby="bench-heading">
        <div className="eyebrow">03 / MEASURED EVIDENCE (96-CASE PARAPHRASE BENCHMARK)</div>
        <h2 id="bench-heading">Why Meko + FixRecall’s gate belong together</h2>
        <p className="muted" style={{ marginBottom: 16 }}>
          Verified against live Meko on 48 unseen natural-language paraphrases, 12 distractors, 12 missing-context queries, 12 cold starts, and 12 cross-tenant controls (<code>RESEARCH.md §8</code>).
        </p>
        <div className="bench-list">
          {BENCHMARK_ARMS.map((arm) => (
            <div key={arm.name} className={`bench-row ${arm.highlight ? 'highlight' : ''}`}>
              <div className="bench-meta">
                <strong>{arm.name}</strong>
                <span>
                  Paraphrase recall: <strong>{arm.recall.toFixed(2)}%</strong> ({arm.hits}) · Raw wrong auto:{' '}
                  <strong>{arm.wrongRaw}</strong> · Cross-tenant leaks: <strong>{arm.leaks}</strong>
                </span>
              </div>
              <div className="bar-track tall">
                <div
                  className={`bar-fill ${arm.highlight ? 'good' : 'neutral'}`}
                  style={{ width: `${Math.max(arm.recall, 2)}%` }}
                />
              </div>
              <small className="muted">{arm.note}</small>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
