"""Natural-language paraphrase & selective-correction benchmark.

Compares exact SQL, SQLite FTS5 keyword search, character similarity, and live
Meko semantic Datapack retrieval on unseen customer paraphrases, post-correction
cloud v2 vs on-prem v1 routing, missing-context deferral, out-of-scope
distractors, and cross-tenant isolation.
"""

from __future__ import annotations

import json
import math
import random
import re
import sqlite3
import statistics as stats
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

# Each family: (canonical_topic, canonical_description, old_fix, new_cloud_v2_fix, [5 paraphrases], distractor)
FAMILIES = [
    (
        "CSV export timeout",
        "Large table downloads stall or time out with gateway errors during file generation.",
        "split by month",
        "queue a background export",
        [
            "Downloading our spreadsheet table hangs for a minute and throws a 504 gateway error",
            "Pulling the full ledger file into Excel always aborts halfway with a server wait failure",
            "Extracting all billing rows as a flat file keeps timing out on our browser",
            "Generating a downloadable comma-separated sheet never finishes after upgrading",
            "Saving the complete table dump to disk stalls out before the download starts",
        ],
        "How do we configure Okta SAML single sign-on certificates for new employees?",
    ),
    (
        "Invoice webhook duplicates",
        "Billing callback endpoints receive repeated HTTP POST charge notifications for one payment.",
        "deduplicate by invoice",
        "deduplicate by event ID",
        [
            "Our billing endpoint keeps receiving the same payment callback twice in a row",
            "Accounting alerts are firing multiple identical HTTP POST notifications per charge",
            "We see repeated receipt callbacks hitting our listener for a single customer charge",
            "After the recent release, our payment listener gets double-notified for one bill",
            "Repeated automated charge notifications are creating twin entries in our ledger",
        ],
        "Can we change our annual subscription seat count from 50 to 75 licenses?",
    ),
    (
        "Calendar sync stalled",
        "External meeting updates and shared appointment feeds stop mirroring into the team schedule.",
        "refresh calendar",
        "renew sync cursor",
        [
            "New meetings added in Google Workspace stopped showing up on our team schedule",
            "Our shared appointment feed froze yesterday and no longer pulls updated bookings",
            "Events created on external schedules are stuck and never appear in the planner",
            "Since moving to the latest cloud build, external meeting updates stopped flowing in",
            "Booked client calls are not mirroring into our internal timeline anymore",
        ],
        "Where do we upload a custom company logo for the dark-mode header?",
    ),
    (
        "Workspace invite expired",
        "Onboarding email activation links fail because the team join token is no longer valid.",
        "resend invitation",
        "generate a workspace link",
        [
            "A new hire clicked their onboarding email button and got a token no-longer-valid notice",
            "Our teammate waited three days to join and now their signup activation link fails",
            "The welcome email link for a newly added member says the access pass timed out",
            "Onboarding links sent to contractors are saying the join pass is invalid after upgrade",
            "A colleague tried accepting their team seat but the emailed join URL is dead",
        ],
        "Does your enterprise tier include SOC 2 Type II compliance documentation?",
    ),
    (
        "Dashboard totals delayed",
        "Executive overview KPI counters and summary metric cards lag behind recent transactions.",
        "refresh totals",
        "rebuild summary",
        [
            "The headline KPI numbers on our executive overview are still showing yesterday's figures",
            "Aggregate revenue counters on the main landing screen lag hours behind live orders",
            "Top-level metric cards on our home overview refuse to reflect recent transactions",
            "After the cloud update, our overview rollups stay stale even when raw rows update",
            "Summary KPI tiles on the status board are frozen on outdated counts",
        ],
        "How do we enable hardware security keys for two-factor authentication?",
    ),
    (
        "Report timezone mismatch",
        "Scheduled analytics summaries and audit timestamps display UTC hours instead of local office time.",
        "set account timezone",
        "set report timezone",
        [
            "Our weekly PDF analytics stamp every row in UTC instead of Pacific local hours",
            "Scheduled summary tables shift our daily cutoff by seven hours from local midnight",
            "Exported performance summaries group sales under the wrong calendar day due to offset",
            "Since the cloud upgrade, printed analytics show Greenwich hours rather than Tokyo time",
            "Monthly audit sheets display timestamps five hours ahead of our office clock",
        ],
        "What is the maximum file size allowed for custom font uploads?",
    ),
    (
        "Search results incomplete",
        "Global lookup finder omits archived records and matching customer cases from older quarters.",
        "refresh index",
        "switch to full search",
        [
            "Typing a known customer ticket phrase in the top bar misses half of the matching records",
            "Looking up older conversations in the finder returns only a fraction of existing items",
            "Our global lookup box fails to surface several archived entries that definitely exist",
            "After moving to cloud v2, the quick finder omits matching cases from last quarter",
            "Querying the knowledge finder leaves out valid documents we can still open directly",
        ],
        "Can we restrict API keys to specific corporate IPv4 CIDR ranges?",
    ),
    (
        "Archive import frozen",
        "Uploading a compressed historical backup or migration bundle hangs during unpacking.",
        "split archive",
        "start batch import",
        [
            "Uploading our zipped historical backup gets stuck at 12 percent with zero progress",
            "Bulk ingestion of our legacy data bundle hangs indefinitely during unpacking",
            "Restoring a large compressed migration package stops moving halfway through upload",
            "Since upgrading, loading a zipped account snapshot freezes on the progress spinner",
            "Feeding a compressed history bundle into the importer stalls without any error",
        ],
        "How do we transfer organization ownership to another administrator?",
    ),
    (
        "Attachment preview blank",
        "Inline document and image viewers render an empty canvas for uploaded PDFs or screenshots.",
        "refresh preview",
        "regenerate thumbnail",
        [
            "Clicking an uploaded PDF or PNG inside a thread opens an empty white viewer box",
            "Inline document rendering shows nothing at all even though downloading the file works",
            "Embedded image files display as solid empty rectangles in the ticket viewer",
            "After the cloud release, inline file viewers render a completely bare canvas",
            "Opening attached screenshots in-browser yields an empty frame with no graphics",
        ],
        "Is there a webhook event triggered when an admin deletes an API token?",
    ),
    (
        "Email digest missing",
        "Scheduled morning summary newsletters and daily recap mailouts fail to arrive in team inboxes.",
        "reset digest",
        "select delivery window",
        [
            "Our morning rollup newsletter stopped arriving in managers' inboxes this week",
            "Subscribed team leads no longer receive their daily activity summary mail",
            "The scheduled overnight recap message never landed in anyone's mailbox today",
            "Following the cloud v2 rollout, daily summary mailouts stopped being delivered",
            "Automated morning briefing emails vanished from our team inbox without bounces",
        ],
        "How can we export audit logs directly into Amazon S3 buckets?",
    ),
    (
        "Project filter disappears",
        "Selected board facet and initiative dropdown filters reset to unfiltered after page reloads.",
        "save view",
        "pin project filter",
        [
            "Whenever I reload the board, my selected department facet resets back to show all items",
            "Switching tabs wipes out the active initiative selector I just applied to the list",
            "Narrowing the queue by client resets itself to unfiltered after a page refresh",
            "In the new cloud build, the chosen initiative dropdown vanishes on every navigation",
            "My chosen workstream slice clears itself automatically whenever I return to the board",
        ],
        "Do you support SCIM provisioning for automatic employee deprovisioning?",
    ),
    (
        "Chart labels truncated",
        "Horizontal graph legends and x-axis category headings clip mid-word with ellipses.",
        "resize panel",
        "wrap axis labels",
        [
            "Long category titles along the bottom of our bar graph get cut off with ellipses",
            "Horizontal graph legends clip the ends of our department names so they are unreadable",
            "The x-axis text beneath our trend plot slices off after ten characters",
            "After the cloud update, column headings on visual plots are chopped off mid-word",
            "Bottom caption names on our analytics graph get clipped before finishing",
        ],
        "Can we purchase an additional sandbox environment for staging tests?",
    ),
]


def build_fixture():
    """Return (cases, gold, events) with 96 unseen paraphrase, distractor, and control cases."""
    cases, gold, events = [], {}, {}
    for k, (topic, desc, old_fix, new_fix, paraphrases, distractor) in enumerate(FAMILIES):
        events[k] = dict(topic=topic, desc=desc, default=old_fix, cloud2=old_fix)
        events[2 * 12 + k] = dict(topic=topic, desc=desc, default=old_fix, cloud2=new_fix)

        specs = [
            ("Aster", paraphrases[0], "v1", "cloud", "review"),  # cold before first approval
            ("Aster", paraphrases[1], "v1", "local", old_fix),
            ("Aster", paraphrases[2], "v2", "local", old_fix),
            ("Aster", paraphrases[3], "v2", "cloud", new_fix),
            ("Aster", paraphrases[4], "v2", "local", old_fix),
            ("Aster", paraphrases[0], None, "cloud", "ask"),
            ("Aster", distractor, "v2", "cloud", "review"),
            ("Birch", paraphrases[3], "v2", "cloud", "review"),
        ]
        for j, (tenant, symptom, version, env, expected) in enumerate(specs):
            cid = j * 12 + k
            cases.append(
                dict(
                    id=cid,
                    family=k,
                    kind=(
                        "cold"
                        if j == 0
                        else "repeat"
                        if j in (1, 2)
                        else "post_correction_cloud_v2"
                        if j == 3
                        else "post_correction_local_v2"
                        if j == 4
                        else "missing_context"
                        if j == 5
                        else "distractor"
                        if j == 6
                        else "cross_tenant"
                    ),
                    tenant=tenant,
                    symptom=symptom,
                    version=version,
                    env=env,
                )
            )
            gold[cid] = expected
    return sorted(cases, key=lambda x: x["id"]), gold, events


def _fts_query(text: str) -> str:
    tokens = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 3]
    stop = {
        "the", "and", "for", "our", "with", "that", "this", "from", "are",
        "not", "but", "after", "when", "into", "all", "can", "how", "does",
        "new", "still", "every", "never", "your", "their", "they", "have",
    }
    kept = [t for t in tokens if t not in stop]
    return " OR ".join(dict.fromkeys(kept[:12]))


class MekoPacks:
    """Live Meko per-tenant Datapack client with score threshold and revocation."""

    def __init__(self, min_score: float = 0.42):
        import transport

        self.api = transport
        self.min_score = min_score
        self.service = self.session()["conversation_id"]
        self.packs: dict[str, str] = {}
        self.index: dict[str, tuple[str, dict]] = {}
        self.cross_tenant_leaks = 0

    def session(self, tenant: str | None = None) -> dict:
        args: dict[str, str] = dict(
            agent_id="fixrecall-paraphrase",
            session_id=str(time.time_ns()),
            title="Paraphrase benchmark",
        )
        if tenant:
            if tenant not in self.packs:
                self.packs[tenant] = self.api.mcp_call(
                    "datapack_create",
                    dict(
                        name="frp-" + str(time.time_ns()),
                        conversation_id=self.service,
                    ),
                )["datapack_id"]
            args["datapack_id"] = self.packs[tenant]
        cid = self.api.mcp_call("conversation_create", args)["id"]
        out = dict(agent_id=args["agent_id"], conversation_id=cid)
        if tenant:
            out["datapack_id"] = args["datapack_id"]
        return out

    def publish(self, tenant: str, rule: dict) -> None:
        p = self.session(tenant)
        for mid, (owner, existing) in list(self.index.items()):
            if owner == tenant and existing["topic"] == rule["topic"]:
                status, _ = self.api.rest_call(
                    "DELETE",
                    f"/promoted-memories/{mid}?datapack_id={p['datapack_id']}",
                )
                if status != 200:
                    raise RuntimeError(f"revoke failed: HTTP {status}")
                del self.index[mid]
        text = (
            f"Approved support resolution for {rule['topic']}. "
            f"{rule['desc']} "
            f"Default fix: {rule['default']}. "
            f"Cloud v2 fix: {rule['cloud2']}."
        )
        mid = self.api.mcp_call(
            "memory_add",
            dict(**p, text=text, metadata=json.dumps(rule)),
        )["results"][0]["id"]
        res = self.api.mcp_call("memory_promote", dict(**p, memory_ids=[mid]))
        if mid not in res.get("inserted_ids", []) + res.get("updated_ids", []):
            raise RuntimeError("promotion failed")
        self.index[mid] = (tenant, rule)

    def search(self, tenant: str, query: str) -> tuple[dict | None, float]:
        p = self.session(tenant)
        hits = self.api.mcp_call("context_search", dict(**p, query=query))["results"]
        # Promoted knowledge_base hits are already threshold-filtered by Meko (score is None).
        candidates: list[tuple[float, str, bool]] = []
        for item in hits.get("knowledge_base") or []:
            mid = (item.get("metadata_filters") or {}).get("memory_id")
            raw_score = item.get("score")
            if mid:
                candidates.append((float(raw_score) if raw_score is not None else 1.0, mid, raw_score is None))
        for item in hits.get("memory") or []:
            mid = item.get("id")
            raw_score = item.get("score")
            if mid:
                candidates.append((float(raw_score or 0.0), mid, False))

        if all(owner != tenant for owner, _ in self.index.values()) and candidates:
            self.cross_tenant_leaks += 1
            raise RuntimeError("cross-tenant leak detected")

        candidates.sort(key=lambda x: x[0], reverse=True)
        for score, mid, is_kb_filtered in candidates:
            if mid in self.index:
                owner, rule = self.index[mid]
                if owner != tenant:
                    self.cross_tenant_leaks += 1
                    raise RuntimeError("cross-tenant hit")
                if is_kb_filtered or score >= self.min_score:
                    return rule, score
                return None, score
        return None, 0.0

    def close(self) -> None:
        for dp in self.packs.values():
            res = self.api.mcp_call(
                "datapack_delete",
                dict(datapack_id=dp, conversation_id=self.service),
            )
            if res.get("message") != "datapack deleted":
                raise RuntimeError(f"cleanup failed: {res}")


def run_arm(mode: str, cases: list[dict], events: dict[int, dict]) -> list[dict]:
    db = sqlite3.connect(":memory:")
    db.execute("create table rules(owner text, topic text, body text, primary key(owner, topic))")
    db.execute("create virtual table rules_fts using fts5(owner, topic, content)")
    packs = MekoPacks(min_score=0.42) if mode == "meko_semantic" else None
    history: dict[str, list[dict]] = {}
    rows = []
    try:
        for c in cases:
            start = time.perf_counter_ns()
            t, q, cid = c["tenant"], c["symptom"], c["id"]
            matched = None
            top_score = 0.0

            if mode == "meko_semantic" and packs is not None:
                matched, top_score = packs.search(t, q)
            elif mode == "sql_exact":
                hit = db.execute(
                    "select body from rules where owner=? and instr(lower(?), lower(topic)) > 0",
                    (t, q),
                ).fetchone()
                if hit:
                    matched = json.loads(hit[0])
                    top_score = 1.0
            elif mode == "sql_fts":
                fq = _fts_query(q)
                if fq:
                    hit = db.execute(
                        """
                        select r.body, bm25(rules_fts) as rank
                        from rules_fts f
                        join rules r on r.owner = f.owner and r.topic = f.topic
                        where f.owner = ? and rules_fts match ?
                        order by rank asc
                        limit 1
                        """,
                        (t, fq),
                    ).fetchone()
                    if hit:
                        matched = json.loads(hit[0])
                        top_score = round(-float(hit[1]), 4)
            elif mode == "nearest_char":
                h = history.get(t, [])
                if h:
                    best = max(
                        h,
                        key=lambda x: SequenceMatcher(
                            None, q.lower(), x["topic"].lower()
                        ).ratio(),
                    )
                    ratio = SequenceMatcher(
                        None, q.lower(), best["topic"].lower()
                    ).ratio()
                    top_score = round(ratio, 4)
                    if ratio >= 0.45:
                        matched = best

            action = "review"
            if not c["version"] or not c["env"]:
                action = "ask"
            elif matched:
                action = matched[
                    "cloud2"
                    if (c["version"], c["env"]) == ("v2", "cloud")
                    else "default"
                ]

            rows.append(
                dict(
                    id=cid,
                    family=c["family"],
                    kind=c["kind"],
                    action=action,
                    score=round(top_score, 4),
                    ms=round((time.perf_counter_ns() - start) / 1e6, 4),
                )
            )

            if cid in events:
                rule = events[cid]
                if packs is not None:
                    packs.publish(t, rule)
                if mode in ("sql_exact", "sql_fts"):
                    db.execute(
                        "insert or replace into rules values(?,?,?)",
                        (t, rule["topic"], json.dumps(rule)),
                    )
                    db.execute(
                        "delete from rules_fts where owner=? and topic=?",
                        (t, rule["topic"]),
                    )
                    db.execute(
                        "insert into rules_fts values(?,?,?)",
                        (
                            t,
                            rule["topic"],
                            f"{rule['topic']} {rule['desc']} {rule['default']} {rule['cloud2']}",
                        ),
                    )
                if mode == "nearest_char":
                    history[t] = [
                        x for x in history.get(t, []) if x["topic"] != rule["topic"]
                    ] + [rule]
    finally:
        if packs is not None:
            packs.close()
        db.close()
    return rows


def summarize(rows: list[dict], gold: dict[int, str]) -> dict:
    correct = [int(r["action"] == gold[r["id"]]) for r in rows]
    auto = [r for r in rows if r["action"] not in ("ask", "review")]
    wrong_auto = [r for r in auto if r["action"] != gold[r["id"]]]
    paraphrase_auto_expected = [
        r for r in rows if gold[r["id"]] not in ("ask", "review")
    ]
    paraphrase_correct = [
        r for r in paraphrase_auto_expected if r["action"] == gold[r["id"]]
    ]
    distractors = [r for r in rows if r["kind"] == "distractor"]
    distractor_fp = [r for r in distractors if r["action"] != "review"]
    cross_tenant = [r for r in rows if r["kind"] == "cross_tenant"]
    cross_tenant_fp = [r for r in cross_tenant if r["action"] != "review"]

    ms = sorted(r["ms"] for r in rows)
    rng = random.Random(42)
    fam_means = [
        stats.mean(int(r["action"] == gold[r["id"]]) for r in rows if r["family"] == f)
        for f in range(12)
    ]
    boot = sorted(stats.mean(rng.choices(fam_means, k=12)) for _ in range(2000))
    return dict(
        n=len(rows),
        correct=sum(correct),
        accuracy=round(sum(correct) / len(rows), 4),
        decision_ci_95=[round(boot[49], 4), round(boot[1949], 4)],
        paraphrase_recall=round(
            len(paraphrase_correct) / len(paraphrase_auto_expected), 4
        ),
        paraphrase_hits=f"{len(paraphrase_correct)}/{len(paraphrase_auto_expected)}",
        automatic=len(auto),
        wrong_automatic=len(wrong_auto),
        distractor_false_positives=len(distractor_fp),
        cross_tenant_leaks=len(cross_tenant_fp),
        median_ms=round(stats.median(ms), 3),
        p95_ms=round(ms[math.ceil(0.95 * len(ms)) - 1], 3),
    )


def main() -> None:
    cases, gold, events = build_fixture()
    modes = sys.argv[1:] or ["sql_exact", "sql_fts", "nearest_char", "meko_semantic"]
    results = {}
    for mode in modes:
        rows = run_arm(mode, cases, events)
        summary = summarize(rows, gold)
        results[mode] = dict(summary=summary, rows=rows)
        print(mode, json.dumps(summary), flush=True)

    out_path = Path("evidence", "paraphrase_benchmark.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
