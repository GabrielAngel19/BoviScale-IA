"""Ajusta un regresor para un solo rancho con el ZIP de pesajes del piloto."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

from evaluate_baseline import band
from ranch_samples import read_ranch
from train_v3 import (DINO_SHA, LOCAL_GROUPS, V3_GROUPS, digest, fit_local, save_encoders)
from vision import DINO_FILENAME, Encoder


def calibrate(archive, ranch, base, output):
    if output.exists():
        raise ValueError("El directorio de destino ya existe. Elige un nombre de versión nuevo.")
    if not re.fullmatch(r"field-bandas-v3-[A-Za-z0-9_-]+", output.name):
        raise ValueError("Usa un nombre de versión como field-bandas-v3-r01.")
    samples = read_ranch(archive, ranch)
    if len(samples) < 5:
        raise ValueError("Se necesitan al menos cinco bovinos distintos para este ajuste experimental.")
    mobile, dino = base / "encoder.onnx", base / DINO_FILENAME
    encoder = Encoder.from_run(mobile)
    if encoder.feature_groups != V3_GROUPS or digest(dino) != DINO_SHA:
        raise ValueError("El modelo base debe ser field-bandas-v3 sin calibrar.")
    encoder.feature_groups = LOCAL_GROUPS
    weights = np.array([kg for _, kg, _ in samples])
    features = []
    for _, _, photos in samples:
        for raw in photos:
            with Image.open(BytesIO(raw)) as image:
                features.append(encoder.encode(image))
    output.mkdir(parents=True, exist_ok=False)
    save_encoders(output, mobile, dino, LOCAL_GROUPS)
    fit_local(np.stack(features), weights, np.array([band(w) for w in weights]), output)
    metadata = dict(animals=len(samples), min_kg=float(weights.min()), max_kg=float(weights.max()),
                    source="pilot", model="local", base=base.name)
    (output / "calibration.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"{output} · {len(samples)} animales · {weights.min():g} a {weights.max():g} kg")
    print("Valida esta versión solo en otros animales del mismo rancho.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--ranch", required=True)
    parser.add_argument("--base", type=Path, default=Path("model/field-bandas-v3"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        calibrate(args.archive, args.ranch, args.base, args.output)
    except (ValueError, OSError) as error:
        parser.error(str(error))
