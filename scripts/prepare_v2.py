"""Unifica las vistas de regresión de FarmBovi y crea una partición por individuo."""
import argparse
from collections import defaultdict, Counter
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageOps

from audit_inventory import materialize
from evaluate_baseline import band, primary_samples, multiview_samples, workbook_rows
from vision import IMAGE_SIZE, pad_rgb


BASE = Path("data/field-bandas-v2")
PREFIX = "Datasets_FarmBovi/repositorio de ganados/"
SEED = 20261221


def save_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def assign_splits(rows):
    # El 20 % de cada estrato se conserva para la comparación final. El resto
    # rota por cinco particiones de validación para elegir el regresor.
    strata = defaultdict(list)
    for row in rows:
        strata[row["dataset"], row["band"]].append(row)
    rng = np.random.default_rng(SEED)
    offset = 0
    for key in sorted(strata):
        group = strata[key]
        rng.shuffle(group)
        holdout = round(0.2 * len(group))
        for i, row in enumerate(group):
            if i < holdout:
                row.update(split="test", fold=-1)
            else:
                row.update(split="development", fold=offset % 5)
                offset += 1


def prepare(source, output, cache):
    output.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    with ZipFile(source) as outer:
        multi, = [e for e in outer.infolist() if "Multi-View Cow Image" in e.filename and e.filename.endswith(".zip")]
        nested = materialize(outer, multi, cache)
        for name in ("archive1.zip", "Cow Weight Detect.v4i.yolov8.zip"):
            materialize(outer, outer.getinfo("Datasets_FarmBovi/" + name), cache)
        cid_ids = {Path(name).parent.name for name in outer.namelist()
                   if name.startswith(PREFIX + "CID/images/") and name.endswith(".jpg")
                   and not Path(name).name.startswith("._")}
        angus = workbook_rows(outer, PREFIX + "CowDatabase2/Database2022v2.xlsx")[5:]
    samples = list(primary_samples(source)) + list(multiview_samples(nested, (1, 3)))
    rejected = []

    def reject(dataset, animal, reason, alias=""):
        rejected.append(dict(dataset=dataset, animal_id=animal, reason=reason, canonical=alias))

    for animal in sorted(cid_ids - {s["animal_id"] for s in samples if s["dataset"] == "CID"}):
        reject("CID", animal, "missing_label")
    for row in angus:
        if isinstance(row[10], (int, float)) and not isinstance(row[1], int):
            reject("CowDatabase2", row[1], "ambiguous_frame")
    by_source = defaultdict(list)
    for s in samples:
        by_source[s["archive"]].append(s)
    cases = defaultdict(dict)
    # Guardar una sola copia de cada entrada a MobileNet.
    tensors = {}
    for path, group in by_source.items():
        with ZipFile(path) as archive:
            group.sort(key=lambda s: archive.getinfo(s["image"]).header_offset)
            for index, s in enumerate(group, 1):
                data = archive.read(s["image"])
                s["sha"] = sha256(data).hexdigest()
                if s["sha"] not in tensors:
                    with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
                        if im.width * im.height > 50_000_000:
                            raise ValueError(s["image"])
                        rgb = ImageOps.exif_transpose(im).convert("RGB")
                        tensors[s["sha"]] = np.asarray(pad_rgb(rgb))
                views = cases[s["dataset"], s["animal_id"]]
                if s["view"] in views:
                    raise ValueError(f"Vista repetida: {s}")
                views[s["view"]] = s
                if index % 100 == 0 or index == len(group):
                    print(Path(path).name, index, "/", len(group), flush=True)

    rows = []
    owners = {}
    # Se da prioridad a la colección Hereford ampliada CowDB.
    for (dataset, animal), views in sorted(cases.items(), key=lambda item: (item[0][0] == "CowDatabase", item[0])):
        left, right = views["lateral_1"], views["lateral_2"]
        kg = left["weight_kg"]
        if kg != right["weight_kg"] or not 40 <= kg <= 1300:
            raise ValueError(f"Etiqueta inconsistente en {dataset}/{animal}")
        digests = [s["sha"] for s in (left, right)]
        if len(set(digests)) != 2:
            reject(dataset, animal, "repeated_view")
            continue
        overlaps = {owners[d] for d in digests if d in owners}
        if overlaps:
            if len(overlaps) != 1 or any(d not in owners for d in digests):
                raise ValueError(f"Coincidencia parcial en {dataset}/{animal}")
            existing, weight = overlaps.pop()
            if weight != kg:
                raise ValueError(f"Etiquetas contradictorias para {existing}")
            reject(dataset, animal, "same_pair_sha256", existing)
            continue
        uid = f"{dataset}/{animal}"
        for digest in digests:
            owners[digest] = uid, kg
        label_kind = "live_weight" if dataset in ("CowDB", "CowDatabase2") else "reported_kg"
        rows.append(dict(uid=uid, dataset=dataset, animal_id=animal, breed=left["breed"],
                         weight_kg=kg, band=band(kg), label_kind=label_kind, image_1=left["image"],
                         image_2=right["image"], sha256_1=digests[0], sha256_2=digests[1]))
    assign_splits(rows)
    save_csv(output / "manifest.csv", rows)
    save_csv(output / "exclusions.csv", rejected)
    pixels = np.lib.format.open_memmap(output / "rgb.npy", mode="w+", dtype=np.uint8,
                                       shape=(len(rows), 2, IMAGE_SIZE, IMAGE_SIZE, 3))
    for i, row in enumerate(rows):
        for j in range(2):
            pixels[i, j] = tensors[row[f"sha256_{j + 1}"]]
    pixels.flush()
    summary = dict(seed=SEED, pairs=len(rows), sha256_images=len(owners),
                   exclusions=Counter(r["reason"] for r in rejected),
                   split={s: Counter(row["band"] for row in rows if row["split"] == s)
                          for s in ("development", "test")})
    print(summary)
    (output / "cohort.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=BASE)
    parser.add_argument("--cache", type=Path, default=Path("data/audit/cache"))
    args = parser.parse_args()
    prepare(args.archive, args.output, args.cache)
