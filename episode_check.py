"""Run an independent, synthetic, time-ordered candidate discovery check."""

from pathlib import Path
import json
from collections import Counter


def read(name):
    return [
        json.loads(line)
        for line in Path("scenarios", name + ".jsonl").read_text().splitlines()
    ]


def play(queries, events, packs):
    history = set()
    decisions = {}
    for x in sorted(queries + events, key=lambda row: row["at"]):
        t = x["tenant"]
        if "source" in x:
            packs.publish(
                t,
                dict(
                    topic=x["product"],
                    version=x["version"],
                    deployment=x["deployment"],
                    answer=x["answer"],
                ),
            )
            continue
        key = (t, x["product"])
        # Query text deliberately has no family key, episode number or prior label.
        hit = packs.search(t, x["product"] + " " + x["message"])
        if not x["version"] or not x["deployment"]:
            action = "clarify"
        elif hit and all(x[k] == hit[k] for k in ("version", "deployment")):
            action = "candidate"
        elif key not in history:
            action = "investigate"
        elif x["version"] == "v2":
            action = "investigate_release"
        else:
            action = "link"
        history.add(key)
        decisions[x["id"]] = action
    return decisions


if __name__ == "__main__":
    from replay import Packs

    packs = Packs()
    try:
        decisions = play(read("queries"), read("approvals"), packs)
    finally:
        packs.close()
    gold = read("scoring")
    mistakes = [row["id"] for row in gold if decisions[row["id"]] != row["expected"]]
    receipt = dict(
        counts=Counter(decisions.values()), mismatches=mistakes, decisions=decisions
    )
    print(receipt["counts"], len(mistakes))
    Path("evidence/episodes.json").write_text(json.dumps(receipt, indent=2) + "\n")
