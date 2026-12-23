"""Validación anidada. Aparta cada colección de la selección de alfa y balance."""
import json

import numpy as np

from prepare_v2 import save_csv
from train_v2 import combined, prediction, predictions, report
from train_v3 import (THRESHOLD, V2_GROUPS, V3, gram, labels, macro_source,
                      read_features, route, select)


def evaluate():
    rows, blocks = read_features()
    y, bands, sources = labels(rows)
    dev = np.array([r["split"] == "development" for r in rows])
    test = [r for r in rows if r["split"] == "test"]
    mobile = gram(combined(blocks, V2_GROUPS))
    cls = gram(blocks["cls"])
    outputs = np.full((3, len(y)*2), np.nan)
    choices = {}
    for i, held in enumerate(np.unique(sources)):
        train = dev & (sources != held)
        target = ~dev & (sources == held)
        tr = train.repeat(2)
        # Se elige con los tres orígenes restantes. Cada ajuste interno usa dos.
        best = select(cls[np.ix_(tr, tr)], y[train], bands[train], sources[train],
                      V3 / f"nested_validation_{i}.csv")
        choices[str(held)] = dict(grid=f"nested_validation_{i}.csv", **best)
        outputs[:, target.repeat(2)] = route(mobile, cls, y, bands, train, target,
                                             (best["alpha"], best["power"]))
        print(held, best["alpha"], best["power"], flush=True)
    result = dict(choices=choices)
    v2, v3, distances = outputs[:, (~dev).repeat(2)]
    if not np.isfinite([v2, v3, distances]).all():
        raise ValueError("Evaluación incompleta.")
    result["transfer_photos"] = int(np.sum(distances > THRESHOLD))
    details = []
    for name, pred in (("v2", prediction(v2)), ("v3", prediction(v3))):
        result[name] = report(test, pred)
        result[name]["2_fotos"]["macro_source_pct"] = macro_source(pred, y[~dev], sources[~dev])
        details.extend(dict(version=name, **p) for p in predictions(test, pred))
        print(name, result[name]["2_fotos"]["overall"])
    save_csv(V3 / "nested_predictions.csv", details)
    (V3 / "nested_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    evaluate()
