"""Evaluate the released BoviScale model on labeled RGB images in ZIP files."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from inference import IMAGE_FORMATS, estimate_photo
from vision import Encoder
from weight_lab import load_regressor


FIELDS = ["dataset", "animal_id", "weight_kg", "breed", "view", "archive", "image",
          "bytes", "crc32", "estimated_kg", "error"]


def table(archive, name):
    return csv.DictReader(StringIO(archive.read(name).decode("utf-8-sig")))


def workbook_rows(archive, name):
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(archive.read(name)), read_only=True, data_only=True)
    try:
        return list(workbook.active.values)
    finally:
        workbook.close()


def sample(dataset, animal, weight, breed, view, path, archive):
    weight = float(weight)
    if not np.isfinite(weight) or weight <= 0:
        raise ValueError(f"Invalid weight for {dataset}/{animal}: {weight}")
    return {"dataset": dataset, "animal_id": str(animal), "weight_kg": weight,
            "breed": breed, "view": view, "archive": str(archive), "image": path}


def primary_samples(path):
    prefix = "Datasets_FarmBovi/repositorio de ganados/"
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for row in table(archive, prefix + "CID/cid_dataset.csv"):
            animal = row["sku"]
            for index, view in ((0, "lateral_1"), (3, "lateral_2")):
                name = f"{prefix}CID/images/{animal}/{animal}_{index}.jpg"
                yield sample("CID", animal, row["weight_in_kg"], row["breed"], view, name, path)

        for row in workbook_rows(archive, prefix + "CowDatabase/Measurements.xlsx")[1:]:
            if not isinstance(row[0], int) or not isinstance(row[1], (int, float)):
                continue
            for directory, view in (("LeftRgb", "lateral_1"), ("RightRgb", "lateral_2")):
                name = f"{prefix}CowDatabase/{directory}/{row[0]}.png"
                yield sample("CowDatabase", row[0], row[1], "Hereford", view, name, path)

        cowdb = {}
        for name in names:
            if name.startswith(prefix + "CowDB/") and "/raw/" in name and "/rgb-" in name and name.endswith(".png"):
                relative = name.removeprefix(prefix + "CowDB/").split("/")
                cowdb[(relative[0], relative[2])] = name
        for row in workbook_rows(archive, prefix + "CowDB/Manual_measurements.xlsx")[1:]:
            if not isinstance(row[0], int) or not isinstance(row[1], (int, float)):
                continue
            for side, view in (("left", "lateral_1"), ("right", "lateral_2")):
                name = cowdb.get((str(row[0]), side), f"MISSING/CowDB/{row[0]}/{side}")
                yield sample("CowDB", row[0], row[1], "Hereford", view, name, path)

        for row in workbook_rows(archive, prefix + "CowDatabase2/Database2022v2.xlsx")[5:]:
            frame, weight = row[1], row[10]
            if not isinstance(frame, int) or not isinstance(weight, (int, float)):
                continue
            for side, view in (("left", "lateral_1"), ("right", "lateral_2")):
                name = f"{prefix}CowDatabase2/{frame}/raw_data/{side}/rgb.png"
                yield sample("CowDatabase2", frame, weight, "Black Angus", view, name, path)


def multiview_samples(path, angles):
    with zipfile.ZipFile(path) as archive:
        labels = next(name for name in archive.namelist() if name.endswith("/labels.csv"))
        prefix = labels.removesuffix("labels.csv")
        for row in table(archive, labels):
            animal = int(row["cow_id"])
            for index, angle in enumerate(angles, start=1):
                name = f"{prefix}Angle{angle}/cow_{animal:04d}_angle{angle}.jpg"
                yield sample("Multi-View Cow", animal, row["weight_kg"], "", f"lateral_{index}", name, path)


def evaluate(samples, output):
    output.mkdir(parents=True, exist_ok=True)
    result_file = output / "photo_predictions.csv"
    done = set()
    if result_file.exists():
        with result_file.open(newline="", encoding="utf-8") as handle:
            done = {(row["dataset"], row["animal_id"], row["view"]) for row in csv.DictReader(handle)}
    encoder = Encoder.from_run(ROOT / "model/encoder.onnx")
    regressor = load_regressor(ROOT / "model")
    model_info = {
        "version": "field-bandas-v1", "segmentation": encoder.crop is not None,
        "weights_sha256": {name: sha256((ROOT / "model" / name).read_bytes()).hexdigest()
                           for name in ("encoder.onnx", "regressor.npz")},
    }
    model_file = output / "model.json"
    if done and (not model_file.exists() or json.loads(model_file.read_text()) != model_info):
        raise ValueError("Existing predictions refer to a different or unverified model.")
    model_file.write_text(json.dumps(model_info, indent=2), encoding="utf-8")
    grouped = defaultdict(list)
    for row in samples:
        if (row["dataset"], row["animal_id"], row["view"]) not in done:
            grouped[row["archive"]].append(row)
    cache = {}
    with result_file.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if not done:
            writer.writeheader()
        for archive_path, rows in grouped.items():
            print(f"Predicting {len(rows)} photos from {Path(archive_path).name}", flush=True)
            with zipfile.ZipFile(archive_path) as archive:
                entries = {entry.filename: entry for entry in archive.infolist()}
                rows.sort(key=lambda row: entries[row["image"]].header_offset if row["image"] in entries else -1)
                for index, row in enumerate(rows, start=1):
                    result = dict(row)
                    try:
                        entry = entries[row["image"]]
                        signature = (entry.CRC, entry.file_size)
                        result.update(bytes=entry.file_size, crc32=f"{entry.CRC:08x}")
                        if signature not in cache:
                            cache[signature] = estimate_photo(
                                encoder, regressor, archive.read(entry), list(IMAGE_FORMATS.values()),
                            )
                        result["estimated_kg"] = cache[signature]
                    except (ValueError, OSError, KeyError, RuntimeError, zipfile.BadZipFile) as error:
                        result["error"] = str(error)
                    writer.writerow(result)
                    if index % 50 == 0:
                        handle.flush()
                        print(f"  {index}/{len(rows)}", flush=True)
                handle.flush()


def statistics(rows):
    actual = np.array([row["weight_kg"] for row in rows])
    pred = np.array([row["estimated_kg"] for row in rows])
    if not len(rows):
        return {"n": 0}
    error = pred - actual
    relative = np.abs(error) / actual * 100
    hits = int(np.sum(relative <= 10 + 1e-9))
    rate = hits / len(rows)
    # Wilson interval, treating the animal-level cases as independent.
    n = len(rows)
    z = 1.95996398454
    center = (rate + z*z/(2*n)) / (1+z*z/n)
    half = z * np.sqrt(rate*(1-rate)/n + z*z/(4*n*n)) / (1+z*z/n)
    return {"n": n, "hits": hits, "within_10_pct": 100*rate, "gap_pp": 90-100*rate,
            "mae_kg": float(np.mean(np.abs(error))), "bias_kg": float(np.mean(error)),
            "mape_pct": float(np.mean(relative)), "rmse_kg": float(np.sqrt(np.mean(error**2))),
            "wilson95_pct": [100*(center-half), 100*(center+half)]}


def band(weight):
    if weight < 300:
        return "<300"
    if weight < 500:
        return "300-<500"
    if weight <= 650:
        return "500-650"
    return ">650"


def summarize(output):
    with (output / "photo_predictions.csv").open(newline="", encoding="utf-8") as handle:
        photos = list(csv.DictReader(handle))
    by_animal = defaultdict(dict)
    for row in photos:
        by_animal[(row["dataset"], row["animal_id"])][row["view"]] = row
    animal_rows = []
    for (dataset, animal), views in sorted(by_animal.items()):
        for mode, required in (("1_foto", ("lateral_1",)), ("2_fotos", ("lateral_1", "lateral_2"))):
            selected = [views.get(view) for view in required]
            weight = float(next(iter(views.values()))["weight_kg"])
            row = {"dataset": dataset, "animal_id": animal, "mode": mode,
                   "weight_kg": weight, "band": band(weight), "breed": next(iter(views.values()))["breed"]}
            if all(item is not None and item["estimated_kg"] for item in selected):
                estimate = round(sum(float(item["estimated_kg"]) for item in selected) / len(selected), 1)
                row.update(estimated_kg=estimate, signed_error_kg=estimate-weight,
                           absolute_error_pct=abs(estimate-weight)/weight*100,
                           within_10_pct=abs(estimate-weight)/weight <= 0.1+1e-12)
            animal_rows.append(row)
    fields = ["dataset", "animal_id", "mode", "weight_kg", "band", "breed",
              "estimated_kg", "signed_error_kg", "absolute_error_pct", "within_10_pct"]
    with (output / "animal_predictions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(animal_rows)
    groups = {}
    for dataset in [*sorted({row["dataset"] for row in animal_rows}), "TOTAL_sin_CowDatabase"]:
        for mode in ("1_foto", "2_fotos"):
            candidates = [row for row in animal_rows if row["mode"] == mode and (
                row["dataset"] != "CowDatabase" if dataset == "TOTAL_sin_CowDatabase" else row["dataset"] == dataset
            )]
            valid = [row for row in candidates if "estimated_kg" in row]
            groups[f"{dataset}/{mode}"] = {
                **statistics(valid), "eligible": len(candidates),
                "by_band": {label: statistics([row for row in valid if row["band"] == label])
                            for label in ("<300", "300-<500", "500-650", ">650")},
            }
    (output / "baseline_metrics.json").write_text(json.dumps(groups, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(groups, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/audit"))
    parser.add_argument("--multiview", type=Path)
    parser.add_argument("--angles", type=int, nargs=2)
    parser.add_argument("--skip-primary", action="store_true")
    args = parser.parse_args()
    samples = [] if args.skip_primary else list(primary_samples(args.archive.resolve()))
    if args.multiview:
        if not args.angles:
            parser.error("--multiview requires --angles")
        samples.extend(multiview_samples(args.multiview.resolve(), args.angles))
    evaluate(samples, args.output)
    summarize(args.output)
