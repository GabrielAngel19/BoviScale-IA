"""Compara V2 y V3 con los mismos animales reservados en tres escenarios."""
import argparse
import json
from pathlib import Path

import numpy as np

from evaluate_v2 import from_originals
from prepare_v2 import BASE, SEED, save_csv
from train_v2 import combined, fit_kernel, prediction, predictions, report
from train_v3 import (LOCAL_GROUPS, LOCAL_PARAMS, MODEL, THRESHOLD, V2_PARAMS, V2_GROUPS,
                      V3, compare_folds, digest, gram, labels, macro_source, read_features)
from vision import Encoder
from weight_lab import load_regressor, relative_distance


def evaluate(archive):
    development = json.loads((V3 / "development.json").read_text(encoding="utf-8"))
    if digest(MODEL / "regressor.npz") != development["sha256_regressor"]:
        raise ValueError("El modelo exportado cambió desde su entrenamiento.")
    selected = development["selected"]
    params = selected["alpha"], selected["power"]
    rows, blocks = read_features()
    y, bands, sources = labels(rows)
    dev = np.array([r["split"] == "development" for r in rows])
    test = [r for r in rows if r["split"] == "test"]
    mobile = combined(blocks, V2_GROUPS)
    sim = gram(mobile)
    runs = {}
    for name, directory in (("v2", BASE / "field-bandas-v2"), ("v3", MODEL)):
        runs[name] = Encoder.from_run(directory / "encoder.onnx"), load_regressor(directory)
    direct = from_originals(archive, Path("data/audit/cache"), test, runs)
    for name, (encoder, model) in runs.items():
        features = combined({k: blocks[k][(~dev).repeat(2)] for k in encoder.feature_groups}, encoder.feature_groups)
        np.testing.assert_allclose(model.predict(features), direct[name], rtol=1e-4)
    v2, v3, distances = compare_folds(sim, gram(blocks["cls"]), y, bands, dev, sources, ~dev, params)
    known_dist = relative_distance(sim[np.ix_((~dev).repeat(2), dev.repeat(2))], runs["v3"][1].transfer.scales)
    summary = {}
    for name, outputs, distance in (("known", direct, known_dist), ("source_out", dict(v2=v2, v3=v3), distances)):
        summary[name] = {}
        details = []
        for version, pred in outputs.items():
            result = report(test, pred)
            result["2_fotos"]["macro_source_pct"] = macro_source(pred, y[~dev], sources[~dev])
            summary[name][version] = result
            print(name, version, result["2_fotos"]["overall"], flush=True)
            details.extend(dict(version=version, **p) for p in predictions(test, pred))
        save_csv(V3 / (name + "_predictions.csv"), details)
        summary[name]["transfer_photos"] = int((distance > THRESHOLD).sum())
    local_kernel = gram(combined(blocks, LOCAL_GROUPS))**2
    summary["local"] = local_trials(rows, dev, sim**2, local_kernel)
    (V3 / "test_metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


def local_trials(rows, dev, k2, k3):
    y, bands, sources = labels(rows)
    test = [r for r in rows if r["split"] == "test"]
    details, summary, reference_ids = [], {}, []
    for size in (5, 10, 20, 30):
        results = {name: [] for name in ("median", "v2_local", "v3_local")}
        for seed in range(SEED, SEED + 5):
            rng = np.random.default_rng(seed)
            estimates = {name: np.full(len(rows)*2, np.nan) for name in results}
            for source in np.unique(sources):
                order = rng.permutation(np.flatnonzero(dev & (sources == source)))
                if len(order) < size:
                    raise ValueError("Referencias insuficientes para la simulación.")
                train = np.zeros(len(rows), dtype=bool)
                train[order[:size]] = True
                target = (~dev) & (sources == source)
                for i in order[:size]:
                    reference_ids.append(dict(seed=seed, size=size, dataset=source, uid=rows[i]["uid"]))
                tr, te = train.repeat(2), target.repeat(2)
                estimates["median"][te] = np.median(y[train])
                for name, kernel, params in (("v2_local", k2, V2_PARAMS), ("v3_local", k3, LOCAL_PARAMS)):
                    coef, bias = fit_kernel(kernel[np.ix_(tr, tr)], y[train], bands[train], *params)
                    estimates[name][te] = prediction(kernel[np.ix_(te, tr)] @ coef + bias)
            for name, pred in estimates.items():
                values = pred[(~dev).repeat(2)]
                if not np.isfinite(values).all():
                    raise ValueError("Faltan predicciones locales.")
                for mode, scores in report(test, values).items():
                    for key, group in {"all": scores["overall"], **scores["dataset"]}.items():
                        details.append(dict(size=size, seed=seed, version=name, mode=mode, dataset=key,
                                            **{k: group[k] for k in ("n", "hits", "within_10_pct", "mae_kg")}))
                    if mode == "2_fotos":
                        results[name].append(scores["overall"])
        summary[size] = {}
        for name, metrics in results.items():
            rates = [m["within_10_pct"] for m in metrics]
            summary[size][name] = dict(mean_pct=np.mean(rates), min_pct=min(rates), max_pct=max(rates),
                                       mae_kg=np.mean([m["mae_kg"] for m in metrics]))
        print(size, summary[size]["v3_local"])
    save_csv(V3 / "calibration.csv", details)
    save_csv(V3 / "references.csv", reference_ids)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    evaluate(parser.parse_args().archive)
