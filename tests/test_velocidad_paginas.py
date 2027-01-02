import sys
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import main, storage  # noqa: E402

MAX_RESPONSE_SECONDS = 1.5
HEAVY_PAGE_ROUTES = (
    "/es/",
    "/en/",
    "/es/comparativa/",
    "/en/comparison/",
    "/es/mapa/",
    "/en/map/",
)


class HeavyPagesSpeedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = str(Path(tmp.name) / "speed.sqlite")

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

    def test_heavy_pages_respond_under_1_5_seconds(self):
        self.assertEqual(len(HEAVY_PAGE_ROUTES), 6)
        for route in HEAVY_PAGE_ROUTES:
            with self.subTest(route=route):
                start = time.perf_counter()
                response = self.client.get(route)
                elapsed = time.perf_counter() - start
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/html", response.headers["content-type"])
                self.assertGreater(len(response.content), 0)
                self.assertLess(
                    elapsed,
                    MAX_RESPONSE_SECONDS,
                    f"{route} tardó {elapsed:.3f}s (umbral {MAX_RESPONSE_SECONDS}s)",
                )


if __name__ == "__main__":
    unittest.main()
