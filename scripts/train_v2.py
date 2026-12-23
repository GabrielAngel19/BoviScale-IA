"""Ajusta el regresor por animal y selecciona hiperparámetros en desarrollo."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
from itertools import product

import numpy as np

from evaluate_baseline import statistics
from prepare_v2 import BASE, save_csv
from vision import MULTISCALE


# Los factores son amplitudes de bloques de norma uno. Ninguno usa metadatos.
BLOCKS = {
    "global": {"global": 1.0},
    "spatial": {"global": 0.7, "spatial": 0.7},
    "foreground": {"global": 0.7, "body": 0.7, "mask": 0.35},
    "all": {"global": 0.5, "spatial": 0.6, "body": 0.5, "mask": 0.4},
    "spatial_only": {"spatial": 1.0},
    "spatial_mask": {"spatial": 0.85, "mask": 0.5},
    "spatial_main": {"spatial": 0.90, "global": 0.3, "mask": 0.3},
    "silhouette": {"silhouette": 1.0},
    "sil_spatial": {"silhouette": 0.7, "spatial": 0.7},
    "shape": {"global": 0.3, "spatial": 0.7, "body": 0.35, "mask": 0.6},
}


def read_data(path):
    with (path / "manifest.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with np.load(path / "features.npz", allow_pickle=False) as arrays:
        if arrays["manifest"].item() != sha256((path / "manifest.csv").read_bytes()).hexdigest():
            raise ValueError("Las características corresponden a otra partición.")
        if arrays["encoder"].item() != sha256((path / "features.onnx").read_bytes()).hexdigest():
            raise ValueError("El codificador ha cambiado.")
        blocks = {k: arrays[k] for k in ("v1", "global", "body", "spatial", "mask", "silhouette")}
    if any(len(x) != 2 * len(rows) or not np.isfinite(x).all() for x in blocks.values()):
        raise ValueError("Faltan representaciones visuales válidas.")
    if len({r["uid"] for r in rows}) != len(rows) or len({
        row[key] for row in rows for key in ("sha256_1", "sha256_2")
    }) != 2 * len(rows):
        raise ValueError("Hay animales o fotografías repetidos.")
    return rows, blocks


def balance(bands, power):
    counts = Counter(bands)
    weights = np.array([counts[b] ** -power for b in bands])
    return weights / weights.mean()


def fit_kernel(matrix, y, bands, alpha, power):
    # Dos filas por animal. Construir los pesos dentro del pliegue de entrenamiento.
    weights = np.repeat(balance(bands, power), 2)
    target = np.repeat(np.log(y), 2)
    # Intercepto sin penalización. Resolver los dos sistemas de una vez.
    system = matrix.copy()
    system.flat[::len(target) + 1] += alpha / weights
    solutions = np.linalg.solve(system, np.column_stack((target, np.ones_like(target))))
    bias = solutions[:, 0].sum() / solutions[:, 1].sum()
    dual = solutions[:, 0] - bias * solutions[:, 1]
    return dual, bias


def prediction(log_values):
    return np.exp(np.clip(log_values, np.log(40), np.log(1300)))


def aggregate(by_view, n):
    return np.array([round(float(np.mean(pair[:n])), 1) for pair in by_view.reshape(-1, 2)])


def assess(weights, pred, bands):
    error = pred - weights
    ok = np.abs(error) <= weights * 0.1 + 1e-9
    macro = np.mean([ok[bands == b].mean() for b in np.unique(bands)])
    return dict(within_10_pct=100 * ok.mean(), macro_band_pct=100 * macro,
                mae_kg=np.mean(np.abs(error)), mape_pct=100 * np.mean(np.abs(error) / weights))


def scales(variant):
    weights = BLOCKS[variant]
    length = np.linalg.norm(list(weights.values()))
    return {key: float(amplitude / length) for key, amplitude in weights.items()}


def cross_predict(kernel, y, bands, folds, alpha, power):
    pred = np.full(len(y)*2, np.nan)
    for f in np.unique(folds):
        train = folds != f
        indices = train.repeat(2)
        dual, bias = fit_kernel(kernel[np.ix_(indices, indices)], y[train], bands[train], alpha, power)
        pred[~indices] = prediction(kernel[np.ix_(~indices, indices)] @ dual + bias)
    if not np.isfinite(pred).all():
        raise ValueError("Faltan predicciones de validación.")
    return pred


def select(blocks, y, bands, folds):
    grams = {}
    for key in {key for groups in BLOCKS.values() for key in groups}:
        matrix = blocks[key].astype(np.float64)
        grams[key] = matrix @ matrix.T
    trials = []
    for variant in BLOCKS:
        dot = sum(grams[key] * scale**2 for key, scale in scales(variant).items())
        for degree in (1, 2, 4):
            kernel = dot ** degree
            for alpha, power in product((0.005, 0.08, 0.5), (0.5, 1.0)):
                pred = cross_predict(kernel, y, bands, folds, alpha, power)
                result = assess(y, aggregate(pred, 2), bands)
                score = .75 * result["within_10_pct"] + .25 * result["macro_band_pct"]
                trials.append(dict(variant=variant, degree=degree, alpha=alpha, power=power,
                                   score=score, **result))
        best = max(t["score"] for t in trials if t["variant"] == variant)
        print(f"{variant}: {best:.2f}", flush=True)
    return sorted(trials, key=lambda t: (-t["score"], t["mae_kg"]))


def combined(blocks, groups):
    return np.concatenate([blocks[name] * scale for name, scale in groups.items()], axis=1)


def fit(path, rows, blocks):
    dev = np.array([r["split"] == "development" for r in rows])
    subset = [row for row in rows if row["split"] == "development"]
    y = np.array([float(row["weight_kg"]) for row in subset])
    bands = np.array([row["band"] for row in subset])
    folds = np.array([int(row["fold"]) for row in subset])
    sources = np.array([row["dataset"] for row in subset])
    train = {key: matrix[dev.repeat(2)] for key, matrix in blocks.items() if key != "v1"}
    results = select(train, y, bands, folds)
    save_csv(path / "validation.csv", results)
    best = results[0]
    print("Selección", best, flush=True)
    groups = scales(best["variant"])
    support = combined(train, groups)
    matrix = support.astype(np.float64)
    kernel = (matrix @ matrix.T) ** best["degree"]
    params = best["alpha"], best["power"]
    dual, bias = fit_kernel(kernel, y, bands, *params)
    model = path / "field-bandas-v2"
    model.mkdir(exist_ok=True)
    shutil.copyfile(path / "features.onnx", model / "encoder.onnx")
    metadata = dict(kind=MULTISCALE, groups=groups, sha256=sha256((model / "encoder.onnx").read_bytes()).hexdigest())
    (model / "preprocessing.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    np.savez_compressed(model / "regressor.npz", coefficients=dual, bias=bias, min_weight_kg=40.0,
                        max_weight_kg=1300.0, support=support, degree=best["degree"])
    weights = balance(bands, best["power"])
    save_csv(path / "training_weights.csv", [
        dict(uid=row["uid"], fold=row["fold"], band=row["band"], weight=weight)
        for row, weight in zip(subset, weights)
    ])
    diagnostics = {}
    for name, split in (("animal_cv", folds), ("source_cv", sources)):
        by_view = cross_predict(kernel, y, bands, split, *params)
        diagnostics[name] = report(subset, by_view)
        save_csv(path / (name + ".csv"), predictions(subset, by_view))
        print(name, diagnostics[name]["2_fotos"]["overall"], flush=True)
    metrics = dict(selected=best, groups=groups, candidates=len(results), development=len(subset),
                   weights={key: float(weights[bands == key][0]) for key in sorted(set(bands))}, **diagnostics)
    (path / "development.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")


def predictions(rows, by_view):
    values = []
    for n in (1, 2):
        for row, approx in zip(rows, aggregate(by_view, n), strict=True):
            kg = float(row["weight_kg"])
            error = abs(approx - kg) / kg * 100
            values.append(dict(uid=row["uid"], dataset=row["dataset"], band=row["band"], photos=n,
                               weight_kg=kg, estimated_kg=approx, error_pct=error, hit=error <= 10 + 1e-9))
    return values


def report(rows, by_view):
    values = predictions(rows, by_view)
    results = {}
    for n in (1, 2):
        group = [v for v in values if v["photos"] == n]
        metrics = {"overall": statistics(group)}
        for key in ("band", "dataset"):
            metrics[key] = {label: statistics([v for v in group if v[key] == label])
                            for label in sorted({v[key] for v in group})}
        results[f"{n}_fotos"] = metrics
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=BASE)
    args = parser.parse_args()
    rows, blocks = read_data(args.data)
    fit(args.data, rows, blocks)


if __name__ == "__main__":
    main()
