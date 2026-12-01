"""Servicio HTTP de predicción para alojar detrás de HTTPS."""

from http import HTTPStatus
import os
from pathlib import Path
from secrets import compare_digest

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from inference import (
    DEFAULT_PREDICTION_RUN, IMAGE_FORMATS, InvalidPhoto, InvalidPredictionRequest,
    decode_photos, estimate_weight, json_body_limit,
)
from vision import Encoder
from weight_lab import ENCODER_FILENAME, load_regressor
from yolo_cow_cropper import CowDetectionError


HERE = Path(__file__).resolve().parent
REMOTE_PHOTO_LIMIT = 8 * 1024 * 1024
REMOTE_BODY_LIMIT = json_body_limit(REMOTE_PHOTO_LIMIT)


def create_app() -> Flask:
    key = os.environ.get("BOVISCALE_API_KEY", "").strip()
    if len(key) < 32 or not key.isascii() or not all(c.isalnum() or c in "-_" for c in key):
        raise RuntimeError("Configura BOVISCALE_API_KEY con un token aleatorio de al menos 32 caracteres.")
    authorization = f"Bearer {key}".encode()

    bundled_model = HERE / "model"
    default_model = bundled_model if bundled_model.is_dir() else (
        HERE.parent / "artifacts" / "boviscale" / "runs" / DEFAULT_PREDICTION_RUN
    )
    model_dir = Path(os.environ.get("BOVISCALE_MODEL_DIR", str(default_model)))
    model_version = DEFAULT_PREDICTION_RUN if model_dir.resolve() == bundled_model else model_dir.name
    encoder = Encoder.from_run(model_dir / ENCODER_FILENAME)
    model = load_regressor(model_dir)
    formats = list(IMAGE_FORMATS.values())

    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = REMOTE_BODY_LIMIT

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if model_version not in ("", "model") and all(c.isascii() and (c.isalnum() or c in "-_") for c in model_version):
            response.headers["X-BoviScale-Model-Version"] = model_version
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        response = error.get_response()
        response.data = app.json.dumps({"error": error.description})
        response.content_type = "application/json"
        return response

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.post("/api/predict")
    def predict():
        supplied = request.headers.get("Authorization", "").encode("utf-8")
        if not compare_digest(supplied, authorization):
            response = jsonify(error="Se requiere una clave válida.")
            response.headers["WWW-Authenticate"] = "Bearer"
            return response, HTTPStatus.UNAUTHORIZED
        if request.mimetype != "application/json":
            return {"error": "Usa Content-Type: application/json."}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE
        try:
            photos = decode_photos(request.get_data(cache=False), REMOTE_PHOTO_LIMIT)
            weight = estimate_weight(encoder, model, photos, formats)
        except InvalidPredictionRequest as error:
            return {"error": str(error)}, error.status
        except (InvalidPhoto, CowDetectionError) as error:
            return {"error": str(error)}, HTTPStatus.UNPROCESSABLE_ENTITY
        return {"estimated_weight_kg": weight}

    return app


if __name__ == "__main__":
    from waitress import serve

    serve(
        create_app(),
        host=os.environ.get("BOVISCALE_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8080")),
        max_request_body_size=REMOTE_BODY_LIMIT,
        threads=2,
    )
