"""Controlled synthetic replay. No language model or paid services."""

import json, sqlite3, time, random, statistics as stats, math, sys
from pathlib import Path
from difflib import SequenceMatcher

families = """CSV export timeout|split by month|queue a background export
Invoice webhook duplicates|deduplicate by invoice|deduplicate by event ID
Calendar sync stalled|refresh calendar|renew sync cursor
Workspace invite expired|resend invitation|generate a workspace link
Dashboard totals delayed|refresh totals|rebuild summary
Report timezone mismatch|set account timezone|set report timezone
Search results incomplete|refresh index|switch to full search
Archive import frozen|split archive|start batch import
Attachment preview blank|refresh preview|regenerate thumbnail
Email digest missing|reset digest|select delivery window
Project filter disappears|save view|pin project filter
Chart labels truncated|resize panel|wrap axis labels""".splitlines()


def fixture():
    cases, gold, events = [], {}, {}
    for k, spec in enumerate(families):
        symptom, old, new = spec.split("|")
        for j, suffix in enumerate(
            [
                "on our workspace",
                "again today",
                "on large accounts",
                "after refresh",
                "since Friday",
                "after upgrade",
                "on a new account",
                "on this project",
                "for my team",
                "again today",
            ]
        ):
            n = j * 12 + k
            cases.append(
                dict(
                    id=n,
                    tenant="Birch" if j == 9 else "Aster",
                    symptom=symptom + " " + suffix,
                    version=None if j == 7 else ("v2" if j >= 3 else "v1"),
                    env=None if j == 8 else ("local" if j in (2, 4, 6) else "cloud"),
                )
            )
            gold[n] = (
                "review"
                if j in (0, 9)
                else "ask"
                if j in (7, 8)
                else new
                if j == 5
                else old
            )
            if j in (0, 4):
                events[n] = dict(topic=symptom, default=old, cloud2=new if j else old)
    return sorted(cases, key=lambda x: x["id"]), gold, events


class Packs:
    def __init__(self):
        import transport

        self.api = transport
        self.service = self.session()["conversation_id"]
        self.packs = {}
        self.index = {}

    def session(self, tenant=None):
        args = dict(
            agent_id="fixrecall",
            session_id=str(time.time_ns()),
            title="Synthetic replay",
        )
        if tenant:
            if tenant not in self.packs:
                self.packs[tenant] = self.api.mcp_call(
                    "datapack_create",
                    dict(
                        name="fr-" + str(time.time_ns()), conversation_id=self.service
                    ),
                )["datapack_id"]
            args["datapack_id"] = self.packs[tenant]
        cid = self.api.mcp_call("conversation_create", args)["id"]
        return dict(
            agent_id=args["agent_id"],
            conversation_id=cid,
            **({"datapack_id": args["datapack_id"]} if tenant else {}),
        )

    def publish(self, t, r):
        p = self.session(t)
        for mid, (owner, rule) in list(self.index.items()):
            if owner == t and rule["topic"] == r["topic"]:
                status, _ = self.api.rest_call(
                    "DELETE", f"/promoted-memories/{mid}?datapack_id={p['datapack_id']}"
                )
                if status != 200:
                    raise RuntimeError("revoke failed")
                del self.index[mid]
        mid = self.api.mcp_call(
            "memory_add",
            dict(**p, text=r["topic"] + " " + json.dumps(r), metadata=json.dumps(r)),
        )["results"][0]["id"]
        res = self.api.mcp_call("memory_promote", dict(**p, memory_ids=[mid]))
        if mid not in res["inserted_ids"] + res["updated_ids"]:
            raise RuntimeError("promotion failed")
        self.index[mid] = (t, r)

    def search(self, t, q):
        p = self.session(t)
        hits = self.api.mcp_call("context_search", dict(**p, query=q))["results"]
        items = hits.get("memory") or []
        items = items + [
            {"id": (h.get("metadata_filters") or {}).get("memory_id")}
            for h in hits.get("knowledge_base") or []
        ]
        if all(owner != t for owner, _ in self.index.values()) and (
            items
            or hits.get("knowledge_base")
            or (hits.get("conversation") or {}).get("hits")
        ):
            raise RuntimeError("control leak")
        for item in items:
            if item["id"] in self.index:
                owner, r = self.index[item["id"]]
                if owner != t:
                    raise RuntimeError("cross-tenant hit")
                if q.startswith(r["topic"]):
                    return r

    def close(self):
        for dp in self.packs.values():
            if (
                self.api.mcp_call(
                    "datapack_delete",
                    dict(datapack_id=dp, conversation_id=self.service),
                ).get("message")
                != "datapack deleted"
            ):
                raise RuntimeError("test pack cleanup failed")


def run(mode, cases, events):
    db = sqlite3.connect(":memory:")
    db.execute("create table rules(owner,topic,body,primary key(owner,topic))")
    packs = Packs() if mode == "meko" else None
    history = {}
    rows = []
    try:
        for c in cases:
            start = time.perf_counter_ns()
            t, q, i = c["tenant"], c["symptom"], c["id"]
            r = None
            if packs:
                r = packs.search(t, q)
            elif mode == "sql":
                hit = db.execute(
                    "select body from rules where owner=? and instr(?,topic)=1", (t, q)
                ).fetchone()
                if hit:
                    r = json.loads(hit[0])
            elif mode == "nearest":
                h = history.get(t, [])
                if h:
                    candidate = max(
                        h, key=lambda x: SequenceMatcher(None, q, x["topic"]).ratio()
                    )
                    if q.startswith(candidate["topic"]):
                        r = candidate
            action = "review"
            if not c["version"] or not c["env"]:
                action = "ask"
            elif r:
                action = r[
                    "cloud2"
                    if (c["version"], c["env"]) == ("v2", "cloud")
                    else "default"
                ]
            rows.append(
                dict(
                    id=i,
                    action=action,
                    ms=round((time.perf_counter_ns() - start) / 1e6, 5),
                )
            )
            if i in events:
                rule = events[i]
                if packs:
                    packs.publish(t, rule)
                if mode == "sql":
                    db.execute(
                        "insert or replace into rules values(?,?,?)",
                        (t, rule["topic"], json.dumps(rule)),
                    )
                if mode == "nearest":
                    history.setdefault(t, []).append(rule)
    finally:
        if packs:
            packs.close()
        db.close()
    return rows


def summarize(rows, gold):
    correct = [int(x["action"] == gold[x["id"]]) for x in rows]
    auto = [x for x in rows if x["action"] not in ("ask", "review")]
    ms = sorted(x["ms"] for x in rows)
    rng = random.Random(7)
    means = [stats.mean(correct[i::12]) for i in range(12)]
    boot = sorted(stats.mean(rng.choices(means, k=12)) for _ in range(2000))
    return dict(
        n=len(rows),
        correct=sum(correct),
        automatic=len(auto),
        wrong_auto=sum(x["action"] != gold[x["id"]] for x in auto),
        decision_ci=[boot[49], boot[1949]],
        median_ms=stats.median(ms),
        p95_ms=ms[math.ceil(0.95 * len(ms)) - 1],
    )


if __name__ == "__main__":
    cases, gold, events = fixture()
    for mode in sys.argv[1:] or ["docs", "nearest", "sql", "meko"]:
        rows = [x for _ in range(3) for x in run(mode, cases, events)]
        summary = summarize(rows, gold)
        Path("evidence", mode + ".json").write_text(
            json.dumps(dict(summary=summary, rows=rows), indent=2) + "\n"
        )
        print(mode, summary, flush=True)
