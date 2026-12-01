"""Segmenta el bovino de la foto con un YOLOv8n-seg exportado a ONNX."""

from math import ceil, floor
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps


INPUT_SIZE = 640
COCO_CLASSES = 80
COW_CLASS = 19
MASK_CHANNELS = 32
CONFIDENCE = 0.25
NMS_IOU = 0.70
SECOND_COW_AREA = 0.35
CROP_MARGIN = 0.03
BACKGROUND_RGB = (128, 128, 128)


class CowDetectionError(ValueError):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _letterbox(image: Image.Image) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    width, height = image.size
    scale = INPUT_SIZE / max(width, height)
    resized_width = max(1, round(width * scale))
    resized_height = max(1, round(height * scale))
    left = (INPUT_SIZE - resized_width) // 2
    top = (INPUT_SIZE - resized_height) // 2
    canvas = Image.new("RGB", (INPUT_SIZE, INPUT_SIZE), (114, 114, 114))
    canvas.paste(image.resize((resized_width, resized_height), Image.Resampling.BILINEAR), (left, top))
    pixels = np.asarray(canvas, dtype=np.float32) / 255.0
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None]), (
        left, top, left + resized_width, top + resized_height,
    )


def _nms(boxes: np.ndarray, scores: np.ndarray) -> list[int]:
    areas = np.prod(boxes[:, 2:] - boxes[:, :2], axis=1)
    pending = np.argsort(-scores, kind="stable")
    kept = []
    while pending.size:
        best = pending[0]
        kept.append(int(best))
        pending = pending[1:]
        intersect_min = np.maximum(boxes[best, :2], boxes[pending, :2])
        intersect_max = np.minimum(boxes[best, 2:], boxes[pending, 2:])
        intersection = np.prod(np.maximum(0, intersect_max - intersect_min), axis=1)
        union = areas[best] + areas[pending] - intersection
        pending = pending[intersection / union <= NMS_IOU]
    return kept


def _visible_mask(
    coefficients: np.ndarray, prototypes: np.ndarray, box: np.ndarray, window: tuple[int, int, int, int],
) -> np.ndarray:
    logits = np.einsum("c,chw->hw", coefficients, prototypes)
    resized = Image.fromarray(logits).resize((INPUT_SIZE, INPUT_SIZE), Image.Resampling.BILINEAR)
    # Un logit de cero equivale a una probabilidad de máscara de 0.5.
    mask = np.asarray(resized) > 0
    left, top, right, bottom = window
    x1, y1 = np.floor(box[:2]).astype(int)
    x2, y2 = np.ceil(box[2:]).astype(int)
    mask[:y1, :] = False
    mask[y2:, :] = False
    mask[:, :x1] = False
    mask[:, x2:] = False
    return mask[top:bottom, left:right]


def _masked_crop(
    image: Image.Image, mask: np.ndarray, box: np.ndarray, window: tuple[int, int, int, int],
) -> Image.Image:
    left, top, _, _ = window
    mask_height, mask_width = mask.shape
    scale_x, scale_y = mask_width / image.width, mask_height / image.height
    x1, y1, x2, y2 = box
    margin_x, margin_y = (x2 - x1) * CROP_MARGIN, (y2 - y1) * CROP_MARGIN
    crop_box = (
        max(0, floor((x1 - margin_x - left) / scale_x)),
        max(0, floor((y1 - margin_y - top) / scale_y)),
        min(image.width, ceil((x2 + margin_x - left) / scale_x)),
        min(image.height, ceil((y2 + margin_y - top) / scale_y)),
    )
    crop = image.crop(crop_box)
    # Proyecta solo el área del recorte para evitar una máscara del tamaño de la foto original.
    cropped_mask = Image.fromarray(mask.astype(np.uint8) * 255).resize(
        crop.size, Image.Resampling.NEAREST,
        box=(crop_box[0] * scale_x, crop_box[1] * scale_y,
             min(mask_width, crop_box[2] * scale_x), min(mask_height, crop_box[3] * scale_y)),
    )
    return Image.composite(crop, Image.new("RGB", crop.size, BACKGROUND_RGB), cropped_mask)


class YoloCowCropper:
    def __init__(self, model_path: Path | str, *, reject_multiple: bool = True) -> None:
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        model_input, *extra_inputs = self.session.get_inputs()
        outputs = {len(output.shape): output for output in self.session.get_outputs()}
        if (
            extra_inputs or model_input.shape != [1, 3, INPUT_SIZE, INPUT_SIZE]
            or model_input.type != "tensor(float)" or set(outputs) != {3, 4}
            or outputs[3].shape[:2] != [1, 4 + COCO_CLASSES + MASK_CHANNELS]
            or outputs[4].shape[:2] != [1, MASK_CHANNELS]
        ):
            raise ValueError("Se requiere un YOLOv8n-seg COCO ONNX de 640 × 640 sin NMS incorporado.")
        self.input_name = model_input.name
        self.output_names = [outputs[3].name, outputs[4].name]
        self.reject_multiple = reject_multiple

    def crop(self, image: Image.Image) -> Image.Image:
        image = ImageOps.exif_transpose(image)
        if image.mode != "RGB":
            image = image.convert("RGB")
        pixels, window = _letterbox(image)
        detections, prototypes = self.session.run(self.output_names, {self.input_name: pixels})
        rows = detections[0].T
        class_scores = rows[:, 4:4 + COCO_CLASSES]
        cow_scores = class_scores[:, COW_CLASS]
        candidate = (class_scores.argmax(axis=1) == COW_CLASS) & (cow_scores >= CONFIDENCE)
        rows, cow_scores = rows[candidate], cow_scores[candidate]
        boxes = np.concatenate((rows[:, :2] - rows[:, 2:4] / 2, rows[:, :2] + rows[:, 2:4] / 2), axis=1)
        left, top, right, bottom = window
        boxes[:, ::2] = boxes[:, ::2].clip(left, right)
        boxes[:, 1::2] = boxes[:, 1::2].clip(top, bottom)
        valid = (boxes[:, 2:] > boxes[:, :2]).all(axis=1) & np.isfinite(rows).all(axis=1)
        boxes, rows, cow_scores = boxes[valid], rows[valid], cow_scores[valid]

        main_mask, main_box = None, None
        largest_area, second_area = 0, 0
        for index in _nms(boxes, cow_scores):
            mask = _visible_mask(rows[index, 4 + COCO_CLASSES:], prototypes[0], boxes[index], window)
            area = np.count_nonzero(mask)
            if area > largest_area:
                main_mask, main_box = mask, boxes[index]
                largest_area, second_area = area, largest_area
            else:
                second_area = max(second_area, area)
        if main_mask is None:
            raise CowDetectionError("no_cow", "No se detectó un bovino claro. Toma otra foto lateral del animal.")
        if self.reject_multiple and second_area > SECOND_COW_AREA * largest_area:
            raise CowDetectionError(
                "multiple_cows", "Se detectó más de un bovino en el encuadre. Toma otra foto con un solo animal.",
            )
        return _masked_crop(image, main_mask, main_box, window)

    __call__ = crop
