"""Lectura local de pesajes de referencia del ZIP exportado por el piloto."""

import csv
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

from PIL import Image

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inference import MAX_IMAGE_PIXELS
from pilot import EXTENSIONS, PHOTO_LIMIT, photo_path, required_date, scale_input


CSV_NAME = "pesajes-piloto.csv"
CSV_LIMIT = 16 * 1024 * 1024
TOTAL_LIMIT = 512 * 1024 * 1024
REQUIRED = {
    "id", "ranch", "animal_id", "captured_on", "weighed_on", "scale_kg",
    "comparison_status", "photo_count", "photo_1", "photo_2",
}


def _text(value):
    # Revertir el prefijo que agrega pilot.excel_text al exportar el CSV.
    value = value.strip()
    return value[1:] if value.startswith(("'=", "'+", "'-", "'@")) else value


def _member(archive, name, limit):
    try:
        info = archive.getinfo(name)
    except KeyError as exc:
        raise ValueError(f"Falta {name} en el ZIP del piloto.") from exc
    if not 0 < info.file_size <= limit:
        raise ValueError(f"Tamaño inválido de {name}. El límite es {limit // 1024**2} MiB.")
    return info


def _select(archive, ranch):
    data = archive.read(_member(archive, CSV_NAME, CSV_LIMIT))
    records = csv.DictReader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = records.fieldnames or []
    if not REQUIRED.issubset(header) or len(set(header)) != len(header):
        raise ValueError("Revisa las columnas del CSV exportado por el piloto.")
    latest = {}
    case_ids = set()
    for row in records:
        if None in row or None in row.values():
            raise ValueError(f"Fila incompleta o con campos adicionales en la línea {records.line_num}.")
        if _text(row["ranch"]).casefold() != ranch.casefold():
            continue
        if row["comparison_status"] != "matched" or row["photo_count"] != "2":
            continue
        if not row["photo_1"] and not row["photo_2"]:
            continue  # El piloto permite guardar solo el pesaje.
        if not row["id"].isdecimal() or len(row["id"]) > 19:
            raise ValueError(f"ID de caso inválido en la línea {records.line_num}.")
        case = int(row["id"])
        animal = _text(row["animal_id"])
        if case < 1 or case in case_ids or not animal:
            raise ValueError(f"Revisa el ID del caso o del animal en la línea {records.line_num}.")
        case_ids.add(case)
        captured = required_date(row["captured_on"], "las fotos")
        kg, weighed = scale_input(row)
        if kg is None or not 40 <= kg <= 1300:
            raise ValueError(f"El caso {case} necesita un peso de báscula entre 40 y 1300 kg.")
        if captured != weighed:
            raise ValueError(f"Las fechas del caso {case} no coinciden con el estado matched.")
        key = animal.casefold()
        if key not in latest or (captured, case) > latest[key][:2]:
            latest[key] = (captured, case, animal, kg, row["photo_1"], row["photo_2"])
    if not latest:
        raise ValueError("No hay casos de este rancho con dos fotos conservadas y báscula del mismo día.")
    return sorted(latest.values())


def _samples(archive, ranch):
    if len(set(archive.namelist())) != len(archive.infolist()):
        raise ValueError("Hay nombres de archivo repetidos en el ZIP del piloto.")
    samples = []
    seen = set()
    total = 0
    for _, case, animal, kg, first, second in _select(archive, ranch):
        pair = []
        for index, name in enumerate((first, second), start=1):
            formats = [fmt for fmt, ext in EXTENSIONS.items() if name == photo_path(case, index, ext)]
            if not formats:
                raise ValueError(f"Ruta inválida para la foto {index} del caso {case}.")
            info = _member(archive, name, PHOTO_LIMIT)
            total += info.file_size
            if total > TOTAL_LIMIT:
                raise ValueError(f"Las fotos seleccionadas superan {TOTAL_LIMIT // 1024**2} MiB.")
            raw = archive.read(info)
            digest = sha256(raw).digest()
            if digest in seen:
                raise ValueError(f"Foto repetida en la selección de calibración ({name}).")
            seen.add(digest)
            try:
                with Image.open(BytesIO(raw), formats=formats) as image:
                    if image.width * image.height > MAX_IMAGE_PIXELS:
                        raise ValueError(f"La foto {name} supera 50 megapíxeles.")
                    image.load()
            except (Image.DecompressionBombError, OSError, SyntaxError, EOFError) as exc:
                raise ValueError(f"No se pudo leer la foto {name}.") from exc
            pair.append(raw)
        samples.append((animal, kg, (pair[0], pair[1])))
    return samples


def read_ranch(archive: Path, ranch: str) -> list[tuple[str, float, tuple[bytes, bytes]]]:
    """Devuelve ID, kg de báscula y dos fotos por animal del rancho indicado.

    Usa casos matched de cualquier versión, con dos fotos guardadas y pesaje
    del mismo día. Ignora el peso estimado. Compara el rancho y los aretes sin
    distinguir mayúsculas y conserva la última captura por animal (desempata
    por ID de caso). Rechaza pesos fuera de 40–1300 kg, archivos duplicados
    por contenido y selecciones vacías. Lee hasta 512 MiB de fotos en memoria.
    """
    if not ranch.strip():
        raise ValueError("Indica el nombre del rancho.")
    try:
        with ZipFile(archive) as source:
            return _samples(source, ranch.strip())
    except (BadZipFile, csv.Error, UnicodeDecodeError, OSError, RuntimeError) as exc:
        raise ValueError("No se pudo leer el ZIP del piloto y su CSV en UTF-8.") from exc
