"""Simulación interna del regresor Android con las vistas congeladas del conjunto V2."""
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

import numpy as np


ANDROID = Path(__file__).resolve().parents[1]
DATA = ANDROID.parents[1] / "data"
PACKAGE = Path("mx/boviscale/campo")
SEEDS = range(20261221, 20261226)


def run():
    manifest = DATA / "field-bandas-v2/manifest.csv"
    with manifest.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with (DATA / "field-bandas-v4/measurements.csv").open(encoding="utf-8") as f:
        measurements = list(csv.DictReader(f))
    if [(r["uid"], r["split"]) for r in rows] != [(r["uid"], r["split"]) for r in measurements]:
        raise ValueError("Las mediciones no corresponden a la partición.")
    with np.load(manifest.with_name("features.npz"), allow_pickle=False) as features:
        if sha256(manifest.read_bytes()).hexdigest() != features["manifest"].item():
            raise ValueError("La caché no es de la misma cohorte.")
        x = features["v1"].reshape(len(rows), 2, 1280).astype(">f4")
    cm = np.array([float(row["girth_cm"] or 0) for row in measurements])
    kg = np.array([float(row["weight_kg"]) for row in rows])
    source = np.array([row["dataset"] for row in rows])
    dev = np.array([row["split"] == "development" for row in rows])
    tests = []
    data = io.BytesIO()
    data.write(struct.pack(">i", len(SEEDS) * len(np.unique(source))))
    for seed in SEEDS:
        rng = np.random.default_rng(seed)
        for origin in np.unique(source):
            # Mismos sorteos que evaluate_v3.py. Los pesos de prueba se quedan
            # en Python y nunca se pasan al ajuste Java.
            train = rng.permutation(np.flatnonzero(dev & (source == origin)))[:30]
            test = np.flatnonzero(~dev & (source == origin))
            if len(train) != 30:
                raise ValueError("Se necesitan 30 animales por colección.")
            data.write(struct.pack(">ii", len(train), len(test)))
            for i in train:
                data.write(x[i].tobytes())
                data.write(struct.pack(">dd", kg[i], cm[i]))
            for i in test:
                data.write(x[i].tobytes())
                data.write(struct.pack(">d", cm[i]))
            tests.extend(test)
    with TemporaryDirectory() as tmp:
        subprocess.run(["javac", "--release", "8", "-d", tmp,
                        ANDROID / "src" / PACKAGE / "Trainer.java",
                        ANDROID / "test" / PACKAGE / "Replay.java"], check=True)
        result = subprocess.run(["java", "-cp", tmp, "mx.boviscale.campo.Replay"],
                                input=data.getvalue(), stdout=subprocess.PIPE, check=True)
    preds = np.loadtxt(io.BytesIO(result.stdout))
    if preds.shape != (len(tests), 2) or not np.all(np.isfinite(preds[:, 0])):
        raise ValueError("Faltan estimaciones visuales.")
    if not np.array_equal(np.isfinite(preds[:, 1]), cm[tests] > 0):
        raise ValueError("Faltan estimaciones con cinta.")
    metrics = {}
    for i, mode in enumerate(("photos", "tape")):
        use = np.isfinite(preds[:, i])
        actual = kg[tests][use]
        error = np.abs(preds[use, i] - actual)
        scores = (error <= .1 * actual + 1e-9).reshape(len(SEEDS), -1).mean(axis=1) * 100
        metrics[mode] = dict(n_per_seed=int(error.size // len(SEEDS)), mae_kg=float(error.mean()),
                             mean_pct=float(scores.mean()), min_pct=float(scores.min()), max_pct=float(scores.max()))
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    run()
