"""Stress test on a fixed score grid. Synthetic scenarios, never production estimates."""

import json
from backend.safety import TimedObservation, conformal_risk, drift_calibration
from random import Random


def scenario(change, delay):
    rng = Random(141)
    rows = []
    for t in range(600):
        score = rng.choice([0.50, 0.70, 0.85, 0.90, 0.95, 0.99])
        error = 1 - score
        if t >= change:
            error = min(1, error + 0.40)
        rows.append(TimedObservation(score, int(rng.random() < error), t))
    observed = rows[: 400 - delay]
    grid = [0.50, 0.70, 0.85, 0.90, 0.95, 0.99]
    fits = {
        "uniform": conformal_risk(observed, grid, 0.05),
        "recent": drift_calibration(observed, grid, 0.05, now=400, half_life=30),
    }
    report = {}
    for name, fit in fits.items():
        selected = [x.loss for x in rows[400:] if fit.accepts(x.score)]
        report[name] = dict(
            threshold=fit.threshold,
            n=200,
            auto=len(selected),
            wrong=sum(selected),
            conditional=sum(selected) / len(selected) if selected else None,
            marginal=sum(selected) / 200,
        )
    return report


def experiment():
    return {
        name: scenario(change, delay)
        for name, change, delay in [
            ("steady", 600, 0),
            ("visible_shift", 370, 0),
            ("unobserved_shift", 400, 0),
            ("label_delay", 370, 30),
        ]
    }


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
