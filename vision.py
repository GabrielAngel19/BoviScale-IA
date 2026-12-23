"""Representación visual compartida por entrenamiento e inferencia."""

from collections.abc import Callable
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from yolo_cow_cropper import YoloCowCropper


SOURCE_SHA256 = "c0c3f76d93fa3fd6580652a45618618a220fced18babf65774ed169de0432ad5"
FEATURE_COUNT = 1280
IMAGE_SIZE = 224
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
YOLO_FILENAME = "yolov8n-seg.onnx"
PREPROCESSING_FILENAME = "preprocessing.json"
YOLO_PREPROCESSING = "yolo-cow-seg-v1"
MULTISCALE = "mobilenet-mask-v2"
HYBRID = "mobilenet-dinov2-v3"
DINO_FILENAME = "dino.onnx"


def _unit(vector):
    vector = vector.ravel()
    return vector / max(np.linalg.norm(vector), 1e-8)


def pad_rgb(image: Image.Image) -> Image.Image:
    return ImageOps.pad(image, (IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR, color=(124, 116, 104))


def input_tensor(rgb) -> np.ndarray:
    pixels = (np.asarray(rgb, dtype=np.float32) / 255.0 - MEAN) / STD
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])


def v2_features(outputs):
    """Combina la foto y su reflejo, alineando las regiones antes de promediar."""
    pooled, mask, middle, deep = outputs
    features = {"global": _unit(pooled.mean(axis=0))}
    maps = []
    foreground = []
    body_maps = []
    for layer in (middle, deep):
        aligned = (layer[0] + layer[1, :, :, ::-1]) / 2
        side = aligned.shape[-1]
        scale = mask.shape[-1] // side
        weights = mask.reshape(2, 1, side, scale, side, scale).mean(axis=(3, 5))
        # Mantener la proporción del animal dentro del encuadre.
        maps.append(_unit(np.concatenate([aligned.mean(axis=1), aligned.mean(axis=2)], axis=1)))
        foreground.append(_unit((layer * weights).mean(axis=(0, 2, 3))))
        weighted = (layer[0] * weights[0] + (layer[1] * weights[1])[:, :, ::-1]) / 2
        body_maps.append(_unit(np.concatenate([weighted.mean(axis=1), weighted.mean(axis=2)], axis=1)))
    features["spatial"] = _unit(np.concatenate(maps))
    features["silhouette"] = _unit(np.concatenate(body_maps))
    features["body"] = _unit(np.concatenate(foreground))
    features["mask"] = _unit(mask[0, 0] + mask[1, 0, :, ::-1])
    return features


def dino_features(output):
    """Descriptor global y perfiles horizontal y vertical de los 16 × 16 parches."""
    tokens = output[0, 1:].reshape(16, 16, 384)
    profile = np.concatenate([tokens.mean(axis=0), tokens.mean(axis=1)])
    return {"cls": _unit(output[0, 0]), "profile": _unit(profile)}


def prepare_encoder(source: Path, output: Path) -> None:
    import onnx

    model_bytes = source.read_bytes()
    if sha256(model_bytes).hexdigest() != SOURCE_SHA256:
        raise ValueError("Los pesos no coinciden con MobileNetV2-12 de ONNX Model Zoo.")

    model = onnx.load_model_from_string(model_bytes)
    pool = next(node for node in reversed(model.graph.node) if node.op_type == "GlobalAveragePool")
    del model.graph.output[:]
    model.graph.output.append(
        onnx.helper.make_tensor_value_info(pool.output[0], onnx.TensorProto.FLOAT, [None, FEATURE_COUNT, 1, 1])
    )
    model = onnx.utils.Extractor(model).extract_model([model.graph.input[0].name], [pool.output[0]])
    output.write_bytes(model.SerializeToString())


class Encoder:
    def __init__(self, model: Path, *, crop: Callable[[Image.Image], Image.Image] | None = None) -> None:
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.crop = crop
        self.feature_groups = None
        self.dino = None

    @classmethod
    def from_run(cls, model: Path) -> "Encoder":
        metadata = model.with_name(PREPROCESSING_FILENAME)
        if not metadata.exists():
            return cls(model)
        settings = json.loads(metadata.read_text(encoding="utf-8"))
        if settings.get("kind") in (MULTISCALE, HYBRID):
            if sha256(model.read_bytes()).hexdigest() != settings["sha256"]:
                raise ValueError(f"El codificador no coincide con {metadata}.")
            valid = {"global", "spatial", "silhouette", "body", "mask"}
            hybrid = settings["kind"] == HYBRID
            if hybrid:
                valid.update(("cls", "profile"))
            if not settings.get("groups") or not set(settings["groups"]) <= valid:
                raise ValueError(f"Grupos de características inválidos en {metadata}.")
            encoder = cls(model)
            if hybrid:
                dino = model.with_name(DINO_FILENAME)
                if sha256(dino.read_bytes()).hexdigest() != settings["dino_sha256"]:
                    raise ValueError(f"Los pesos de DINOv2 no coinciden con {metadata}.")
                encoder.dino = cls(dino)
            encoder.feature_groups = settings["groups"]
            return encoder
        if settings.get("kind") != YOLO_PREPROCESSING or settings.get("reject_multiple") is not True:
            raise ValueError(f"Preprocesamiento no admitido en {metadata}.")
        yolo = model.with_name(YOLO_FILENAME)
        if sha256(yolo.read_bytes()).hexdigest() != settings.get("sha256"):
            raise ValueError(f"Los pesos de segmentación no coinciden con {metadata}.")
        return cls(model, crop=YoloCowCropper(yolo))

    def encode(self, image: Image.Image) -> np.ndarray:
        if self.crop is None:
            image = ImageOps.exif_transpose(image).convert("RGB")
        else:
            image = self.crop(image)
        inputs = input_tensor(pad_rgb(image))
        if self.feature_groups:
            batch = np.concatenate([inputs, inputs[..., ::-1]])
            groups = v2_features(self.session.run(None, {self.input_name: batch}))
            if self.dino is not None:
                output, = self.dino.session.run(None, {self.dino.input_name: inputs})
                groups.update(dino_features(output))
            features = np.concatenate([groups[key] * scale for key, scale in self.feature_groups.items()])
            if not np.isfinite(features).all() or not features.any():
                raise ValueError("No se pudieron extraer características de esta imagen.")
            return features
        features = self.session.run(None, {self.input_name: inputs})[0].reshape(FEATURE_COUNT)
        norm = np.linalg.norm(features)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError("No se pudieron extraer características de esta imagen.")
        return features / norm
