"""Run with separate baseline environment from the repository root."""

from pathlib import Path
import os, runpy, json, contextlib, io
from backend.safety import conformal_risk, Observation

root = Path.cwd()
os.chdir(root / "baseline")
with contextlib.redirect_stdout(io.StringIO()):
    b = runpy.run_path("bench.py")
rows = [
    Observation(float(margin), int(err))
    for margin, err in zip(b["vm"], b["ve"], strict=True)
]
result = []
for alpha in [0.01, 0.025, 0.05, 0.1]:
    fit = conformal_risk(rows, [i / 1000 for i in range(1001)], alpha)
    accepted = [
        int(e) for m, e in zip(b["m"], b["e"], strict=True) if fit.accepts(float(m))
    ]
    result.append(
        dict(
            target=alpha,
            threshold=fit.threshold,
            criterion=fit.risk,
            total=len(b["e"]),
            automatic=len(accepted),
            wrong=sum(accepted),
            marginal=sum(accepted) / len(b["e"]),
            conditional=sum(accepted) / len(accepted) if accepted else None,
        )
    )
print(json.dumps(result, indent=2))
