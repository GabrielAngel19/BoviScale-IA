"""Regresión de contratos de V4 sin acceder a los datasets de FarmBovi."""
import base64
import csv
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from calibrate_v4 import correction, references
from inference import parse_girth
from remote_api import create_app
from train_v4 import fit_size, robust_transfer


class TrainingTest(unittest.TestCase):
    def test_missing_measures_are_excluded(self):
        kg = np.arange(350., 357.)
        h, g = np.full(7, 122.), np.full(7, 175.)
        h[5], g[3] = np.nan, np.nan
        result = fit_size(np.eye(14), kg, np.ones(7), h, g, 1.8)
        self.assertTrue(np.isfinite(result.coefficients).all())
        np.testing.assert_array_equal(result.coefficients[6:8, 1:], 0)
        np.testing.assert_array_equal(result.coefficients[10:12, 0], 0)
        self.assertEqual(result.available.sum(), 24)

    def test_huber_and_girth_validation(self):
        x = np.zeros((12, 5))
        y = np.array([200.]*5 + [1200.])
        coef, bias = robust_transfer(x, y, np.ones(6), .005)
        self.assertTrue(np.isfinite(coef).all())
        self.assertLess(np.exp(bias), 220)
        self.assertIsNone(parse_girth(" "))
        self.assertEqual(parse_girth("182,4"), 182.4)
        for value in ("NaN", np.inf, True, -1, 301, "", {}):
            if value == "":
                self.assertIsNone(parse_girth(value))
            else:
                with self.assertRaises(ValueError):
                    parse_girth(value)

    def test_local_adjustment_one_vote_per_animal(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "cases.csv"
            values = dict(model="field-bandas-v4", ranch="Rancho", animal_id="r", estimated_kg=400,
                          scale_kg=420, photo_count=2, captured_on="2026-12-21", weighed_on="2026-12-21",
                          girth_cm=180, comparison_status="matched", id=0)
            with source.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=values)
                writer.writeheader()
                for i in range(5):
                    writer.writerow(dict(values, animal_id=f"r{i}", id=i+1))
                writer.writerow(dict(values, animal_id="R2", id=11, scale_kg=600))
                writer.writerow(dict(values, animal_id="R7", id=12, girth_cm=""))
                writer.writerow(dict(values, animal_id="R8", id=13, ranch="Otro"))
            actual, predicted = references(source, "rancho")
            self.assertEqual(len(actual), 5)
            self.assertEqual(max(actual), 600)
            self.assertAlmostEqual(np.exp(correction(actual, predicted)), 1.05)


class ApiTest(unittest.TestCase):
    def test_bundled_models(self):
        buffer = BytesIO()
        Image.new("RGB", (32, 24), "tan").save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode()
        key = "test-only-" + "x"*32
        headers = {"Authorization": "Bearer " + key}
        for version in ("v1", "v2", "v3", "v4"):
            folder = "model" if version == "v1" else "model/field-bandas-" + version
            with patch.dict(os.environ, BOVISCALE_API_KEY=key, BOVISCALE_MODEL_DIR=folder):
                client = create_app().test_client()
            def call(**metadata):
                return client.post("/api/predict", headers=headers, json=dict(images=[encoded], **metadata))
            photo = call()
            self.assertEqual(photo.status_code, 200)
            self.assertIn("estimated_weight_kg", photo.json)
            self.assertEqual(call(girth_cm="nan").status_code, 400)
            tape = call(girth_cm=181.)
            if version != "v4":
                self.assertEqual(set(photo.json), {"estimated_weight_kg"})
                self.assertEqual(tape.status_code, 400)
                continue
            self.assertEqual(tape.status_code, 200)
            self.assertEqual(photo.json["mode"], "photos")
            self.assertEqual(tape.json["mode"], "photos_and_girth")
            self.assertFalse(tape.json["girth_outside_training_range"])
            self.assertTrue(call(girth_cm=140).json["girth_outside_training_range"])
            self.assertGreater(call(girth_cm=190).json["estimated_weight_kg"], tape.json["estimated_weight_kg"])
