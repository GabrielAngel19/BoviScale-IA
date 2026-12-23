"""Inventory dataset archives without unpacking their image trees."""

import argparse
import csv
import json
from pathlib import Path
import struct
import tarfile
import tempfile
import zipfile
import zlib


def archive_kind(name):
    lower = name.lower()
    if lower.endswith(".zip"):
        return "zip"
    if lower.endswith((".tar.gz", ".tgz", ".tar")):
        return "tar"
    return None


def materialize(container, entry, cache):
    target = cache / f"{entry.CRC:08x}-{entry.file_size}-{Path(entry.filename).name}"
    if target.is_file() and target.stat().st_size == entry.file_size:
        return target
    partial = target.with_name(target.name + ".partial")
    written = 0
    next_report = 2 * 1024**3
    with container.open(entry) as source, partial.open("wb") as output:
        while chunk := source.read(8 * 1024**2):
            output.write(chunk)
            written += len(chunk)
            if written >= next_report:
                print(f"  {written / 1024**3:.1f}/{entry.file_size / 1024**3:.1f} GiB", flush=True)
                next_report += 2 * 1024**3
    partial.replace(target)
    return target


def large_zip_directory(container, entry, cache):
    """Recover a complete ZIP central directory from a deflate suffix.

    The large embedded ZIPs have long stored DEFLATE blocks. A stored block
    discards byte alignment and the last blocks also carry the ZIP directory.
    Validate the recovered directory against the declared uncompressed length;
    this inventories metadata only, without claiming image payload integrity.
    """
    if entry.compress_type != zipfile.ZIP_DEFLATED:
        return None
    with Path(container.filename).open("rb") as stream:
        stream.seek(entry.header_offset)
        header = stream.read(30)
        name_length, extra_length = struct.unpack_from("<HH", header, 26)
        end = entry.header_offset + 30 + name_length + extra_length + entry.compress_size
        for size in (4, 16, 64):
            stream.seek(end - size * 1024**2)
            compressed = stream.read(size * 1024**2)
            for offset in range(min(512 * 1024, len(compressed) - 4)):
                length, inverse = struct.unpack_from("<HH", compressed, offset)
                if length ^ inverse != 65535 or length < 4096:
                    continue
                try:
                    decoder = zlib.decompressobj(-15)
                    suffix = decoder.decompress(b"\x00" + compressed[offset:]) + decoder.flush()
                    if not decoder.eof or decoder.unused_data or b"PK\x05\x06" not in suffix:
                        continue
                    with tempfile.TemporaryFile(dir=cache) as index:
                        start = entry.file_size - len(suffix)
                        index.seek(start)
                        index.write(suffix)
                        index.flush()
                        with zipfile.ZipFile(index) as archive:
                            if archive.start_dir < start:
                                continue
                            entries = [item for item in archive.infolist() if not item.is_dir()]
                            if any(archive_kind(item.filename) for item in entries):
                                return None
                            return entries
                except (OSError, ValueError, zlib.error, zipfile.BadZipFile):
                    continue
    return None


def inventory(root, output):
    cache = output / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    archives = []
    seen = {}
    columns = ["archive", "path", "bytes", "compressed_bytes", "crc32"]
    with (output / "inventory.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()

        def write_entries(entries, origin):
            for item in entries:
                writer.writerow({
                    "archive": origin, "path": item.filename, "bytes": item.file_size,
                    "compressed_bytes": item.compress_size, "crc32": f"{item.CRC:08x}",
                })
            handle.flush()

        def visit(path, origin, kind):
            print(f"Inspecting {origin}", flush=True)
            record = {"origin": origin, "cache_path": str(path), "kind": kind}
            archives.append(record)
            if kind == "tar":
                count = 0
                with tarfile.open(path, "r|*") as archive:
                    for item in archive:
                        if item.isfile():
                            writer.writerow({"archive": origin, "path": item.name, "bytes": item.size})
                            count += 1
                record["files"] = count
                return

            with zipfile.ZipFile(path) as archive:
                entries = [item for item in archive.infolist() if not item.is_dir()]
                record["files"] = len(entries)
                write_entries(entries, origin)
                nested = [item for item in entries if archive_kind(item.filename)]
                for item in sorted(nested, key=lambda item: item.file_size):
                    child = f"{origin}!{item.filename}"
                    signature = (item.CRC, item.file_size)
                    if signature in seen:
                        archives.append({"origin": child, "duplicate_of": seen[signature]})
                        print(f"Duplicate archive {child}", flush=True)
                        continue
                    seen[signature] = child
                    try:
                        directory = None
                        if item.file_size >= 3_000_000_000 and archive_kind(item.filename) == "zip":
                            directory = large_zip_directory(archive, item, cache)
                        if directory is not None:
                            write_entries(directory, child)
                            archives.append({"origin": child, "kind": "zip", "files": len(directory),
                                             "method": "central_directory_only"})
                            print(f"Indexed {child}: {len(directory)} files", flush=True)
                        else:
                            visit(materialize(archive, item, cache), child, archive_kind(item.filename))
                    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, RuntimeError) as error:
                        archives.append({"origin": child, "error": str(error)})
                        print(f"Error {child}: {error}", flush=True)
                    finally:
                        handle.flush()
                        (output / "archives.json").write_text(
                            json.dumps(archives, ensure_ascii=False, indent=2), encoding="utf-8",
                        )

        visit(root, root.name, "zip")
    (output / "archives.json").write_text(json.dumps(archives, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/audit"))
    args = parser.parse_args()
    inventory(args.archive.resolve(), args.output.resolve())
