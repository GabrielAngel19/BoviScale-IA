"""Ajuste privado de un rancho con los vectores de Vision.java y pesos de báscula.

El informe es agregado. El NPZ contiene vectores de soporte derivados de los
animales del rancho y debe permanecer en su almacenamiento privado.
"""

from io import BytesIO
from pathlib import Path

import numpy as np


FEATURES = 1280
MIN, MAX = 5, 200
RIDGE = 0.08
GIRTH_SCALE = 0.03817763771164048
V1 = Path(__file__).resolve().parents[1] / "model" / "regressor.npz"


def _unpack(raw):
    if not isinstance(raw, bytes) or len(raw) != FEATURES * 4:
        raise ValueError("Longitud de vector incorrecta.")
    # Trainer.pack usa FloatBuffer con el orden de bytes predeterminado de Java.
    packed = np.frombuffer(raw, dtype=">f4")
    if not np.isfinite(packed).all():
        raise ValueError("La vista contiene valores no finitos.")
    view = packed.astype(np.float64)
    if abs(np.linalg.norm(view) - 1) > 0.001:
        raise ValueError("Se requiere una vista normalizada por Vision.")
    view[view == 0] = 0  # Unifica +0 y -0 al comparar vistas.
    return view


def _views(v1, v2):
    first = _unpack(v1)
    if v2 is None:
        return (first,)
    second = _unpack(v2)
    if np.linalg.norm(first / np.linalg.norm(first) + second / np.linalg.norm(second)) < 1e-6:
        raise ValueError("Las dos vistas se anulan.")
    return first, second


def validate_views(v1, v2=None):
    """Valida el formato de Android antes de aceptar un par de vistas."""
    views = _views(v1, v2)
    if len(views) == 2 and np.array_equal(*views):
        raise ValueError("Las dos vistas son idénticas.")


def _join(views):
    # Respeta los redondeos intermedios de float[] en Trainer.join.
    first = views[0]
    support = (first / np.linalg.norm(first)).astype(np.float32)
    if len(views) == 2:
        second = views[1]
        support += second / np.linalg.norm(second)
        support[:] = support.astype(float) / np.linalg.norm(support.astype(float))
    return support


def _rounded(kg):
    return np.rint(np.clip(kg, 40, 1300) * 10) / 10


def _log_tape(cm):
    return np.log(GIRTH_SCALE) + 1.8 * np.log(cm)


def _base_photos(pairs):
    # Vision.predict limita cada vista antes de promediar los pesos en kg.
    with np.load(V1, allow_pickle=False) as base:
        coeff, bias = base["coefficients"], base["bias"].item()
        low, high = base["min_weight_kg"].item(), base["max_weight_kg"].item()
    weights = [np.clip(np.exp(np.stack(views) @ coeff + bias), low, high).mean()
               for views in pairs]
    return np.rint(np.array(weights) * 10) / 10


def _metrics(actual, predicted):
    errors = np.abs(predicted - actual)
    hits = int(np.count_nonzero(errors <= 0.1 * actual + 1e-9))
    n = len(actual)
    return dict(n=n, hits=hits, percent=100 * hits / n, mae_kg=float(errors.mean()))


def fit(rows):
    """Devuelve (informe, NPZ o None) para un rancho, sin escribir en disco.

    El llamante entrega pesajes validados en orden descendente por fecha y
    actualización. Se usa solo el último de cada animal. Se descarta la fila
    completa si repite una vista. Se detiene al reunir MAX bovinos válidos.
    """
    seen_animals, seen_photos = set(), set()
    pairs, weights, girths = [], [], []
    duplicates = 0
    for row in rows:
        if row["animal"] in seen_animals:
            continue
        seen_animals.add(row["animal"])
        kg, cm = row["kg"], row["girth"]
        if not 40 <= kg <= 1300 or (cm is not None and not 70 <= cm <= 300):
            raise ValueError("Medición fuera de rango.")
        views = _views(row["v1"], row["v2"])
        keys = {view.astype(np.float32).tobytes() for view in views}
        if len(keys) < len(views) or not keys.isdisjoint(seen_photos):
            duplicates += 1
            continue
        seen_photos.update(keys)
        pairs.append(views)
        weights.append(kg)
        girths.append(cm)
        if len(pairs) == MAX:
            break

    n = len(pairs)
    girths = np.asarray(girths, dtype=float)
    measured = np.isfinite(girths)
    girth_n = int(measured.sum())
    report = dict(n=n, girth_n=girth_n, duplicate_photos=duplicates,
                  photos=None, photos_base=None, tape=None, tape_base=None)
    if n < MIN:
        return report, None

    actual = np.asarray(weights, dtype=float)
    target = np.log(actual)
    support = np.stack([_join(views) for views in pairs])
    x = support.astype(float)
    # Kernel cuadrático. El intercepto queda fuera de la penalización.
    inverse = np.linalg.solve((x @ x.T) ** 2 + RIDGE * np.eye(n), np.eye(n))
    v = inverse.sum(axis=1)
    intercept = (v @ target) / v.sum()
    dual = inverse @ (target - intercept)
    # Igual que Trainer.fit, cada predicción de validación deja fuera al bovino
    # completo. Se guardan los coeficientes del ajuste final con todos los casos.
    diagonal = inverse.diagonal() - v ** 2 / v.sum()
    report["photos"] = _metrics(actual, _rounded(np.exp(target - dual / diagonal)))
    report["photos_base"] = _metrics(actual, _base_photos(pairs))

    tape_offset = 0.0
    if girth_n >= MIN:
        base = _log_tape(girths[measured])
        residual = target[measured] - base
        offsets = [np.median(np.delete(residual, i)) for i in range(girth_n)]
        report["tape"] = _metrics(actual[measured], _rounded(np.exp(base + offsets)))
        report["tape_base"] = _metrics(actual[measured], _rounded(np.exp(base)))
        tape_offset = np.median(residual)

    output = BytesIO()
    np.savez(output, version=1, support=support, dual=dual, intercept=intercept,
             tape_offset=tape_offset, girth_n=girth_n)
    return report, output.getvalue()


def predict(model_bytes, v1, v2=None, girth=None):
    """Evalúa un NPZ privado producido por fit. Con cinta solo usa el perímetro."""
    with np.load(BytesIO(model_bytes), allow_pickle=False) as model:
        if model["version"].item() != 1:
            raise ValueError("Versión de ajuste desconocida.")
        if girth is not None:
            if not 70 <= girth <= 300:
                raise ValueError("Perímetro fuera de rango.")
            log_kg = _log_tape(girth) + model["tape_offset"].item()
        else:
            query = _join(_views(v1, v2)).astype(float)
            kernel = (model["support"].astype(float) @ query) ** 2
            log_kg = model["intercept"].item() + model["dual"] @ kernel
    return float(_rounded(np.exp(log_kg)))
