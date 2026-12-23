"""Verify decodability of RGB images in the regression candidate datasets."""

import argparse
from collections import Counter
import csv
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import zipfile

from PIL import Image


def source_dataset(name):
    path = PurePosixPath(name)
    if path.name.startswith("._"):
        return None
    if "/CID/images/" in name and path.suffix.lower() == ".jpg":
        return "CID"
    if "/CowDatabase/" in name and path.parent.name in {"LeftRgb", "RightRgb", "TopRgb"} and path.suffix == ".png":
        return "CowDatabase"
    if "/CowDB/" in name and "/raw/" in name and path.name.startswith("rgb-") and path.suffix == ".png":
        return "CowDB"
    if "/CowDatabase2/" in name and path.name == "rgb.png":
        return "CowDatabase2"
    if "/Cow_Images/Angle" in name and path.suffix.lower() == ".jpg":
        return "Multi-View Cow"
    return None


def run(outer, output):
    known = {}
    with (output / "photo_predictions.csv").open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["estimated_kg"]:
                known[(row["crc32"], int(row["bytes"]))] = "verified_inference"
    multiview = next((output / "cache").glob("*Multi-View*.zip"))
    totals = {}
    with (output / "rgb_quality.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["dataset", "archive", "image", "bytes", "crc32", "status"])
        writer.writeheader()
        for path in (outer, multiview):
            with zipfile.ZipFile(path) as archive:
                for index, entry in enumerate(archive.infolist()):
                    dataset = source_dataset(entry.filename)
                    if not dataset:
                        continue
                    counts = totals.setdefault(dataset, Counter())
                    key = (f"{entry.CRC:08x}", entry.file_size)
                    status = known.get(key)
                    if not status:
                        try:
                            with Image.open(BytesIO(archive.read(entry))) as image:
                                if image.width * image.height > 50_000_000:
                                    raise ValueError("Image exceeds 50 megapixels")
                                image.load()
                            status = "decoded"
                        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, zipfile.BadZipFile) as error:
                            status = f"failed: {type(error).__name__}: {error}"
                        known[key] = status
                    counts["files"] += 1
                    counts["readable" if not status.startswith("failed:") else "failed"] += 1
                    if entry.file_size > 8 * 1024**2:
                        counts["over_8_mib"] += 1
                    writer.writerow({"dataset": dataset, "archive": str(path), "image": entry.filename,
                                     "bytes": entry.file_size, "crc32": key[0], "status": status})
                    if index % 100 == 0:
                        handle.flush()
                print(path.name, dict(totals), flush=True)
    (output / "rgb_quality.json").write_text(json.dumps(totals, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/audit"))
    args = parser.parse_args()
    run(args.archive, args.output)
