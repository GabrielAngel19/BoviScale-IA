"""Representación visual para el prototipo de una sola foto."""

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

    @classmethod
    def from_run(cls, model: Path) -> "Encoder":
        metadata = model.with_name(PREPROCESSING_FILENAME)
        if not metadata.exists():
            return cls(model)
        settings = json.loads(metadata.read_text(encoding="utf-8"))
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
        image = ImageOps.pad(
            image, (IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR, color=(124, 116, 104)
        )
        pixels = (np.asarray(image, dtype=np.float32) / 255.0 - MEAN) / STD
        inputs = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
        features = self.session.run(None, {self.input_name: inputs})[0].reshape(FEATURE_COUNT)
        norm = np.linalg.norm(features)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError("No se pudieron extraer características de esta imagen.")
        return features / norm
