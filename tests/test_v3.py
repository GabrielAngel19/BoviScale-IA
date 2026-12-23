"""Pruebas sin el ZIP de entrenamiento, usando el modelo local del piloto."""
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from calibrate_v3 import calibrate
from inference import estimate_weight, IMAGE_FORMATS
from pilot import comparison, export_csv, photo_path
from ranch_samples import read_ranch
from train_v3 import neighborhood, route
from vision import Encoder
from weight_lab import Regressor, Transfer, load_regressor


def photo(i):
    with BytesIO() as stream:
        Image.new("RGB", (24, 16), (i, 40, 110)).save(stream, format="PNG")
        return stream.getvalue()


def pilot_zip(path, cases, duplicate=False):
    records, files = [], {}
    with ZipFile(path, "w") as archive:
        for case, data in enumerate(cases, 1):
            row = dict(id=case, animal_id=f"r{case}", ranch="Rancho A", estimated_kg=999,
                       scale_kg=230+case, captured_on="2026-12-01", weighed_on="2026-12-01",
                       photo_count=2)
            row.update(data)
            records.append(comparison(row))
            for index in range(1, row["photo_count"]+1):
                name = photo_path(case, index, "png")
                files[case, index] = name
                archive.writestr(name, photo(1 if duplicate else case*2+index))
        archive.writestr("pesajes-piloto.csv", export_csv(records, files))


class TransferTest(unittest.TestCase):
    def test_excludes_both_views(self):
        sim = np.kron(np.eye(4), np.ones((2, 2)))
        np.testing.assert_array_equal(neighborhood(sim), np.ones(8))

    def test_route_scalar_and_batch(self):
        # Dos consultas. Una reproduce el soporte y la otra es ortogonal.
        model = Regressor(np.zeros(5), np.log(200.), 40., 1300., np.ones((5, 1)), 2,
                          Transfer(np.full(5, .1), 3., np.zeros(1), np.log(450.)))
        x = np.array([[1., 0.], [0., 1.]])
        np.testing.assert_allclose(model.predict(x), [200., 450.])
        self.assertAlmostEqual(float(model.predict(x[1])), 450.)

    def test_target_labels_unused(self):
        rng = np.random.default_rng(6)
        sim = np.eye(12)
        features = rng.random((12, 4))
        labels = np.arange(200., 206.)
        train = np.arange(6) < 4
        args = (np.array(["a"]*6), train, ~train, (8, 1.25))
        expected = route(sim, features @ features.T, labels, *args)
        labels[~train] += 500
        np.testing.assert_array_equal(route(sim, features @ features.T, labels, *args), expected)
        with self.assertRaises(ValueError):
            route(sim, sim, labels, args[0], train, train, args[-1])


class RanchTest(unittest.TestCase):
    def test_selection(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "pilot.zip"
            pilot_zip(source, [{}, {"animal_id": "R1"}, {"ranch": "B"}, {"photo_count": 1},
                               {"weighed_on": "2026-12-02"}, {"scale_kg": None, "weighed_on": None}])
            samples = read_ranch(source, "rancho a")
            self.assertEqual([(s[0], s[1]) for s in samples], [("R1", 232.)])
            self.assertEqual(samples[0][2], (photo(5), photo(6)))
            with self.assertRaises(ValueError):
                read_ranch(source, "C")

    def test_duplicate_rejected(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "pilot.zip"
            pilot_zip(source, [{}], duplicate=True)
            with self.assertRaisesRegex(ValueError, "repetida"):
                read_ranch(source, "Rancho A")

    def test_calibration_and_reload(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "pilot.zip"
            target = Path(directory) / "field-bandas-v3-r01"
            base = Path("model/field-bandas-v3")
            pilot_zip(source, [{"scale_kg": 350.} for _ in range(5)])
            calibrate(source, "Rancho A", base, target)
            encoder = Encoder.from_run(target / "encoder.onnx")
            regressor = load_regressor(target)
            self.assertEqual(estimate_weight(encoder, regressor, [photo(20), photo(21)],
                                             list(IMAGE_FORMATS.values())), 350.)
            with self.assertRaisesRegex(ValueError, "ya existe"):
                calibrate(source, "Rancho A", base, target)
