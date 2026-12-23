"""Mide la corrección local de V4 usando referencias ajenas a la reserva."""
import json

import numpy as np

from calibrate_v4 import correction
from prepare_v2 import SEED, save_csv
from train_v2 import aggregate
from train_v4 import Cohort, V4


def main():
    data = Cohort()
    choices = json.loads((V4 / "test_metrics.json").read_text(encoding="utf-8"))["nested"]["selection"]
    sources = np.unique(data.sources[np.isfinite(data.girth)])
    trials, refs = [], []
    # Cada rancho simulado recibe solo el modelo ajustado sin su colección.
    for source in sources:
        train = data.dev & (data.sources != source)
        target = (data.sources == source) & np.isfinite(data.girth)
        cfg = choices[source]
        model = data.fit(train, cfg["penalty"], cfg["power"])
        weights = model.predict(data.features(target), girth_cm=data.girth[target].repeat(2))
        valid = train & np.isfinite(data.girth)
        offset = np.mean(np.log(data.y[valid]) - cfg["power"] * np.log(data.girth[valid]))
        tape = (np.exp(offset) * data.girth[target]**cfg["power"]).repeat(2)
        reference = data.dev[target]
        estimates = aggregate(weights, 2)
        y = data.y[target]
        uids = np.array([r["uid"] for r, yes in zip(data.rows, target) if yes])
        for seed in range(SEED, SEED+5):
            order = np.random.default_rng(seed).permutation(np.flatnonzero(reference))
            for n in (5, 10, 20, 30):
                cal = order[:n]
                adjustment = correction(y[cal], estimates[cal])
                pred = aggregate(np.clip(weights * np.exp(adjustment), 40., 1300.), 2)
                tape_adjustment = correction(y[cal], aggregate(tape, 2)[cal])
                control = aggregate(np.clip(tape * np.exp(tape_adjustment), 40., 1300.), 2)
                tape_diff = abs(control[~reference] - y[~reference])
                diff = abs(pred[~reference] - y[~reference])
                hits = np.sum(diff <= .1 * y[~reference] + 1e-9)
                trials.append(dict(dataset=source, seed=seed, size=n, n=len(diff), hits=int(hits),
                                   mae_kg=float(diff.mean()), factor=float(np.exp(adjustment)),
                                   tape_hits=int(np.sum(tape_diff <= .1 * y[~reference] + 1e-9)),
                                   tape_mae_kg=float(tape_diff.mean())))
                refs.extend(dict(dataset=source, seed=seed, size=n, uid=uid) for uid in uids[cal])
    save_csv(V4 / "calibration.csv", trials)
    save_csv(V4 / "references.csv", refs)
    result = {}
    for size in (5, 10, 20, 30):
        selected = [t for t in trials if t["size"] == size]
        total = sum(t["n"] for t in selected)
        rates = [100*sum(t["hits"] for t in selected if t["seed"] == seed) / (total/5)
                 for seed in range(SEED, SEED+5)]
        result[size] = dict(mean_pct=float(np.mean(rates)), min_pct=min(rates), max_pct=max(rates),
                            tape_mean_pct=100*sum(t["tape_hits"] for t in selected)/total,
                            tape_mae_kg=sum(t["tape_mae_kg"]*t["n"] for t in selected)/total,
                            mae_kg=sum(t["mae_kg"]*t["n"] for t in selected)/total)
    print(result)
    (V4 / "calibration.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
