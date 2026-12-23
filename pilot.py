"""Piloto local de BoviScale, separado del historial de FarmBovi."""

import argparse
import csv
from contextlib import closing
from datetime import date
from functools import lru_cache
from io import BytesIO, StringIO
from math import isfinite
import os
from pathlib import Path
from urllib.parse import urlsplit
import sqlite3
from statistics import mean
from tempfile import TemporaryFile
from threading import Lock
from zipfile import ZIP_DEFLATED, ZipFile

from flask import Flask, abort, request, send_file, send_from_directory
from PIL import Image
from waitress import serve
from werkzeug.exceptions import HTTPException

from inference import DEFAULT_PREDICTION_RUN, IMAGE_FORMATS, InvalidPhoto, estimate, parse_girth
from vision import Encoder
from weight_lab import ENCODER_FILENAME, REGRESSOR_FILENAME, load_regressor
from yolo_cow_cropper import CowDetectionError


WEB = Path(__file__).resolve().parent / "pilot_web"
MODEL = WEB.parent / "model"
DEFAULT_DATABASE = WEB.parent / "data" / "field-pilot.sqlite3"
PHOTO_LIMIT = 8 * 1024 * 1024
BODY_LIMIT = 2 * PHOTO_LIMIT + 64 * 1024
FORMATS = list(IMAGE_FORMATS.values())
EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY,
    animal_id TEXT NOT NULL,
    ranch TEXT NOT NULL,
    cattle_type TEXT NOT NULL,
    captured_on TEXT NOT NULL,
    notes TEXT NOT NULL,
    model TEXT NOT NULL,
    photo_count INTEGER NOT NULL CHECK (photo_count IN (1, 2)),
    girth_cm REAL CHECK (girth_cm BETWEEN 70 AND 300),
    estimated_height_cm REAL,
    estimated_girth_cm REAL,
    estimated_kg REAL NOT NULL CHECK (estimated_kg > 0),
    scale_kg REAL CHECK (scale_kg > 0),
    weighed_on TEXT,
    CHECK ((scale_kg IS NULL) = (weighed_on IS NULL))
);
CREATE TABLE IF NOT EXISTS photos (
    case_id INTEGER NOT NULL REFERENCES cases(id),
    photo_index INTEGER NOT NULL,
    extension TEXT NOT NULL,
    content BLOB NOT NULL,
    PRIMARY KEY (case_id, photo_index)
);
"""
RANGES = (
    ("<300 kg", lambda kg: kg < 300),
    ("300 a <500 kg", lambda kg: 300 <= kg < 500),
    ("500 a 650 kg", lambda kg: 500 <= kg <= 650),
    ("Más de 650 kg", lambda kg: kg > 650),
)
CSV_FIELDS = (
    "id", "ranch", "animal_id", "cattle_type", "captured_on", "model", "photo_count",
    "girth_cm", "estimated_height_cm", "estimated_girth_cm", "estimated_kg",
    "scale_kg", "weighed_on", "comparison_status", "signed_error_kg",
    "absolute_error_pct", "within_10_pct", "notes", "photo_1", "photo_2",
)


def supports_girth(model: str) -> bool:
    return model == "field-bandas-v4" or model.startswith("field-bandas-v4-")


def open_database(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def required_date(value: str, field: str) -> str:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return value
    except ValueError:
        pass
    raise ValueError(f"Indica una fecha válida para {field}.")


def scale_input(fields) -> tuple[float | None, str | None]:
    weight = fields.get("scale_kg", "").strip()
    weighed_on = fields.get("weighed_on", "").strip()
    if not weight and not weighed_on:
        return None, None
    try:
        kg = float(weight.replace(",", "."))
    except ValueError:
        kg = 0
    if not isfinite(kg) or not 0.1 <= kg <= 2500:
        raise ValueError("El peso de báscula debe estar entre 0.1 y 2,500 kg.")
    return kg, required_date(weighed_on, "el pesaje de báscula")


def field_text(fields, key: str, label: str, maximum: int = 80, required: bool = False) -> str:
    value = fields.get(key, "").strip()
    if (required and not value) or len(value) > maximum:
        raise ValueError(f"Revisa el campo {label}. Admite hasta {maximum} caracteres.")
    return value


def comparison(case: dict) -> dict:
    result = dict(case)
    result.update(signed_error_kg=None, absolute_error_pct=None, within_10_pct=None)
    if case["scale_kg"] is None:
        result["comparison_status"] = "pending"
    elif case["captured_on"] != case["weighed_on"]:
        result["comparison_status"] = "different_date"
    else:
        error = case["estimated_kg"] - case["scale_kg"]
        pct = abs(error) / case["scale_kg"] * 100
        result.update(
            comparison_status="matched",
            signed_error_kg=round(error, 3),
            absolute_error_pct=round(pct, 4),
            within_10_pct=pct <= 10 + 1e-9,
        )
    return result


def summarize(records: list[dict]) -> dict:
    matched = [case for case in records if case["comparison_status"] == "matched"]
    errors = [case["estimated_kg"] - case["scale_kg"] for case in matched]
    return {
        "total": len(records),
        "matched": len(matched),
        "pending": sum(case["comparison_status"] == "pending" for case in records),
        "different_date": sum(case["comparison_status"] == "different_date" for case in records),
        "animals": len({(case["ranch"].casefold(), case["animal_id"].casefold()) for case in matched}),
        "mae_kg": mean(abs(error) for error in errors) if errors else None,
        "bias_kg": mean(errors) if errors else None,
        "within_10_pct": mean(case["within_10_pct"] for case in matched) * 100 if matched else None,
    }


def read_records(db: sqlite3.Connection, model: str | None = None) -> list[dict]:
    query = """
        SELECT cases.*, (SELECT COUNT(*) FROM photos WHERE photos.case_id = cases.id) AS retained
        FROM cases
    """
    filters = " WHERE cases.model = ?" if model else ""
    return [comparison(dict(row)) for row in db.execute(
        query + filters + " ORDER BY id DESC", (model,) if model else (),
    )]


def by_cattle_type(cases: list[dict]) -> list[dict]:
    names = {}
    rows = {}
    for case in cases:
        label = case["cattle_type"] or "Sin indicar"
        key = label.casefold()
        names.setdefault(key, label)
        rows.setdefault(key, []).append(case)
    return [{"label": names[key], **summarize(rows[key])} for key in sorted(rows)]


def photo_path(case_id: int, index: int, extension: str) -> str:
    return f"fotos/{case_id:06d}-{index}.{extension}"


def excel_text(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_csv(records: list[dict], files: dict[tuple[int, int], str]) -> bytes:
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for case in records:
        row = {key: excel_text(value) for key, value in case.items()}
        row.update({f"photo_{i}": files.get((case["id"], i), "") for i in (1, 2)})
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8-sig")


def create_app(database: Path = DEFAULT_DATABASE, *, mobile_origin=None, mobile_login=None) -> Flask:
    trusted_hosts = ["localhost", "127.0.0.1"]
    if mobile_origin:
        url = urlsplit(mobile_origin)
        if not (mobile_login and url.scheme == "https" and url.hostname and url.hostname.endswith(".ts.net")
                and not url.username and not url.password and not url.path and not url.query and not url.fragment):
            raise ValueError("Configura el origen HTTPS de Tailscale y la cuenta autorizada.")
        trusted_hosts.append(url.hostname)
    model_dirs = {DEFAULT_PREDICTION_RUN: MODEL}
    if configured := os.environ.get("BOVISCALE_MODEL_DIR"):
        additional = Path(configured)
        if additional.resolve() != MODEL.resolve():
            if not additional.name or additional.name in model_dirs:
                raise ValueError("Usa un directorio con un nombre de versión distinto para el modelo adicional.")
            model_dirs[additional.name] = additional
    for directory in model_dirs.values():
        for filename in (ENCODER_FILENAME, REGRESSOR_FILENAME):
            if not (directory / filename).is_file():
                raise FileNotFoundError(f"Falta el archivo del modelo: {directory / filename}")
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(open_database(database)) as db, db:
        db.executescript(SCHEMA)
        # Conservar las pruebas y fotografías anteriores. Una medida ausente queda en NULL.
        db.execute("BEGIN IMMEDIATE")
        columns = {col["name"] for col in db.execute("PRAGMA table_info(cases)")}
        if "girth_cm" not in columns:
            db.execute("ALTER TABLE cases ADD COLUMN girth_cm REAL CHECK (girth_cm BETWEEN 70 AND 300)")
        if "estimated_height_cm" not in columns:
            db.execute("ALTER TABLE cases ADD COLUMN estimated_height_cm REAL")
        if "estimated_girth_cm" not in columns:
            db.execute("ALTER TABLE cases ADD COLUMN estimated_girth_cm REAL")

    app = Flask(__name__, static_folder=None)
    app.config.update(
        TRUSTED_HOSTS=trusted_hosts,
        MAX_CONTENT_LENGTH=BODY_LIMIT,
        MAX_FORM_MEMORY_SIZE=256 * 1024,
        MAX_FORM_PARTS=16,
    )
    inference_lock = Lock()

    @lru_cache(maxsize=2)
    def loaded_model(path: Path):
        return Encoder.from_run(path / ENCODER_FILENAME), load_regressor(path)

    @app.before_request
    def same_origin_mutations():
        if mobile_origin and request.headers.get("Tailscale-User-Login", "").casefold() != mobile_login.casefold():
            abort(403, "Accede con la cuenta de Tailscale autorizada.")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            fetch_site = request.headers.get("Sec-Fetch-Site")
            expected_origin = mobile_origin or request.host_url.rstrip("/")
            if (origin and origin != expected_origin) or fetch_site in {"cross-site", "same-site"}:
                abort(403, "Abre el piloto desde su dirección autorizada.")

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'; object-src 'none'"
        )
        return response

    @app.errorhandler(ValueError)
    def validation_error(error):
        return {"error": str(error)}, 422 if isinstance(error, (InvalidPhoto, CowDetectionError)) else 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error.code == 413:
            return {"error": "Puedes subir hasta dos fotos de 8 MiB cada una."}, 413
        return {"error": error.description}, error.code

    @app.get("/")
    def index():
        return send_from_directory(WEB, "index.html")

    @app.get("/assets/<name>")
    def asset(name):
        if name not in {"pilot.css", "pilot.js"}:
            abort(404)
        return send_from_directory(WEB, name)

    @app.get("/api/pilot")
    def state():
        models = list(model_dirs)
        model = request.args.get("model")
        with closing(open_database(database)) as db:
            records = read_records(db)
        known_models = list(dict.fromkeys(models + [case["model"] for case in records]))
        if model and model not in known_models:
            abort(404, "No existe esa versión en el piloto.")
        selected = model or DEFAULT_PREDICTION_RUN
        records = [case for case in records if case["model"] == selected]
        mode = request.args.get("mode", "all")
        girth_models = [name for name in known_models if supports_girth(name)]
        girth_groups = []
        if selected in girth_models:
            # La tabla por modalidad conserva ambas filas aunque se filtre el historial.
            groups = {
                "photos": [case for case in records if case["girth_cm"] is None],
                "girth": [case for case in records if case["girth_cm"] is not None],
            }
            girth_groups = [
                {"label": "Solo fotos", **summarize(groups["photos"])},
                {"label": "Fotos y cinta", **summarize(groups["girth"])},
            ]
            if mode in groups:
                records = groups[mode]
            elif mode != "all":
                abort(400, "Revisa la modalidad del piloto.")
        elif mode != "all":
            abort(400, "Esta versión solo admite fotografías.")
        matched = [case for case in records if case["comparison_status"] == "matched"]
        ranges = []
        for label, in_range in RANGES:
            subset = [case for case in matched if in_range(case["scale_kg"])]
            ranges.append({"label": label, **summarize(subset)})
        photo_groups = [
            {"label": label, **summarize([case for case in matched if case["photo_count"] == count])}
            for count, label in ((1, "Una foto"), (2, "Dos fotos"))
        ]
        return {
            "models": models, "known_models": known_models, "default_model": DEFAULT_PREDICTION_RUN,
            "girth_models": girth_models, "selected_mode": mode, "by_girth": girth_groups,
            "selected_model": selected, "cases": records, "summary": summarize(records), "ranges": ranges,
            "by_cattle_type": by_cattle_type(matched), "by_photo_count": photo_groups,
        }

    @app.post("/api/pilot")
    def create_case():
        fields = request.form
        animal = field_text(fields, "animal_id", "arete o ID", required=True)
        ranch = field_text(fields, "ranch", "rancho", required=True)
        cattle_type = field_text(fields, "cattle_type", "tipo o raza")
        notes = field_text(fields, "notes", "observaciones", maximum=300)
        captured_on = required_date(fields.get("captured_on", ""), "las fotos")
        scale_kg, weighed_on = scale_input(fields)
        model_id = fields.get("model", "")
        if model_id not in model_dirs:
            abort(404, "La versión elegida no tiene un modelo listo para predecir.")
        girth_cm = parse_girth(fields.get("girth_cm"))
        if girth_cm is not None and not supports_girth(model_id):
            raise ValueError("Esta versión solo admite fotografías. Selecciona V4 para usar la cinta.")
        uploads = [file for file in request.files.getlist("photos") if file.filename]
        if not 1 <= len(uploads) <= 2:
            raise ValueError("Selecciona una o dos fotos del mismo bovino.")
        raw = [upload.stream.read(PHOTO_LIMIT + 1) for upload in uploads]
        if any(len(data) > PHOTO_LIMIT for data in raw):
            abort(413)
        with inference_lock:
            encoder, regressor = loaded_model(model_dirs[model_id])
            result = estimate(encoder, regressor, raw, FORMATS, girth_cm=girth_cm)
        keep = fields.get("retain_photos") == "1"
        with closing(open_database(database)) as db, db:
            saved = db.execute("""
                INSERT INTO cases(animal_id, ranch, cattle_type, captured_on, notes, model, photo_count,
                                  girth_cm, estimated_height_cm, estimated_girth_cm, estimated_kg, scale_kg, weighed_on)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (animal, ranch, cattle_type, captured_on, notes, model_id, len(raw), girth_cm,
                  result.get("estimated_height_cm"), result.get("estimated_girth_cm"),
                  result["estimated_weight_kg"], scale_kg, weighed_on))
            case_id = saved.lastrowid
            if keep:
                for index, data in enumerate(raw, start=1):
                    with Image.open(BytesIO(data), formats=FORMATS) as source:
                        extension = EXTENSIONS[source.format]
                    db.execute(
                        "INSERT INTO photos(case_id, photo_index, extension, content) VALUES (?, ?, ?, ?)",
                        (case_id, index, extension, data),
                    )
            row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        return comparison(dict(row)), 201

    @app.patch("/api/pilot/<int:case_id>/scale")
    def update_scale(case_id: int):
        kg, weighed_on = scale_input(request.form)
        with closing(open_database(database)) as db, db:
            changed = db.execute(
                "UPDATE cases SET scale_kg = ?, weighed_on = ? WHERE id = ?", (kg, weighed_on, case_id),
            )
            if not changed.rowcount:
                abort(404, "No existe ese registro.")
            row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        return comparison(dict(row))

    @app.get("/api/pilot/export.csv")
    def csv_download():
        with closing(open_database(database)) as db:
            records = read_records(db)
        return send_file(BytesIO(export_csv(records, {})), mimetype="text/csv",
                         as_attachment=True, download_name="pesajes-piloto.csv")

    @app.get("/api/pilot/export.zip")
    def zip_download():
        output = TemporaryFile()
        try:
            with closing(open_database(database)) as db, ZipFile(output, "w", ZIP_DEFLATED) as export:
                db.execute("BEGIN")
                records = read_records(db)
                files = {}
                for row in db.execute("SELECT case_id, photo_index, extension, content FROM photos"):
                    path = photo_path(row["case_id"], row["photo_index"], row["extension"])
                    export.writestr(path, row["content"])
                    files[row["case_id"], row["photo_index"]] = path
                export.writestr("pesajes-piloto.csv", export_csv(records, files))
            output.seek(0)
            return send_file(output, mimetype="application/zip", as_attachment=True, download_name="boviscale-piloto.zip")
        except Exception:
            output.close()
            raise

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--tailscale-origin", help="Origen HTTPS privado del piloto detrás de Tailscale Serve.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535.")
    app = create_app(args.db, mobile_origin=args.tailscale_origin,
                     mobile_login=os.environ.get("BOVISCALE_PILOT_TAILSCALE_LOGIN"))
    print(f"BoviScale Piloto: http://127.0.0.1:{args.port}/", flush=True)
    serve(app, host="127.0.0.1", port=args.port, threads=2, max_request_body_size=BODY_LIMIT)


if __name__ == "__main__":
    main()
