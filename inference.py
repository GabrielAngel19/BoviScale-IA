"""Validación de fotos y predicción compartidas por las dos APIs."""

from base64 import b64decode
from http import HTTPStatus
from io import BytesIO
import json
from math import isfinite

from PIL import Image

from vision import Encoder
from weight_lab import Regressor
from yolo_cow_cropper import CowDetectionError


IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
MAX_UPLOAD_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 50_000_000
DEFAULT_PREDICTION_RUN = "field-bandas-v1"


def parse_girth(value) -> float | None:
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
    try:
        cm = float(value)
    except (TypeError, ValueError, OverflowError):
        cm = float("nan")
    if not isfinite(cm) or not 70 <= cm <= 300:
        raise ValueError("Indica el perímetro torácico en centímetros, entre 70 y 300.")
    return cm


class InvalidPhoto(ValueError):
    pass


class InvalidPredictionRequest(ValueError):
    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


def base64_limit(photo_limit: int) -> int:
    return 4 * ((photo_limit + 2) // 3)


def json_body_limit(photo_limit: int) -> int:
    return 2 * base64_limit(photo_limit) + 1024


def decode_request(body: bytes, photo_limit: int = MAX_UPLOAD_BYTES) -> tuple[list[bytes], float | None]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise InvalidPredictionRequest(HTTPStatus.BAD_REQUEST, "Envía un JSON válido en UTF-8.") from error
    encoded = payload.get("images") if isinstance(payload, dict) else None
    if (not isinstance(encoded, list) or not 1 <= len(encoded) <= 2
            or not all(isinstance(item, str) and item for item in encoded)):
        raise InvalidPredictionRequest(
            HTTPStatus.BAD_REQUEST, 'El campo "images" debe contener una o dos imágenes en Base64.',
        )
    too_large = f"Cada foto puede pesar hasta {photo_limit // (1024 * 1024)} MiB."
    if any(len(item) > base64_limit(photo_limit) for item in encoded):
        raise InvalidPredictionRequest(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, too_large)
    try:
        images = [b64decode(item, validate=True) for item in encoded]
    except ValueError as error:
        raise InvalidPredictionRequest(
            HTTPStatus.BAD_REQUEST, "Las fotos deben estar en Base64 sin prefijo data:.",
        ) from error
    if any(len(image) > photo_limit for image in images):
        raise InvalidPredictionRequest(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, too_large)
    try:
        girth = parse_girth(payload.get("girth_cm"))
    except ValueError as error:
        raise InvalidPredictionRequest(HTTPStatus.BAD_REQUEST, str(error)) from error
    return images, girth


def decode_photos(body: bytes, photo_limit: int = MAX_UPLOAD_BYTES) -> list[bytes]:
    return decode_request(body, photo_limit)[0]


def encode_photo(encoder: Encoder, data: bytes, formats: list[str]):
    try:
        with Image.open(BytesIO(data), formats=formats) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError("La foto supera 50 megapíxeles.")
            source.load()
            return encoder.encode(source)
    except Image.DecompressionBombError as error:
        raise InvalidPhoto("La foto supera 50 megapíxeles.") from error
    except (OSError, SyntaxError, EOFError) as error:
        raise InvalidPhoto("No se pudo leer la foto. Usa JPEG, PNG o WebP.") from error
    except CowDetectionError:
        raise
    except ValueError as error:
        raise InvalidPhoto(str(error)) from error


def estimate_photo(encoder: Encoder, model: Regressor, data: bytes, formats: list[str]) -> float:
    return float(model.predict(encode_photo(encoder, data, formats)))


def estimate(
    encoder: Encoder, model: Regressor, images: list[bytes], formats: list[str], *, girth_cm=None,
) -> dict:
    girth = parse_girth(girth_cm)
    if girth is not None and model.morphometry is None:
        raise InvalidPredictionRequest(HTTPStatus.BAD_REQUEST, "Esta versión no admite perímetro torácico.")
    features = [encode_photo(encoder, data, formats) for data in images]
    weights = [float(model.predict(x, girth_cm=girth)) for x in features]
    if not all(isfinite(weight) for weight in weights):
        raise RuntimeError("El modelo devolvió un peso no finito.")
    result = dict(estimated_weight_kg=round(sum(weights) / len(weights), 1))
    if model.morphometry is not None:
        result["mode"] = "photos" if girth is None else "photos_and_girth"
        sizes = [model.dimensions(x) for x in features]
        for name, values in zip(("estimated_height_cm", "estimated_girth_cm"), zip(*sizes)):
            result[name] = round(float(sum(values)) / len(values), 1) if all(map(isfinite, values)) else None
        if girth is not None:
            lower, upper = model.morphometry.girth_range
            result["girth_outside_training_range"] = not lower <= girth <= upper
    return result


def estimate_weight(
    encoder: Encoder, model: Regressor, images: list[bytes], formats: list[str], *, girth_cm=None,
) -> float:
    return estimate(encoder, model, images, formats, girth_cm=girth_cm)["estimated_weight_kg"]
