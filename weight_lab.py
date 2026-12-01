"""Regresión de peso de BoviScale para inferencia."""
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image
from vision import Encoder

ENCODER_FILENAME = "encoder.onnx"
REGRESSOR_FILENAME = "regressor.npz"

@dataclass
class Regressor:
    coefficients: np.ndarray
    bias: float
    min_weight_kg: float
    max_weight_kg: float

    def predict(self, features: np.ndarray) -> np.ndarray:
        log_weights = features @ self.coefficients + self.bias
        return np.exp(np.clip(log_weights, np.log(self.min_weight_kg), np.log(self.max_weight_kg)))

def load_regressor(model_dir: Path) -> Regressor:
    with np.load(model_dir / REGRESSOR_FILENAME, allow_pickle=False) as saved:
        return Regressor(
            saved["coefficients"], saved["bias"].item(),
            saved["min_weight_kg"].item(), saved["max_weight_kg"].item()
        )


def predict_weight_kg(encoder: Encoder, model: Regressor, image: Image.Image) -> float:
    return float(model.predict(encoder.encode(image)))

