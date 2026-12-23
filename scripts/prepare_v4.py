"""Asocia las dimensiones registradas en los archivos originales sin imputar faltantes."""
import argparse
import csv
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from evaluate_baseline import table, workbook_rows
from prepare_v2 import BASE, PREFIX, save_csv


V4 = Path("data/field-bandas-v4")


def prepare(archive):
    with (BASE / "manifest.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = {r["uid"]: float(r["weight_kg"]) for r in rows}
    matches = {}

    def add(uid, kg, height, girth=None):
        if uid not in expected:
            return
        if uid in matches or expected[uid] != float(kg):
            raise ValueError(f"Identificador duplicado o peso distinto para {uid}.")
        for name, value in (("altura", height), ("perímetro", girth)):
            if value is not None and not 40 <= float(value) <= 300:
                raise ValueError(f"Comprueba {name} de {uid}.")
        matches[uid] = height, girth

    with ZipFile(archive) as z:
        for r in table(z, PREFIX + "CID/cid_dataset.csv"):
            add("CID/" + r["sku"], r["weight_in_kg"], float(r["height_in_inch"]) * 2.54)
        hereford = workbook_rows(z, PREFIX + "CowDB/Manual_measurements.xlsx")
        angus = workbook_rows(z, PREFIX + "CowDatabase2/Database2022v2.xlsx")
        if ([hereford[0][i] for i in (0, 2, 10)] != ["N", "withers height", "heart girth"]
                or [angus[0][i].strip() for i in (1, 11, 14)] != ["Frame number", "Withers height", "Chest heart"]):
            raise ValueError("Las columnas de morfometría han cambiado.")
        for r in hereford[1:]:
            if isinstance(r[0], int):
                add(f"CowDB/{r[0]}", r[1], r[2], r[10])
        for r in angus[5:]:
            if isinstance(r[1], int):
                add(f"CowDatabase2/{r[1]}", r[10], r[11], r[14])
    result = []
    for r in rows:
        uid = r["uid"]
        if uid not in matches and r["dataset"] != "Multi-View Cow":
            raise ValueError(f"Falta la fila de medidas para {uid}.")
        height, girth = matches.get(uid, (None, None))
        provenance = {"CowDB": "manual_cm", "CowDatabase2": "chest_heart_assumed_cm",
                      "CID": "height_inch_only"}.get(r["dataset"], "missing")
        result.append(dict(uid=uid, split=r["split"], height_cm=height, girth_cm=girth, origin=provenance))
    V4.mkdir(exist_ok=True, parents=True)
    save_csv(V4 / "measurements.csv", result)
    for group in ("development", "test"):
        print(group, {k: sum(r["split"] == group and r[k] is not None for r in result)
                      for k in ("height_cm", "girth_cm")})


def dimensions(rows):
    with (V4 / "measurements.csv").open(encoding="utf-8", newline="") as f:
        results = list(csv.DictReader(f))
    if [(r["uid"], r["split"]) for r in results] != [(r["uid"], r["split"]) for r in rows]:
        raise ValueError("La tabla de mediciones corresponde a otra partición.")
    return tuple(np.array([float(r[key]) if r[key] else np.nan for r in results])
                 for key in ("height_cm", "girth_cm"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    prepare(parser.parse_args().archive)
