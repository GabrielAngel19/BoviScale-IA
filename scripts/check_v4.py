"""Comprueba el modelo exportado contra las fotografías originales de prueba."""
import argparse
from pathlib import Path

import numpy as np

from evaluate_v2 import originals
from inference import IMAGE_FORMATS, encode_photo
from train_v4 import Cohort, MODEL
from vision import Encoder
from weight_lab import load_regressor


def verify(source, directory):
    data = Cohort()
    reference = data.features(~data.dev)
    girth = data.girth[~data.dev].repeat(2)
    test = [r for r in data.rows if r["split"] == "test"]
    del data
    model = load_regressor(directory)
    encoder = Encoder.from_run(directory / "encoder.onnx")
    results = np.full(len(reference), np.nan)
    assisted = np.full(len(reference), np.nan)
    for i, raw in originals(source, Path("data/audit/cache"), test):
        x = encode_photo(encoder, raw, list(IMAGE_FORMATS.values()))
        np.testing.assert_allclose(x, reference[i], atol=2e-6)
        results[i] = model.predict(x)
        if np.isfinite(girth[i]):
            assisted[i] = model.predict(x, girth_cm=girth[i])
    np.testing.assert_allclose(results, model.predict(reference), rtol=1e-4)
    subset = np.isfinite(girth)
    np.testing.assert_allclose(assisted[subset], model.predict(reference[subset], girth_cm=girth[subset]), rtol=1e-4)
    print("Fotos verificadas", len(results), "con perímetro", subset.sum())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--model", type=Path, default=MODEL)
    args = parser.parse_args()
    verify(args.archive, args.model)
