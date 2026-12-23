"""Evalúa V4 por modalidad, sin mezclar casos con cinta y sin cinta."""
import csv
import json

import numpy as np

from prepare_v2 import BASE, save_csv
from train_v2 import prediction, predictions, report
from train_v3 import V3, digest, macro_source
from train_v4 import MODEL, V4, Cohort
from weight_lab import load_regressor


def measure(model, data, train, target, output):
    if np.any(train & target) or np.any(train & ~data.dev):
        raise ValueError("Solapamiento entre evaluación y ajuste.")
    x = data.features(target)
    idx = target.repeat(2)
    output["photos"][idx] = model.predict(x)
    output["dimensions"][idx] = model.dimensions(x)
    measured = target & np.isfinite(data.girth)
    if not measured.any():
        return
    g = data.girth[measured].repeat(2)
    x = x[np.isfinite(data.girth[target]).repeat(2)]
    idx = measured.repeat(2)
    for shift in (0, -5, -2, 2, 5):
        name = "assisted" if shift == 0 else f"shift_{shift}"
        output[name][idx] = model.predict(x, girth_cm=g+shift)
    # Mismo exponente, mismo conjunto de entrenamiento, sin residuo visual.
    valid = train & np.isfinite(data.girth)
    power = model.morphometry.power
    intercept = np.mean(np.log(data.y[valid]) - power * np.log(data.girth[valid]))
    output["tape_only"][idx] = prediction(intercept + power * np.log(g))


def evaluate(data, name, params):
    test = ~data.dev
    rows = [r for r in data.rows if r["split"] == "test"]
    output = {key: np.full(len(data.y)*2, np.nan) for key in
              ("photos", "assisted", "tape_only", "shift_-5", "shift_-2", "shift_2", "shift_5")}
    output["dimensions"] = np.full((len(data.y)*2, 2), np.nan)
    choices = {}
    if name == "known":
        measure(load_regressor(MODEL), data, data.dev, test, output)
    else:
        for source in np.unique(data.sources):
            train = data.dev & (data.sources != source)
            target = test & (data.sources == source)
            penalty, power = params["penalty"], params["power"]
            if name == "nested":
                penalties, powers = data.select(train)
                penalty, power = penalties[0]["penalty"], powers[0]["power"]
                choices[str(source)] = dict(penalty=penalty, power=power,
                                             validation_transfer=penalties, validation_girth=powers)
            measure(data.fit(train, penalty, power), data, train, target, output)
    summary = {"selection": choices}
    details = []
    estimates = output.pop("dimensions").reshape(-1, 2, 2)[test].mean(axis=1)
    dim_rows = []
    for j, (target, column) in enumerate(((data.height, "height_cm"), (data.girth, "girth_cm"))):
        true, pred = target[test], estimates[:, j]
        valid = np.isfinite(true) & np.isfinite(pred)
        measures = dict(labeled=int(np.isfinite(true).sum()), estimated=int(valid.sum()))
        if valid.any():
            measures["mae_cm"] = float(abs(true[valid] - pred[valid]).mean())
            measures["bias_cm"] = float((pred[valid] - true[valid]).mean())
        summary[column] = measures
        for row, actual, estimate in zip(rows, true, pred, strict=True):
            dim_rows.append(dict(uid=row["uid"], dimension=column,
                                 actual=actual if np.isfinite(actual) else "",
                                 estimated=estimate if np.isfinite(estimate) else ""))
    save_csv(V4 / f"{name}_dimensions.csv", dim_rows)
    with (V3 / f"{name}_predictions.csv").open(encoding="utf-8", newline="") as f:
        previous = {(r["uid"], int(r["photos"])): (float(r["estimated_kg"]), float(r["weight_kg"]))
                    for r in csv.DictReader(f) if r["version"] == "v3"}
    # Emparejar por individuo y comprobar el peso observado de cada fila.
    for mode, estimates in output.items():
        take = test if mode == "photos" else test & np.isfinite(data.girth)
        selected = [r for r, use in zip(data.rows, take) if use]
        values = estimates[take.repeat(2)]
        if not np.isfinite(values).all():
            raise ValueError("Faltan predicciones de peso.")
        metrics = report(selected, values)
        metrics["2_fotos"]["macro_source_pct"] = macro_source(values, data.y[take], data.sources[take])
        summary[mode] = metrics
        for row in predictions(selected, values):
            v3, actual = previous[row["uid"], row["photos"]]
            if actual != row["weight_kg"]:
                raise ValueError(f"El peso de {row['uid']} difiere de la evaluación de V3.")
            details.append(dict(mode=mode, **row, v3_kg=v3,
                                v3_hit=abs(v3-row["weight_kg"]) <= .1 * row["weight_kg"] + 1e-9))
    save_csv(V4 / f"{name}_predictions.csv", details)
    for mode in ("photos", "assisted", "tape_only"):
        metric = summary[mode]["2_fotos"]["overall"]
        print(name, mode, metric["hits"], metric["n"], round(metric["mae_kg"], 2), flush=True)
    return summary


def main():
    params = json.loads((V4 / "development.json").read_text(encoding="utf-8"))
    for key, path in (("manifest", BASE / "manifest.csv"), ("measurements", V4 / "measurements.csv"),
                      ("regressor", MODEL / "regressor.npz")):
        if digest(path) != params[key]:
            raise ValueError(f"Cambió {path} después del entrenamiento.")
    data = Cohort()
    result = {name: evaluate(data, name, params) for name in ("known", "source_out", "nested")}
    (V4 / "test_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
