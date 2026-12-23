"""Entrena regresión visual robusta y regresión asistida con medidas físicas."""
import json

import numpy as np

from prepare_v2 import BASE, save_csv
from prepare_v4 import V4, dimensions
from train_v2 import aggregate, balance, combined, fit_kernel, prediction
from train_v3 import (THRESHOLD, V2_GROUPS, V2_PARAMS, V3, digest, gram, labels,
                      neighborhood, read_features, save_encoders)
from vision import DINO_FILENAME
from weight_lab import Morphometry, Regressor, Transfer

MODEL = V4 / "field-bandas-v4"
# Cada bloque viene normalizado. La rama de proximidad usa un 60 % de V2 y
# un 40 % de perfiles DINOv2. La rama de transferencia recibe CLS y cuerpo.
NEAR = {k: float(v * np.sqrt(.6)) for k, v in V2_GROUPS.items()}
NEAR["profile"] = float(np.sqrt(.4))
FAR = {"cls": float(np.sqrt(.8)), "body": float(np.sqrt(.2))}
GROUPS = {**NEAR, **FAR}
LAMBDAS = (.005, .0075, .01)
POWERS = (1.5, 1.75, 1.8, 1.9, 2., 2.25, 2.5, 3.)


def robust_transfer(x, kg, bands, penalty):
    """Mínimos cuadrados iterativos con pérdida de Huber sobre log kg."""
    x = x.astype(np.float64)
    target = np.repeat(np.log(kg), 2)
    base = np.repeat(balance(bands, 1.), 2)
    weights = base
    for _ in range(4):
        normalized = weights / weights.sum()
        center = normalized @ x
        offset = normalized @ target
        z = x - center
        matrix = z.T @ (weights[:, None] * z)
        matrix.flat[::len(matrix)+1] += penalty * len(x)
        beta = np.linalg.solve(matrix, z.T @ ((target - offset) * weights))
        bias = offset - center @ beta
        residual = np.abs(x @ beta + bias - target)
        weights = base * np.minimum(1., .25 / np.maximum(residual, 1e-12))
    return beta, bias


def select_transfer(features, kg, bands, sources, eligible):
    trials = []
    for penalty in LAMBDAS:
        means, rates = [], []
        for source in np.unique(sources[eligible]):
            tr = eligible & (sources != source)
            val = eligible & (sources == source)
            beta, bias = robust_transfer(features[tr.repeat(2)], kg[tr], bands[tr], penalty)
            pred = prediction(features[val.repeat(2)] @ beta + bias)
            error = abs(aggregate(pred, 2) - kg[val])
            means.append(error.mean())
            rates.append(100 * np.mean(error <= kg[val] * .1 + 1e-9))
        trials.append(dict(penalty=penalty, macro_mae_kg=np.mean(means), macro_pct=np.mean(rates)))
    return sorted(trials, key=lambda t: (t["macro_mae_kg"], -t["macro_pct"]))


def fit_size(kernel, y, bands, height, girth, power):
    # Alinear los tres vectores duales al soporte visual común. Cada variable
    # se entrena exclusivamente en las filas donde existe la medición real.
    coeffs = np.zeros((len(kernel), 3))
    offsets = np.zeros(3)
    available = np.isfinite(np.column_stack((height, girth))).repeat(2, axis=0)
    for j, (target, alpha) in enumerate(((height, .08), (girth, .08), (y / girth**power, 1.))):
        good = np.isfinite(target)
        if good.sum() < 4:
            raise ValueError("Faltan animales con medidas físicas en el ajuste.")
        idx = good.repeat(2)
        coeffs[idx, j], offsets[j] = fit_kernel(kernel[np.ix_(idx, idx)], target[good], bands[good], alpha, 0.)
    return Morphometry(coeffs, offsets, available, power, np.array([np.nanmin(girth), np.nanmax(girth)]))


def select_power(sim, y, bands, girth, groups, eligible):
    """Compara exponentes por colección o, si solo queda una, por animal."""
    trials = []
    eligible = eligible & np.isfinite(girth)
    for power in POWERS:
        errors, hits = [], []
        for group in np.unique(groups[eligible]):
            tr = eligible & (groups != group)
            val = eligible & (groups == group)
            x, z = tr.repeat(2), val.repeat(2)
            coef, bias = fit_kernel(sim[np.ix_(x, x)]**2, y[tr] / girth[tr]**power, bands[tr], 1., 0.)
            pred = prediction(sim[np.ix_(z, x)]**2 @ coef + bias + power * np.log(girth[val].repeat(2)))
            error = abs(aggregate(pred, 2) - y[val])
            errors.extend(error)
            hits.extend(error <= .1 * y[val] + 1e-9)
        trials.append(dict(power=power, n=len(hits), hits=int(sum(hits)), mae_kg=np.mean(errors)))
    return sorted(trials, key=lambda t: (-t["hits"], t["mae_kg"]))


class Cohort:
    def __init__(self):
        rows, blocks = read_features()
        self.rows = rows
        self.y, self.bands, self.sources = labels(rows)
        self.folds = np.array([int(r["fold"]) for r in rows])
        self.dev = np.array([r["split"] == "development" for r in rows])
        self.height, self.girth = dimensions(rows)
        self.support = combined(blocks, NEAR)
        self.transfer = combined(blocks, FAR)
        del blocks
        self.sim = gram(self.support)

    def features(self, where):
        idx = where.repeat(2)
        return np.concatenate((self.support[idx], self.transfer[idx]), axis=1)

    def select(self, train):
        if np.any(train & ~self.dev):
            raise ValueError("Solo se admiten individuos de desarrollo para la selección.")
        penalties = select_transfer(self.transfer, self.y, self.bands, self.sources, train)
        measured = train & np.isfinite(self.girth)
        groups = self.sources if len(np.unique(self.sources[measured])) > 1 else self.folds
        powers = select_power(self.sim, self.y, self.bands, self.girth, groups, train)
        return penalties, powers

    def fit(self, train, penalty, power):
        if np.any(train & ~self.dev):
            raise ValueError("El entrenamiento contiene animales reservados.")
        kg, bands = self.y[train], self.bands[train]
        idx = train.repeat(2)
        similarity = self.sim[np.ix_(idx, idx)]
        kernel = similarity**2
        reg, bias = fit_kernel(kernel, kg, bands, *V2_PARAMS)
        beta, intercept = robust_transfer(self.transfer[idx], kg, bands, penalty)
        transfer = Transfer(neighborhood(similarity), THRESHOLD, beta, intercept)
        size = fit_size(kernel, kg, bands, self.height[train], self.girth[train], power)
        return Regressor(reg, bias, 40., 1300., self.support[idx], 2, transfer, size)


def export(model):
    save_encoders(MODEL, BASE / "features.onnx", V3 / DINO_FILENAME, GROUPS)
    t, m = model.transfer, model.morphometry
    np.savez_compressed(MODEL / "regressor.npz", coefficients=model.coefficients, bias=model.bias,
                        min_weight_kg=model.min_weight_kg, max_weight_kg=model.max_weight_kg,
                        support=model.support, degree=model.degree, scales=t.scales, threshold=t.threshold,
                        transfer_coefficients=t.coefficients, transfer_bias=t.bias,
                        size_coefficients=m.coefficients, size_bias=m.bias, size_available=m.available,
                        girth_power=m.power, girth_range=m.girth_range)


def main():
    data = Cohort()
    penalties, powers = data.select(data.dev)
    save_csv(V4 / "validation_transfer.csv", penalties)
    save_csv(V4 / "validation_girth.csv", powers)
    penalty, power = penalties[0]["penalty"], powers[0]["power"]
    print(penalties[0], powers[0], flush=True)
    model = data.fit(data.dev, penalty, power)
    export(model)
    meta = dict(development=int(data.dev.sum()), penalty=penalty, power=power,
                manifest=digest(BASE / "manifest.csv"), measurements=digest(V4 / "measurements.csv"),
                regressor=digest(MODEL / "regressor.npz"))
    (V4 / "development.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
