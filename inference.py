"""Validación de fotos y predicción compartidas por las dos APIs."""

from base64 import b64decode
from http import HTTPStatus
from io import BytesIO
import json
from math import isfinite

from PIL import Image

from vision import Encoder
from weight_lab import Regressor, predict_weight_kg
from yolo_cow_cropper import CowDetectionError


IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
MAX_UPLOAD_BYTES = 16 * 1024 * 1024
MAX_IMAGE_PIXELS = 50_000_000
DEFAULT_PREDICTION_RUN = "field-bandas-v1"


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


def decode_photos(body: bytes, photo_limit: int = MAX_UPLOAD_BYTES) -> list[bytes]:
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
    return images


def estimate_photo(encoder: Encoder, model: Regressor, data: bytes, formats: list[str]) -> float:
    try:
        with Image.open(BytesIO(data), formats=formats) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError("La foto supera 50 megapíxeles.")
            source.load()
            return predict_weight_kg(encoder, model, source)
    except Image.DecompressionBombError as error:
        raise InvalidPhoto("La foto supera 50 megapíxeles.") from error
    except (OSError, SyntaxError, EOFError) as error:
        raise InvalidPhoto("No se pudo leer la foto. Usa JPEG, PNG o WebP.") from error
    except CowDetectionError:
        raise
    except ValueError as error:
        raise InvalidPhoto(str(error)) from error


def estimate_weight(
    encoder: Encoder, model: Regressor, images: list[bytes], formats: list[str],
) -> float:
    weights = [estimate_photo(encoder, model, data, formats) for data in images]
    if not all(isfinite(weight) for weight in weights):
        raise RuntimeError("El modelo devolvió un peso no finito.")
    return round(sum(weights) / len(weights), 1)
