"""Check label associations, duplicate metadata and annotation syntax."""

import argparse
from collections import Counter, defaultdict
import csv
from io import BytesIO
import json
import math
from pathlib import Path, PurePosixPath
import re
import zipfile

from PIL import Image


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
WEIGHT_NAME = re.compile(r"(.+)_([sr])_(\d+(?:\.\d+)?)(?:_([\d.]+))?_([MF])\.jpg", re.I)


def image_file(name):
    path = PurePosixPath(name)
    return path.suffix.lower() in IMAGE_SUFFIXES and not any(
        part.startswith("._") or part == "__MACOSX" for part in path.parts
    )


def signature(row):
    return row["crc32"], row["bytes"]


def original_stem(name):
    stem = PurePosixPath(name).name.split(".rf.")[0]
    return re.sub(r"_(jpg|jpeg|png)$", "", stem.removesuffix(".jpg"), flags=re.I).lower().replace(".", "-")


def annotation_audit(path, kind, classes, bmgf_names):
    with zipfile.ZipFile(path) as archive:
        images = [i for i in archive.infolist() if image_file(i.filename)]
        background = [i for i in images if "/backgrounds/" in i.filename]
        images = [i for i in images if i not in background]
        labels = {i.filename for i in archive.infolist() if i.filename.endswith(".txt") and "README" not in i.filename}
        expected = set()
        counts = Counter()
        splits = Counter()
        origins = defaultdict(set)
        groups = defaultdict(set)
        for entry in images:
            name = entry.filename
            split = next((part for part in PurePosixPath(name).parts if part in ("train", "valid", "test", "val")), "?")
            splits[split] += 1
            stem = original_stem(name)
            origins[stem].add(split)
            if kind == "pose":
                groups[stem.split("_mp4")[0]].add(split)
            elif kind in ("weight_polygon", "obb"):
                groups[stem.split("_")[0]].add(split)
            if stem in bmgf_names:
                counts["bmgf_name_matches"] += 1
            try:
                with Image.open(BytesIO(archive.read(entry))) as image:
                    image.verify()
            except (OSError, ValueError, SyntaxError, zipfile.BadZipFile):
                counts["invalid_images"] += 1
            label = str(PurePosixPath(name).with_suffix(".txt")).replace("/images/", "/labels/")
            if kind == "segmentation":
                label = label.replace("/labels/", "/lables/")
            expected.add(label)
            if label not in labels:
                counts["missing_labels"] += 1
                continue
            lines = [line for line in archive.read(label).decode("utf-8-sig").splitlines() if line.strip()]
            if not lines:
                counts["empty_labels"] += 1
            for line in lines:
                try:
                    values = [float(value) for value in line.split()]
                    valid = values and values[0].is_integer() and 0 <= values[0] < classes
                    valid = valid and all(math.isfinite(value) for value in values)
                    if kind == "pose":
                        valid = valid and len(values) == 65 and all(
                            0 <= v <= 1 for index, v in enumerate(values[1:], 1) if index < 5 or (index-5) % 3 != 2
                        ) and all(v in (0, 1, 2) for v in values[7::3])
                    elif kind == "obb":
                        valid = valid and len(values) == 9 and all(0 <= v <= 1 for v in values[1:])
                    else:
                        valid = valid and len(values) >= 7 and len(values) % 2 == 1
                        valid = valid and all(0 <= v <= 1 for v in values[1:])
                    if not valid:
                        counts["invalid_annotation_rows"] += 1
                    else:
                        counts["valid_annotation_rows"] += 1
                        counts[f"class_{int(values[0])}"] += 1
                    if kind == "weight_polygon":
                        match = WEIGHT_NAME.fullmatch(stem + ".jpg")
                        if match:
                            kg = float(match.group(3))
                            bins = [(120, 150), (151, 170), (171, 190), (191, 210), (211, 230)]
                            expected_class = next((i for i, (low, high) in enumerate(bins) if low <= kg <= high), None)
                            if expected_class is None:
                                counts["weight_outside_classes_rows"] += 1
                            elif values[0] != expected_class:
                                counts["weight_class_mismatch_rows"] += 1
                        else:
                            counts["unparsed_weight_rows"] += 1
                except (ValueError, IndexError):
                    counts["invalid_annotation_rows"] += 1
        for entry in background:
            try:
                with Image.open(BytesIO(archive.read(entry))) as image:
                    image.verify()
            except (OSError, ValueError, SyntaxError, zipfile.BadZipFile):
                counts["invalid_backgrounds"] += 1
        return {"images": len(images), "backgrounds": len(background), "labels": len(labels),
                "unmatched_label_files": len(labels-expected), "splits": dict(splits),
                "unique_source_stems": len(origins),
                "source_stems_in_multiple_splits": sum(len(splits) > 1 for splits in origins.values()),
                "filename_id_groups_in_multiple_splits": sum(len(splits) > 1 for splits in groups.values()),
                **counts}


def run(output):
    with (output / "inventory.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    archives = defaultdict(list)
    for row in rows:
        archives[row["archive"]].append(row)
    report = {"inventory_entries": len(rows), "archives": {}, "annotations": {}}
    for key, group in archives.items():
        photos = [row for row in group if image_file(row["path"])]
        report["archives"][key] = {
            "files": len(group), "image_files": len(photos),
            "suffix_counts": dict(Counter(PurePosixPath(row["path"]).suffix.lower() for row in group)),
        }
    big = next(group for name, group in archives.items() if name.endswith("/archive.zip"))
    bmgf_names = {original_stem(row["path"]) for row in big if row["path"].endswith(".jpg")}
    bmgf_jpg = [row for row in big if row["path"].endswith(".jpg")]
    report["bmgf"] = {
        "jpg_entries": len(bmgf_jpg), "png_entries": sum(row["path"].endswith(".png") for row in big),
        "unique_jpg_crc_size": len({signature(row) for row in bmgf_jpg}),
        "jpg_duplicate_entries": len(bmgf_jpg)-len({signature(row) for row in bmgf_jpg}),
        "batches": {},
    }
    pixel_jpg = defaultdict(set)
    pixel_masks = defaultdict(set)
    for row in big:
        name = row["path"]
        if "/Pixel/" not in name:
            continue
        if "/images/" in name and name.endswith(".jpg"):
            pixel_jpg[name.split("/images/")[0]].add(PurePosixPath(name).name)
        if "/annotations/" in name and name.endswith(".png"):
            pixel_masks[name.split("/annotations/")[0]].add(PurePosixPath(name).name.removesuffix("___fuse.png"))
    report["bmgf"]["pixel_pairs"] = {
        group.split("/Pixel/")[1]: {
            "images": len(pixel_jpg[group]), "masks": len(pixel_masks[group]),
            "missing_masks": len(pixel_jpg[group] - pixel_masks[group]),
            "orphan_masks": len(pixel_masks[group] - pixel_jpg[group]),
        }
        for group in sorted(set(pixel_jpg) | set(pixel_masks))
    }
    for batch in ("B2", "B3", "B4"):
        files = [row for row in bmgf_jpg if f"/{batch}/" in row["path"] and "/.thumbnail/" not in row["path"]]
        matches = [WEIGHT_NAME.fullmatch(PurePosixPath(row["path"]).name) for row in files]
        records = {(m[1], m[3], m[5]) for m in matches if m}
        weights = [float(item[1]) for item in records]
        report["bmgf"]["batches"][batch] = {
            "named_observation_keys": len(records), "nominal_id_tokens": len({item[0] for item in records}),
            "nominal_min_kg": min(weights), "nominal_max_kg": max(weights),
            "weight_bands": dict(Counter("<300" if w < 300 else "300-<500" if w < 500
                                         else "500-650" if w <= 650 else ">650" for w in weights)),
            "unparsed_jpg_entries": sum(m is None for m in matches),
        }
    root = archives["Datasets_FarmBovi.zip"]
    copies = next(group for name, group in archives.items() if name.endswith("/repositorio de ganados.zip"))
    root_index = {row["path"].removeprefix("Datasets_FarmBovi/"): row for row in root}
    report["repository_duplicate_files"] = sum(
        row["path"] in root_index and signature(row) == signature(root_index[row["path"]]) for row in copies
    )
    cid = next(group for name, group in archives.items() if name.endswith("/CID.zip"))
    report["cid_duplicate_files"] = sum(
        "repositorio de ganados/" + row["path"] in root_index
        and signature(row) == signature(root_index["repositorio de ganados/" + row["path"]]) for row in cid
    )
    for pattern, kind, classes in (("*archive1.zip", "segmentation", 1),
                                   ("*Cow Weight Detect*.zip", "weight_polygon", 5),
                                   ("*Cow Weight.v7*.zip", "obb", 4),
                                   ("*cow-pose*.zip", "pose", 1)):
        path = next((output/"cache").glob(pattern))
        print(f"Checking {path.name}", flush=True)
        report["annotations"][kind] = annotation_audit(path, kind, classes, bmgf_names)
        print(report["annotations"][kind], flush=True)
    (output / "label_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/audit"))
    run(parser.parse_args().output)
