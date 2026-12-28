"""Aislamiento del historial descargable y entrega de capturas de campo atrasadas."""

from hashlib import sha256
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time
import unittest
from uuid import uuid4

from equipo.service import create_app
from equipo.test_service import event


class FieldDownloadTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        key = secrets.token_urlsafe(32)
        self.client = create_app(
            Path(directory.name) / "campo.sqlite", sha256(key.encode()).hexdigest()
        ).test_client()
        self.admin = {"Authorization": "Bearer " + key}

    def device(self, group, download):
        result = self.client.post(
            "/api/admin/devices",
            headers=self.admin,
            json=dict(group_id=group, name="Campo", can_download=download),
        ).json
        headers = {
            "Authorization": "Bearer " + result["code"],
            "X-Campo-Install": str(uuid4()),
        }
        self.assertEqual(
            self.client.post("/api/link", headers=headers, json={}).json[
                "can_download"
            ],
            download,
        )
        return headers

    def test_snapshot_and_delayed_receipt(self):
        first, other = [
            self.client.post(
                "/api/admin/teams", headers=self.admin, json={"name": name}
            ).json["group_id"]
            for name in ("Norte", "Sur")
        ]
        writer, reader, stranger = (
            self.device(first, False),
            self.device(first, True),
            self.device(other, True),
        )
        weight = dict(event(1), tag="Arete de prueba")
        self.assertEqual(
            self.client.post("/api/events", headers=writer, json=weight).status_code,
            200,
        )
        session = str(uuid4())
        captured = dict(
            session=session,
            phase="complete",
            tag=weight["tag"],
            animal=weight["animal"],
            date=weight["date"],
            kg=weight["kg"],
            girth=None,
            estimate=342.1,
            model="Fotos V1",
            captured_at=int(time.time()) - 86400,
        )
        for _ in range(2):
            self.assertEqual(
                self.client.post("/api/live", headers=writer, json=captured).json[
                    "session"
                ],
                session,
            )
        endpoint = "/api/field/ranch"
        self.assertEqual(self.client.get(endpoint).status_code, 401)
        self.assertEqual(self.client.get(endpoint, headers=writer).status_code, 403)
        self.assertEqual(
            self.client.get(endpoint, headers=stranger).json["weights"], []
        )
        data = self.client.get(endpoint + "?group_id=" + other, headers=reader)
        self.assertEqual(data.headers["Cache-Control"], "no-store")
        self.assertEqual(data.json["group_id"], first)
        self.assertEqual(len(data.json["estimates"]), 1)
        self.assertEqual(
            data.json["estimates"][0]["animal"], data.json["weights"][0]["animal"]
        )
        self.assertNotIn("tag", data.json["weights"][0])
        self.assertNotIn("v1", data.json["weights"][0])
        self.assertNotIn("salt", data.json)
        self.assertEqual(
            self.client.get(
                "/api/admin/teams/" + first + "/live", headers=self.admin
            ).json["activity"],
            [],
        )
        self.assertEqual(
            self.client.get(
                "/api/admin/teams/" + first + "/estimates", headers=self.admin
            ).json["estimates"][0]["updated"],
            captured["captured_at"],
        )
        self.client.post(
            "/api/admin/revoke",
            headers=self.admin,
            json={
                "device_id": self.client.post(
                    "/api/link", headers=reader, json={}
                ).json["device_id"]
            },
        )
        self.assertEqual(self.client.get(endpoint, headers=reader).status_code, 401)
