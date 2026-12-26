import unittest
import fixture


class ExperienceHeaders(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.Sandbox()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.web = self.fixture.web
    # One fixture, isolated local mock data, no external traffic.
    def test_cache_boundaries(self):
        for name in ("experience.css", "experience.js", "loading.webp", "loading.mp4", "manrope.woff2"):
            path = "/assets/" + name + "?v=5.3.0"
            first = self.web.get(path)
            self.assertEqual(first.status_code, 200, name)
            self.assertEqual(first.headers["cache-control"], "public, max-age=31536000, immutable")
            self.assertTrue(first.headers["etag"])
            second = self.web.get(path, headers={"If-None-Match": first.headers["etag"]})
            self.assertEqual(second.status_code, 304)
            self.assertIn("immutable", second.headers["cache-control"])
        self.assertIn("must-revalidate", self.web.get("/assets/experience.js").headers["cache-control"])
        self.assertIn("must-revalidate", self.web.get("/assets/experience.js?v=old").headers["cache-control"])
        movie = self.web.get("/assets/loading.mp4?v=5.3.0", headers={"Range": "bytes=0-99"})
        self.assertEqual(movie.status_code, 206)
        self.assertEqual(len(movie.content), 100)
        self.assertIn("immutable", movie.headers["cache-control"])
        for path in ("/", "/v1/me", "/v1/ton/nfts?limit=1", "/v1/gifts", "/v1/orders", "/v1/operator/panel", "/tonconnect-manifest.json", "/assets/not-found.js?v=5.3.0"):
            self.assertEqual(self.web.get(path).headers["cache-control"], "no-store", path)
