"""Compara los dos modelos exportados en las fotos originales de prueba."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from audit_inventory import materialize
from prepare_v2 import BASE, save_csv
from train_v2 import combined, predictions, read_data, report
from evaluate_baseline import ROOT
from inference import IMAGE_FORMATS, estimate_photo
from vision import Encoder
from weight_lab import load_regressor


def compare(source, cache, path):
    rows, blocks = read_data(path)
    held = np.array([r["split"] == "test" for r in rows])
    test = [r for r, use in zip(rows, held) if use]
    model_dir = path / "field-bandas-v2"
    runs = {}
    for name, directory in (("v1", ROOT / "model"), ("v2", model_dir)):
        runs[name] = Encoder.from_run(directory / "encoder.onnx"), load_regressor(directory)

    outputs = from_originals(source, cache, test, runs)

    # La ruta de producción debe reproducir los vectores de entrenamiento.
    groups = runs["v2"][0].feature_groups
    features = combined({k: blocks[k][held.repeat(2)] for k in groups}, groups)
    np.testing.assert_allclose(runs["v2"][1].predict(features), outputs["v2"], rtol=1e-4)
    np.testing.assert_allclose(runs["v1"][1].predict(blocks["v1"][held.repeat(2)]), outputs["v1"], rtol=1e-5)

    metrics = {}
    details = []
    for name, weights in outputs.items():
        if not np.isfinite(weights).all():
            raise ValueError("Predicción incompleta.")
        metrics[name] = report(test, weights)
        details.extend(dict(version=name, **item) for item in predictions(test, weights))
        for mode in ("1_fotos", "2_fotos"):
            print(name, mode, metrics[name][mode]["overall"])
    save_csv(path / "test_predictions.csv", details)
    (path / "test_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")


def originals(source, cache, test):
    with ZipFile(source) as outer:
        multi, = [e for e in outer.infolist() if "Multi-View Cow Image" in e.filename and e.filename.endswith(".zip")]
        nested = materialize(outer, multi, cache)
    jobs = defaultdict(list)
    for i, row in enumerate(test):
        archive = nested if row["dataset"] == "Multi-View Cow" else source
        for j in (1, 2):
            jobs[archive].append((row[f"image_{j}"], row[f"sha256_{j}"], 2*i + j-1))
    for archive, images in jobs.items():
        with ZipFile(archive) as z:
            for filename, expected, index in sorted(images, key=lambda t: z.getinfo(t[0]).header_offset):
                raw = z.read(filename)
                if sha256(raw).hexdigest() != expected:
                    raise ValueError(f"Contenido diferente para {filename}")
                yield index, raw
        print(archive.name, len(images), flush=True)


def from_originals(source, cache, test, runs):
    outputs = {name: np.full(2*len(test), np.nan) for name in runs}
    for index, raw in originals(source, cache, test):
        for name, (encoder, regressor) in runs.items():
            outputs[name][index] = estimate_photo(encoder, regressor, raw, list(IMAGE_FORMATS.values()))
    return outputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--data", type=Path, default=BASE)
    parser.add_argument("--cache", type=Path, default=Path("data/audit/cache"))
    args = parser.parse_args()
    compare(args.archive, args.cache, args.data)
