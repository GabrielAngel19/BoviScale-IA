"""Registro, desglose y compatibilidad del piloto con y sin cinta."""
from contextlib import closing
import csv
from io import BytesIO, StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

import pilot


class PilotV4Test(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "pilot.sqlite"
        self.version = "field-bandas-v4"
        model = self.db.parent / self.version
        model.mkdir()
        for filename in (pilot.ENCODER_FILENAME, pilot.REGRESSOR_FILENAME):
            (model / filename).touch()
        self.enterContext(patch.dict(os.environ, BOVISCALE_MODEL_DIR=str(model)))
        self.enterContext(patch.object(pilot.Encoder, "from_run"))
        self.enterContext(patch.object(pilot, "load_regressor"))
        result = dict(estimated_weight_kg=450., estimated_height_cm=120., estimated_girth_cm=177.5)
        self.estimate = self.enterContext(patch.object(pilot, "estimate", return_value=result))
        photo = BytesIO()
        Image.new("RGB", (16, 12), "tan").save(photo, format="PNG")
        self.photo = photo.getvalue()

    def capture(self, client, **values):
        fields = dict(model=self.version, animal_id="R1", ranch="Prueba", captured_on="2026-12-21",
                      photos=(BytesIO(self.photo), "foto.png"))
        fields.update(values)
        return client.post("/api/pilot", data=fields)

    def test_migration_preserves_cases_and_photos(self):
        with closing(pilot.open_database(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE cases (id INTEGER PRIMARY KEY, animal_id TEXT, ranch TEXT, cattle_type TEXT,
                    captured_on TEXT, notes TEXT, model TEXT, photo_count INTEGER, estimated_kg REAL,
                    scale_kg REAL, weighed_on TEXT);
                INSERT INTO cases VALUES (7, 'R1', 'Prueba', '', '2026-12-21', '', 'field-bandas-v1',
                    1, 420, 440, '2026-12-21');
                CREATE TABLE photos (case_id INTEGER REFERENCES cases(id), photo_index INTEGER,
                    extension TEXT, content BLOB, PRIMARY KEY (case_id, photo_index));
            """)
            db.execute("INSERT INTO photos VALUES (7, 1, 'png', ?)", (self.photo,))
        for _ in range(2):
            client = pilot.create_app(self.db).test_client()
            case, = client.get("/api/pilot").json["cases"]
            self.assertEqual((case["id"], case["retained"], case["girth_cm"]), (7, 1, None))
        with client.get("/api/pilot/export.zip") as response, ZipFile(BytesIO(response.data)) as archive:
            self.assertEqual(archive.read("fotos/000007-1.png"), self.photo)

    def test_filter_and_exports(self):
        client = pilot.create_app(self.db).test_client()
        first = self.capture(client, girth_cm="180.5", retain_photos="1")
        self.assertEqual(first.status_code, 201, first.json)
        self.assertEqual(self.estimate.call_args.kwargs["girth_cm"], 180.5)
        self.assertEqual(first.json["girth_cm"], 180.5)
        self.assertEqual(first.json["estimated_girth_cm"], 177.5)
        self.assertEqual(first.json["estimated_height_cm"], 120.)
        second = self.capture(client, animal_id="R2", girth_cm="", scale_kg="600", weighed_on="2026-12-21")
        self.assertEqual(second.status_code, 201, second.json)
        self.assertIsNone(self.estimate.call_args.kwargs.get("girth_cm"))
        self.assertIsNone(second.json["girth_cm"])
        url = "/api/pilot?model=" + self.version
        self.assertEqual(client.get(url + "&mode=girth").json["summary"]["pending"], 1)
        updated = client.patch(f"/api/pilot/{first.json['id']}/scale",
                               data=dict(scale_kg="460", weighed_on="2026-12-21"))
        self.assertEqual(updated.json["girth_cm"], 180.5)
        for mode, rate, count in (("all", 50., 2), ("photos", 0., 1), ("girth", 100., 1)):
            data = client.get(url + "&mode=" + mode).json
            self.assertEqual(data["selected_mode"], mode)
            self.assertEqual(len(data["cases"]), count)
            self.assertEqual(data["summary"]["within_10_pct"], rate)
            self.assertEqual([g["within_10_pct"] for g in data["by_girth"]], [0., 100.])
        exported = client.get("/api/pilot/export.csv").data
        with client.get("/api/pilot/export.zip") as response, ZipFile(BytesIO(response.data)) as archive:
            for raw in (exported, archive.read("pesajes-piloto.csv")):
                rows = csv.DictReader(StringIO(raw.decode("utf-8-sig")))
                self.assertEqual({r["animal_id"]: r["girth_cm"] for r in rows}, {"R1": "180.5", "R2": ""})

    def test_invalid_girth_is_not_silently_ignored(self):
        client = pilot.create_app(self.db).test_client()
        for value in ("69", "301", "nan", "ninguno"):
            self.assertEqual(self.capture(client, girth_cm=value).status_code, 400)
        self.assertEqual(self.capture(client, model="field-bandas-v1", girth_cm="180").status_code, 400)
        self.estimate.assert_not_called()
        self.assertEqual(self.capture(client, model="field-bandas-v1").status_code, 201)
        self.assertEqual(client.get("/api/pilot").json["by_girth"], [])
        self.assertEqual(client.get("/api/pilot?mode=girth").status_code, 400)
        self.assertEqual(client.get("/api/pilot?model=field-bandas-v4&mode=unknown").status_code, 400)
