"""Ajusta el sesgo de la modalidad con cinta usando el CSV del piloto de V4."""
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inference import parse_girth
from pilot import required_date, scale_input
from ranch_samples import _text

VERSION = "field-bandas-v4"


def references(path, ranch):
    """Una referencia por animal, de la versión general y con báscula del mismo día."""
    latest = {}
    if not ranch.strip():
        raise ValueError("Indica el rancho de las referencias.")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"model", "ranch", "animal_id", "estimated_kg", "scale_kg", "photo_count",
                    "captured_on", "weighed_on", "girth_cm", "comparison_status", "id"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Usa el CSV completo del piloto con perímetros.")
        for row in reader:
            if None in row.values() or None in row:
                raise ValueError("Fila incompleta en el CSV.")
            if (row["model"] != VERSION or _text(row["ranch"]).casefold() != ranch.strip().casefold()
                    or row["comparison_status"] != "matched" or row["photo_count"] != "2"
                    or parse_girth(row["girth_cm"]) is None):
                continue
            animal = _text(row["animal_id"]).casefold()
            captured = required_date(row["captured_on"], "las fotos")
            kg, day = scale_input(row)
            pred = float(row["estimated_kg"])
            if not animal or day != captured or kg is None or not (40 <= kg <= 1300 and 40 <= pred <= 1300):
                raise ValueError(f"Referencia inválida en la línea {reader.line_num}.")
            key = captured, int(row["id"])
            if animal not in latest or key > latest[animal][0]:
                latest[animal] = key, kg, pred
    if len(latest) < 5:
        raise ValueError("Se necesitan cinco bovinos distintos con dos fotos, cinta y báscula del mismo día.")
    return np.array([(kg, pred) for _, kg, pred in latest.values()]).T


def correction(actual, estimated):
    return float(np.median(np.log(actual / estimated)))


def calibrate(csv_file, ranch, output, base=Path("model") / VERSION):
    if output.exists() or not re.fullmatch(r"field-bandas-v4-[A-Za-z0-9_-]+", output.name):
        raise ValueError("Elige una carpeta nueva con un nombre como field-bandas-v4-r01.")
    if base.name != VERSION or (base / "calibration.json").exists() or base.resolve() in output.resolve().parents:
        raise ValueError("Usa V4 general y una carpeta separada para el ajuste.")
    actual, estimated = references(csv_file, ranch)
    offset = correction(actual, estimated)
    with np.load(base / "regressor.npz", allow_pickle=False) as saved:
        arrays = dict(saved)
    arrays["size_bias"][2] += offset
    shutil.copytree(base, output, ignore=shutil.ignore_patterns("regressor.npz"))
    np.savez_compressed(output / "regressor.npz", **arrays)
    details = dict(base=VERSION, animals=len(actual), girth_factor=float(np.exp(offset)))
    (output / "calibration.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    print(output, details)
    print("Evalúa esta copia exclusivamente en otros animales del mismo rancho.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--ranch", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        calibrate(args.csv, args.ranch, args.output)
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
