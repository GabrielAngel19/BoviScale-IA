"""Selecciona la regresión de transferencia sin usar animales de prueba y exporta V3."""
from hashlib import sha256
from itertools import product
import json
import shutil

import numpy as np

from encode_v3 import DINO_SHA, V3
from evaluate_baseline import ROOT
from prepare_v2 import BASE, save_csv
from train_v2 import (aggregate, combined, cross_predict, fit_kernel, predictions,
                      read_data, report, scales)
from vision import DINO_FILENAME, HYBRID
from weight_lab import relative_distance

MODEL = V3 / "field-bandas-v3"
V2_GROUPS = scales("spatial_main")
V3_GROUPS = dict(V2_GROUPS, cls=1.0)
# El modelo calibrado usa un núcleo con mitad del producto escalar de cada red.
LOCAL_GROUPS = {k: float(v / np.sqrt(2)) for k, v in dict(V2_GROUPS, profile=1.).items()}
THRESHOLD = 3.0
V2_PARAMS = (0.08, 0.5)
LOCAL_PARAMS = (0.008, 0.0)


def digest(path):
    with path.open("rb") as f:
        return sha256(f.read()).hexdigest()


def read_features():
    rows, blocks = read_data(BASE)
    with np.load(V3 / "features.npz", allow_pickle=False) as data:
        if (data["manifest"].item() != digest(BASE / "manifest.csv")
                or data["encoder"].item() != DINO_SHA or digest(V3 / DINO_FILENAME) != DINO_SHA
                or data["mobile"].item() != digest(BASE / "features.onnx")):
            raise ValueError("Las características no corresponden a los datos o pesos actuales.")
        for key, size in (("cls", 384), ("profile", 12288)):
            block = data[key]
            if block.shape != (2 * len(rows), size) or not np.isfinite(block).all():
                raise ValueError(f"Características inválidas en {key}.")
            blocks[key] = block
    if {r["split"] for r in rows} != {"development", "test"}:
        raise ValueError("Partición inválida.")
    return rows, blocks


def labels(rows):
    return (np.array([float(r["weight_kg"]) for r in rows]),
            np.array([r["band"] for r in rows]), np.array([r["dataset"] for r in rows]))


def gram(matrix):
    x = matrix.astype(np.float64)
    return x @ x.T


def neighborhood(similarity):
    # Excluir la consulta y la otra foto del mismo animal al medir su densidad.
    masked = similarity.copy()
    idx = np.arange(len(masked))
    masked[idx, idx] = masked[idx, idx ^ 1] = -np.inf
    return np.maximum(1 - np.partition(masked, -5, axis=1)[:, -5:].mean(axis=1), 1e-8)


def macro_source(pred, y, sources):
    hit = abs(aggregate(pred, 2) - y) <= .1 * y + 1e-9
    return 100 * float(np.mean([hit[sources == name].mean() for name in np.unique(sources)]))


def select(kernel, y, bands, sources, output):
    trials = []
    for alpha, power in product((3, 6, 8, 10, 12, 16, 20, 30), (.75, 1., 1.25, 1.5)):
        pred = cross_predict(kernel, y, bands, sources, alpha, power)
        error = abs(aggregate(pred, 2) - y)
        trials.append(dict(alpha=alpha, power=power, macro_source_pct=macro_source(pred, y, sources),
                           within_10_pct=100 * np.mean(error <= y * .1 + 1e-9), mae_kg=error.mean()))
    trials.sort(key=lambda r: (-r["macro_source_pct"], r["mae_kg"]))
    save_csv(output, trials)
    return trials[0]


def route(similarity, cls_kernel, y, bands, train, target, params):
    """Ambos regresores y las escalas de distancia se ajustan solo en train."""
    if np.any(train & target):
        raise ValueError("Se solapan ajuste y evaluación.")
    tr, te = train.repeat(2), target.repeat(2)
    train_sim = similarity[np.ix_(tr, tr)]
    test_sim = similarity[np.ix_(te, tr)]
    distance = relative_distance(test_sim, neighborhood(train_sim))
    v2, bias = fit_kernel(train_sim**2, y[train], bands[train], *V2_PARAMS)
    known = test_sim**2 @ v2 + bias
    transfer, intercept = fit_kernel(cls_kernel[np.ix_(tr, tr)], y[train], bands[train], *params)
    foreign = cls_kernel[np.ix_(te, tr)] @ transfer + intercept
    return known, np.where(distance > THRESHOLD, foreign, known), distance


def compare_folds(similarity, cls_kernel, y, bands, dev, folds, target, params):
    from train_v2 import prediction
    results = np.full((3, len(y)*2), np.nan)
    for name in np.unique(folds[target]):
        train = dev & (folds != name)
        held = target & (folds == name)
        results[:, held.repeat(2)] = route(similarity, cls_kernel, y, bands, train, held, params)
    if not np.isfinite(results[:, target.repeat(2)]).all():
        raise ValueError("Evaluación incompleta.")
    baseline, v3, dist = results[:, target.repeat(2)]
    return prediction(baseline), prediction(v3), dist


def save_encoders(model, mobile, dino, groups):
    model.mkdir(parents=True, exist_ok=True)
    for name in ("DINOv2-Apache-2.0.txt", "DINOv2-NOTICE.md"):
        shutil.copyfile(ROOT / "docs" / "licenses" / name, model / name)
    shutil.copyfile(mobile, model / "encoder.onnx")
    shutil.copyfile(dino, model / DINO_FILENAME)
    metadata = dict(kind=HYBRID, groups=groups, sha256=digest(mobile), dino_sha256=digest(dino))
    (model / "preprocessing.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def fit_local(support, weights, bands, model):
    coef, bias = fit_kernel(gram(support)**2, weights, bands, *LOCAL_PARAMS)
    np.savez_compressed(model / "regressor.npz", coefficients=coef, bias=bias,
                        min_weight_kg=40., max_weight_kg=1300., support=support, degree=2)


def main():
    rows, blocks = read_features()
    dev = np.array([r["split"] == "development" for r in rows])
    subset = [r for r in rows if r["split"] == "development"]
    y, bands, sources = labels(subset)
    folds = np.array([int(r["fold"]) for r in subset])
    support = combined({k: blocks[k][dev.repeat(2)] for k in V2_GROUPS}, V2_GROUPS)
    cls = blocks["cls"][dev.repeat(2)].astype(np.float64)
    similarity, cls_kernel = gram(support), gram(cls)
    selected = select(cls_kernel, y, bands, sources, V3 / "validation.csv")
    print("Selección", selected, flush=True)
    params = selected["alpha"], selected["power"]
    metrics = dict(selected=selected, threshold=THRESHOLD, development=len(y))
    for name, split in (("source_cv", sources), ("animal_cv", folds)):
        all_dev = np.ones(len(y), dtype=bool)
        v2, v3, distances = compare_folds(similarity, cls_kernel, y, bands, all_dev, split, all_dev, params)
        metrics[name] = dict(v2=report(subset, v2), v3=report(subset, v3),
                             transfer_photos=int(np.sum(distances > THRESHOLD)))
        save_csv(V3 / (name + ".csv"), [dict(version=k, **p) for k, pred in (("v2", v2), ("v3", v3))
                                          for p in predictions(subset, pred)])
        print(name, metrics[name]["v3"]["2_fotos"]["overall"], flush=True)
    coef, bias = fit_kernel(similarity**2, y, bands, *V2_PARAMS)
    dual, intercept = fit_kernel(cls_kernel, y, bands, *params)
    save_encoders(MODEL, BASE / "features.onnx", V3 / DINO_FILENAME, V3_GROUPS)
    np.savez_compressed(MODEL / "regressor.npz", coefficients=coef, bias=bias, min_weight_kg=40.,
                        max_weight_kg=1300., support=support, degree=2, scales=neighborhood(similarity),
                        threshold=THRESHOLD, transfer_coefficients=cls.T @ dual, transfer_bias=intercept)
    metrics["sha256_regressor"] = digest(MODEL / "regressor.npz")
    (V3 / "development.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
