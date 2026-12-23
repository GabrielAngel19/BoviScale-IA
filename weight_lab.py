"""Regresión de peso de BoviScale para inferencia."""
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PIL import Image
from vision import Encoder

ENCODER_FILENAME = "encoder.onnx"
REGRESSOR_FILENAME = "regressor.npz"


def relative_distance(similarity, scales):
    """Distancia coseno relativa a la densidad de las cinco fotos más cercanas."""
    neighbors = np.argpartition(similarity, -5, axis=-1)[..., -5:]
    distances = 1 - np.take_along_axis(similarity, neighbors, axis=-1)
    return (distances / scales[neighbors]).mean(axis=-1)


@dataclass
class Transfer:
    scales: np.ndarray
    threshold: float
    coefficients: np.ndarray
    bias: float


@dataclass
class Morphometry:
    # Las columnas son log altura, log perímetro y residuo log del peso con cinta.
    coefficients: np.ndarray
    bias: np.ndarray
    available: np.ndarray
    power: float
    girth_range: np.ndarray


@dataclass
class Regressor:
    coefficients: np.ndarray
    bias: float
    min_weight_kg: float
    max_weight_kg: float
    support: np.ndarray | None = None
    degree: int = 1
    transfer: Transfer | None = None
    morphometry: Morphometry | None = None

    def dimensions(self, features: np.ndarray) -> np.ndarray:
        """Solo devuelve centímetros si hay ejemplos medidos visualmente próximos."""
        if self.morphometry is None:
            raise ValueError("Esta versión no estima medidas corporales.")
        size = self.morphometry
        sim = features[..., :self.support.shape[1]] @ self.support.T
        estimates = np.exp((sim ** self.degree) @ size.coefficients[:, :2] + size.bias[:2])
        for i in range(2):
            subset = size.available[:, i]
            distances = relative_distance(sim[..., subset], self.transfer.scales[subset])
            estimates[..., i] = np.where(distances > self.transfer.threshold, np.nan, estimates[..., i])
        return estimates

    def predict(self, features: np.ndarray, *, girth_cm=None) -> np.ndarray:
        if girth_cm is not None:
            size = self.morphometry
            if size is None:
                raise ValueError("Esta versión no admite perímetro torácico.")
            girth = np.asarray(girth_cm, dtype=float)
            if not np.all((girth >= 70) & (girth <= 300)):
                raise ValueError("Perímetro torácico fuera del intervalo admitido.")
            sim = features[..., :self.support.shape[1]] @ self.support.T
            residual = (sim ** self.degree) @ size.coefficients[:, 2] + size.bias[2]
            log_weights = size.power * np.log(girth) + residual
            return np.exp(np.clip(log_weights, np.log(self.min_weight_kg), np.log(self.max_weight_kg)))
        if self.transfer is not None:
            # V3 concatena los rasgos de V2 y el token CLS de DINOv2, en ese orden.
            cut = self.support.shape[1]
            extra, features = features[..., cut:], features[..., :cut]
        if self.support is not None:
            similarity = features @ self.support.T
            features = similarity ** self.degree
        log_weights = features @ self.coefficients + self.bias
        if self.transfer is not None:
            distance = relative_distance(similarity, self.transfer.scales)
            novel = extra @ self.transfer.coefficients + self.transfer.bias
            log_weights = np.where(distance > self.transfer.threshold, novel, log_weights)
        return np.exp(np.clip(log_weights, np.log(self.min_weight_kg), np.log(self.max_weight_kg)))


def load_regressor(model_dir: Path) -> Regressor:
    with np.load(model_dir / REGRESSOR_FILENAME, allow_pickle=False) as saved:
        transfer = None
        size = None
        if "scales" in saved:
            transfer = Transfer(saved["scales"], saved["threshold"].item(),
                                saved["transfer_coefficients"], saved["transfer_bias"].item())
        if "size_coefficients" in saved:
            size = Morphometry(saved["size_coefficients"], saved["size_bias"], saved["size_available"],
                               saved["girth_power"].item(), saved["girth_range"])
        return Regressor(
            saved["coefficients"], saved["bias"].item(),
            saved["min_weight_kg"].item(), saved["max_weight_kg"].item(),
            saved["support"] if "support" in saved else None,
            saved["degree"].item() if "degree" in saved else 1,
            transfer, size,
        )


def predict_weight_kg(encoder: Encoder, model: Regressor, image: Image.Image) -> float:
    return float(model.predict(encoder.encode(image)))

