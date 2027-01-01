import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main, storage
from app.provenance import Provenance, SourcedRecord

HASH = "a" * 64
PROVENANCE = {
    "source_url": "https://www.nhtsa.gov/laws-regulations",
    "authority": "NHTSA",
    "verified_at": "2026-01-15T10:00:00Z",
    "license": "public-domain",
    "evidence_hash": HASH,
}


def record(**overrides):
    data = {"kind": "permit", "payload": {"country": "US"}, "provenance": dict(PROVENANCE)}
    if overrides:
        data["provenance"].update(overrides)
    return data


class ProvenanceTest(unittest.TestCase):
    def test_valid_provenance_accepted(self):
        prov = Provenance.model_validate(PROVENANCE)
        self.assertEqual(prov.source_url, PROVENANCE["source_url"])
        self.assertEqual(prov.evidence_hash, HASH)

    def test_missing_required_provenance_field_rejected(self):
        for field in ["source_url", "authority", "verified_at", "license", "evidence_hash"]:
            with self.subTest(field=field):
                data = record()
                del data["provenance"][field]
                with self.assertRaises(ValidationError):
                    SourcedRecord.model_validate(data)

    def test_non_official_url_rejected(self):
        for url in [
            "http://www.nhtsa.gov/laws-regulations",
            "not-a-url",
            "https://localhost/permits",
            "https://user:pass@example.gov/permits",
        ]:
            with self.subTest(url=url):
                with self.assertRaises(ValidationError):
                    Provenance.model_validate({**PROVENANCE, "source_url": url})

    def test_invalid_or_future_date_rejected(self):
        for verified_at in ["", "15/01/2026", "2026-13-40", "2026-01-15T25:00:00Z", "2099-01-01"]:
            with self.subTest(verified_at=verified_at):
                with self.assertRaises(ValidationError):
                    Provenance.model_validate({**PROVENANCE, "verified_at": verified_at})

    def test_robots_blocked_requires_declared_block_instead_of_hash(self):
        blocked = Provenance.model_validate(
            {key: value for key, value in PROVENANCE.items() if key != "evidence_hash"}
            | {"robots_blocked": True}
        )
        self.assertIsNone(blocked.evidence_hash)
        self.assertTrue(blocked.robots_blocked)
        with self.assertRaises(ValidationError):
            Provenance.model_validate({**PROVENANCE, "robots_blocked": True})
        with self.assertRaises(ValidationError):
            Provenance.model_validate({k: v for k, v in PROVENANCE.items() if k != "evidence_hash"})

    def test_invalid_hash_rejected(self):
        for evidence_hash in ["", "abc", "g" * 64, "a" * 63]:
            with self.subTest(evidence_hash=evidence_hash):
                with self.assertRaises(ValidationError):
                    Provenance.model_validate({**PROVENANCE, "evidence_hash": evidence_hash})


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = str(Path(self.tmp.name) / "db.sqlite")

    def test_storage_saves_and_lists_record(self):
        conn = storage.connect(self.db_path)
        record_id = storage.save_record(conn, record())
        rows = storage.list_records(conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], record_id)
        self.assertEqual(rows[0]["provenance"], PROVENANCE)
        self.assertEqual(rows[0]["payload"], {"country": "US"})

    def test_storage_rejects_record_without_provenance(self):
        conn = storage.connect(self.db_path)
        with self.assertRaises(ValidationError):
            storage.save_record(conn, {"kind": "permit", "payload": {}})
        with self.assertRaises(ValidationError):
            storage.save_record(conn, record(source_url="http://example.com/x"))
        self.assertEqual(storage.list_records(conn), [])

    def test_sqlite_schema_requires_provenance_columns(self):
        conn = sqlite3.connect(self.db_path)
        storage.connect(self.db_path)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO records (kind, payload, source_url) VALUES ('x', '{}', 'https://a.gov')")


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db_path = str(Path(self.tmp.name) / "api.sqlite")

        def override_conn():
            conn = storage.connect(db_path)
            try:
                yield conn
            finally:
                conn.close()

        main.app.dependency_overrides[main.get_conn] = override_conn
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_api_rejects_invalid_and_stores_valid_record(self):
        self.assertEqual(
            self.client.post("/api/v1/records", json=record(source_url="http://nhtsa.gov/x")).status_code,
            422,
        )
        self.assertEqual(
            self.client.post("/api/v1/records", json=record(verified_at="not-a-date")).status_code,
            422,
        )

        response = self.client.post("/api/v1/records", json=record())
        self.assertEqual(response.status_code, 201)

        listed = self.client.get("/api/v1/records").json()["records"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["provenance"]["source_url"], PROVENANCE["source_url"])
        self.assertEqual(listed[0]["provenance"]["verified_at"], PROVENANCE["verified_at"])


if __name__ == "__main__":
    unittest.main()
