# FixRecall | Research evidence and limits
22 December 2026 · Local release candidate · Decision support only

**Decision.** Keep a human in the loop. The evidence supports scoped revision control, exact-source checks and conservative review under simulated missingness. It does not establish customer safety, business savings or superior accuracy over an equally informed database.

## 1. What each source supports

| Primary research | Engineering consequence | Implementation and falsification |
|---|---|---|
| Franc, Průša & Voráček, [Optimal Strategies for Reject Option Classifiers](https://www.jmlr.org/papers/v24/21-0048.html), JMLR 2023 | Compare the expected cost of an answer with that of review. Count review as work. | The API uses expected_loss_gate after provenance and scope checks. With error cost 5 and perfect review costing 1, p=0.80 passes at equality, 0.79 fails. No external probability means review. |
| Angelopoulos et al., [Conformal Risk Control](https://arxiv.org/html/2208.02814v4), ICLR 2024 (linked arXiv revision v4, 2025) | Calibrate a fixed grid against bounded monotone loss. The target averages over all cases, including abstentions. | Offline conformal_risk and banking_risk.py. The API does not infer calibrated probabilities from margins. |
| Barber et al., [Conformal prediction beyond exchangeability](https://doi.org/10.1214/23-AOS2276), Annals of Statistics 2023 | A version change can break exchangeability. Weighting does not remove the need to quantify the shift. | drift_calibration uses exponential weights and a minimum effective sample count. It is an experimental heuristic. A recent error with little effective support triggers abstention in test_safety.py. Uniformly aging all records leaves these relative weights unchanged. |
| Zaffran et al., [Conformal Prediction with Missing Values](https://proceedings.mlr.press/v202/zaffran23a.html), ICML 2023 | Aggregate coverage can conceal failures on specific missingness patterns. | audit_exposure performs deterministic compatibility checks. No imputation or conformal prediction interval is implemented. See the masking experiment below. |
| Quach et al., [Conformal Language Modeling](https://arxiv.org/abs/2306.10193), ICLR 2024 | Their method calibrates sampling and rejection across candidate sets. | FixRecall checks exact text and revision against an active source. It rejects edited or conflicting answers. It does not implement calibrated LM sampling or verify the truth of approved content. |
| Wu et al., [LongMemEval](https://proceedings.iclr.cc/paper_files/paper/2025/hash/d813d324dbf0598bbdc9c8e79740ed01-Abstract-Conference.html), ICLR 2025 | Test updates, chronology, abstention and cross-session recall separately. | live_check.py replays a correction, a previously prepared draft, a missing trace and a compatible on-premises control. No LongMemEval score is claimed. |
| Wu et al., [COLLABMEM](https://aclanthology.org/2026.emnlp-main.1194/), EMNLP 2026 | Test who can see a fact, where it came from and which update has authority. | Per-tenant Datapacks plus SQL ownership and active-revision checks. Matching foreign queries and wrong-tenant credentials are tested. Intra-tenant reviewer identity is still trusted to the caller. |

The theoretical references have different publication types. Conference papers are not journal articles. The design borrows questions from the memory benchmarks without inheriting their results.

## 2. A measurable risk experiment

[Banking77, Casanueva et al.](https://aclanthology.org/2020.nlp4convai-1.5/) is a public banking-intent classification task. This proxy tests abstention under a score threshold. It contains no evidence about corrected SaaS solutions.

The original 10,003 training texts are filtered for normalized matches against test texts. Seven rows are removed. The stratified split with seed 42 gives 7,996 training and 2,000 calibration examples. Character TF-IDF features of length 3–5 are fitted on training inputs only. The classifier scores 77 normalized intent centroids. The top-two score gap is a ranking feature, not a probability. The official test partition has 3,080 questions. The overlap check uses test inputs and the test results have been inspected, so this is exploratory replication, not an untouched prospective holdout.

For each grid point t from 0 to 1 by 0.001, define loss as 1 only for an incorrect prediction with margin ≥ t. All other losses are 0. Choose the first threshold with (calibration mistakes accepted + 1)/(n + 1) ≤ target. If none qualifies, defer everything. The finite-sample argument assumes exchangeable loss curves, a fixed scoring procedure and monotone bounded losses. It concerns expected marginal loss across calibration and future examples. Neither exchangeability of future tickets nor a per-batch upper bound is established.

| Target | Margin | Answered | Wrong | Wrong / all 3,080 | Wrong / answered |
|---:|---:|---:|---:|---:|---:|
| 1% | .147 | 1,265 | 32 | 1.04% | 2.53% |
| 2.5% | .101 | 1,722 | 72 | 2.34% | 4.18% |
| 5% | .075 | 1,984 | 124 | 4.03% | 6.25% |
| 10% | .042 | 2,412 | 267 | 8.67% | 11.07% |

The 1% row exceeds its target in this sample. At 5%, 1,096 questions go to review. A second experiment selects a margin by minimizing validation cost at five units per mistake and one per referral. It also selects .101, with 1,358 reviews and 72 mistakes, total 1,718 units versus 3,080 for universal review. The shared .101 is a coincidence in this split. Costs are hypothetical. Never deploy these margins as SaaS probabilities.

Reproduce from the root in a separate Python 3.12 environment. Install baseline/requirements.txt. Run the commands below. The baseline downloads the two CSV files and verifies both hashes before scoring.

```bash
bash baseline/reproduce.sh
python baseline/model.py
OPENBLAS_NUM_THREADS=1 python banking_risk.py > banking-check.json
diff -u evidence/banking.json banking-check.json
```

## 3. Missing evidence and selective correction

In baseline/replay.py, 1,200 simulated records include 560 from the target organization and 73 known exposures. The simulation masks fields independently with fixed seeds. Review includes any record consistent with exposure. A strict rule needs positive evidence for every field.

| Mask probability per field | Strict rule missed | Conservative reviewed | Conservative false alarms | Conservative missed |
|---:|---:|---:|---:|---:|
| 0% | 0 | 73 | 0 | 0 |
| 10% | 16 | 95 | 22 | 0 |
| 30% | 45 | 146 | 73 | 0 |

At 30%, the extra 73 reviews are a real trade-off. The function-level test in test_release.py separately enumerates 16 underlying configurations × 32 visibility masks, including trace absence. Known contradictions exclude a record. Missing compatible fields require verification. Unknown ownership requires quarantine, checked separately by test_audit_quarantines_unknown_identity. Neither test covers wholly absent rows, forged traces, incorrect observed values or biased production logging. A zero count in these simulations cannot establish zero missed incidents in practice.

## 4. Memory replay and failure analysis

See evidence/*.json and replay.py. Twelve synthetic topics each have a cold start, four repeats, two post-change cases, two missing fields across separate cases, and one foreign control matched on symptom wording only (v2 versus v1). Decisions precede updates. Inputs contain no expected action. The scorer uses a separate mapping, but the generator is visible to developers. Three clean repeats per arm test repeatability. There are only 120 unique cases. This is a deterministic regression exercise.

| Arm | Correct actions / 360 | Automatic | Wrong automatic | Median / p95 decision time (ms) |
|---|---:|---:|---:|---:|
| No-source control, defer or clarify | 144 | 0 | 0 | .00040 / .00108 |
| Nearest approved topic, earliest tie | 324 | 216 | 36 | .918 / 1.786 |
| In-memory SQL, latest rule | 360 | 216 | 0 | .009 / .016 |
| Local Meko with active-ID registry | 360 | 216 | 0 | 206.765 / 288.363 |

A correct referral is a correct decision and earns no automatic resolution credit. SQL and Meko tied on actions. Meko includes session creation and local HTTP search. SQL runs in process. Neither includes update latency or a model. Engineering note ([debug receipt](evidence/initial-meko-debug.json)). The initial Meko implementation read only memory hits and produced 144 correct decisions with zero automatic answers. Reading promoted knowledge-base metadata fixed revision matching. A separate API integration failure required indexing the fix ID and version/environment scope. The live correction contract passed after both fixes. See [the separate live receipt](evidence/live.json).

The no-source arm implements no document retrieval. Nearest uses string similarity to approved topics, with an exact prefix check and a deliberate first-match tie rule. It is not a full nearest-ticket retrieval service. Each topic repeats the same template. Family bootstrap intervals in the receipts collapse because the families have identical outcomes. This gives no useful uncertainty estimate for production. No LLM tokens, staff time, audit speedup, model charges or end-to-end savings were measured. A regression failure must block automated reuse even if the average looks strong.

## 5. Evidence required before expanding automation

- Discard the separate story draft as a validation set. Its 120 tickets belong to 120 different tenants. It embeds future evidence and labels. The intake review also reported 10 schema failures. No draft record enters the scored replay.
- Freeze a new prospective set with independently written paraphrases, ambiguous neighbours and realistic documentation. Separate query inputs from sealed scorer labels. Lock model, budget, retrieval settings and scoring code before evaluation.
- Compare equally informed SQL and Meko using the same interface, with warm and cold starts, retry delays, failed calls and human review time included. Report paired family-level differences with uncertainty, conditional error among answers, coverage, critical stale replies and exposure recall.
- Validate probability estimates per release and tenant before enabling the cost gate autonomously. A missing estimate must defer. Test selective risk separately if the desired claim concerns answered tickets. [Selective Conformal Risk Control](https://arxiv.org/abs/2512.12844) is a research lead, not an implemented result.

## 6. What a delayed outcome can hide

Wang and Simeone, [Capacity-Constrained Delayed Feedback for Online Conformal Risk Control](https://arxiv.org/abs/2611.17059), November 2026 preprint, study the consequences of delayed or lost feedback in online calibration. This motivates a local stress test. FixRecall does not implement their online algorithm.

Run `python stress.py` and compare with [the saved stress test](evidence/stress.json). Seed 141 draws 600 synthetic scores from six discrete values. The baseline error probability is one minus the score. A deliberately severe release shock increases that probability by 40 percentage points. Fit once before case 401, targeting marginal risk 5%. Evaluate the same 200 subsequent draws for both methods. The recency half-life is 30 observations. There is no online adaptation during evaluation.

| Synthetic condition | Uniform wrong / answered | Recency weighted wrong / answered |
|---|---:|---:|
| No shift | 5 / 106 | 5 / 106 |
| 30 changed outcomes observed before evaluation | 41 / 106 | 10 / 37 |
| Shift begins at evaluation | 41 / 106 | 41 / 106 |
| Last 30 outcomes delayed, hiding the shift | 41 / 106 | 41 / 106 |

With visible change, weighting cuts mistakes by 31 while deferring 69 more cases. The 10 wrong answers represent 5% of all 200 cases but 27% of accepted answers. When the change is completely unseen, neither method adapts. This single constructed example is a counterexample to a universal safety claim. It is not an estimated production error rate.

Operational decision: keep explicit version checks and human approval. Treat unverified release changes as review-only. The current API requires external probability input and a matching approved revision. A separate release-level freshness monitor would still be needed to enforce a maximum label age automatically.

## 7. Independent execution on revised fictional episodes

[Set B](scenarios/README.md) uses 120 queries across 12 product families, 12 timed approval events and 24 tenants. One control per family matches both wording and version/deployment across tenants at different times. We adapted the revised draft to remove explicit episode and sequence fields, direct control hints and ambiguous approval scopes. The development team knows the generator design. The scenarios are separate from the latency benchmark.

Run `.venv/bin/python episode_check.py` against local Meko. The scorer reads the separate label file after the replay. The [receipt](evidence/episodes.json) records 48 repeat links, 24 investigations, 24 clarification requests, 12 release investigations and 12 candidate suggestions, with no mismatches against the scripted routing labels. Only the 12 candidate suggestions require a compatible retrieved approval. The other decisions primarily test deterministic routing rules. Product names are supplied and one topic represents each product. This is a scope and chronology test, not independent semantic accuracy.

## 8. Natural-language paraphrase & distractor benchmark

To test retrieval beyond exact topic-prefix matching, `paraphrase_benchmark.py` evaluates 96 cases across the same 12 SaaS issue families: 48 unseen natural-language paraphrases (pre- and post-correction across `cloud v2` and `local`), 12 cold starts, 12 missing-context queries (`ask`), 12 unrelated out-of-scope distractors (`review`), and 12 cross-tenant controls (`Birch`, `review`). Every arm indexes the exact same canonical topic, short description, default fix, and `cloud v2` fix. Run `.venv/bin/python paraphrase_benchmark.py` against local Meko to reproduce [the saved receipt](evidence/paraphrase_benchmark.json).

| Arm | Correct / 96 (95% family CI) | Paraphrase recall | Wrong automatic | Distractor FP | Cross-tenant leaks | Median / p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| Exact SQL substring (`sql_exact`) | 48 (0.5000–0.5000) | 0/48 (0.00%) | 0 | 0 | 0 | 0.007 / 0.028 |
| SQLite FTS5 keyword (`sql_fts`) | 89 (0.8750–0.9688) | 44/48 (91.67%) | 6 | 3 | 0 | 0.461 / 0.689 |
| Character similarity (`nearest_char`) | 48 (0.5000–0.5000) | 0/48 (0.00%) | 0 | 0 | 0 | 1.307 / 1.705 |
| Live Meko Datapack (`meko_semantic`) | 84 (0.8125–0.9375) | 45/48 (93.75%) | 12 | 6 | 0 | 237.241 / 398.033 |

**Key empirical finding.** Live Meko achieved the highest paraphrase recall (**45/48, 93.75%**) with **0 cross-tenant leaks** and clean REST revocation on `cloud v2` updates, whereas exact SQL and character similarity missed all 48 paraphrases. However, accepting raw Meko `knowledge_base` hits without an external calibrated abstention gate produced **12 wrong automatic answers (6 distractor false positives)** because Meko's `knowledge_base` entries return `score: null` rather than a calibrated probability; raw SQLite FTS5 also produced 6 wrong automatic answers (3 distractor false positives). This directly motivates FixRecall's architecture: use Meko for isolated cross-session memory and revision revocation, and require FixRecall's expected-loss abstention gate and confirmation revalidation before any reply is reused.

