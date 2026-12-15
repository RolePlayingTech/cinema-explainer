import unittest
from pathlib import Path
from unittest.mock import patch

from tools import acquire, cinema, common


class AcquireAndScaffoldTests(unittest.TestCase):
    def test_ia_pd_license_detection(self):
        self.assertTrue(acquire.is_pd_ia_license("http://creativecommons.org/publicdomain/mark/1.0/"))
        self.assertTrue(acquire.is_pd_ia_license("https://creativecommons.org/publicdomain/zero/1.0/"))
        self.assertTrue(acquire.is_pd_ia_license("", ["prelinger", "movies"]))
        self.assertFalse(acquire.is_pd_ia_license("https://creativecommons.org/licenses/by-nc-nd/4.0/", ["movies"]))

    def test_search_ia_mock(self):
        mock_resp = {
            "response": {
                "docs": [
                    {
                        "identifier": "DesertVe1958",
                        "title": "Desert Venture",
                        "year": "1958",
                        "downloads": 5000,
                        "licenseurl": "https://creativecommons.org/publicdomain/zero/1.0/",
                        "collection": ["prelinger"],
                    }
                ]
            }
        }
        with patch.object(acquire, "http_get_json", return_value=mock_resp):
            rows = acquire.search_ia("desert oil", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["identifier"], "DesertVe1958")
        self.assertTrue(rows[0]["pd_verified"])

    def test_search_commons_filters_licenses(self):
        mock_resp = {
            "query": {
                "pages": {
                    "1": {
                        "title": "File:Lcamel.jpg",
                        "imageinfo": [
                            {
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Lcamel.jpg",
                                "url": "https://upload.wikimedia.org/lcamel.jpg",
                                "mime": "image/jpeg",
                                "width": 1200,
                                "height": 900,
                                "size": 200000,
                                "extmetadata": {
                                    "LicenseShortName": {"value": "Public domain"},
                                    "Artist": {"value": "<b>Unknown</b>"},
                                },
                            }
                        ],
                    },
                    "2": {
                        "title": "File:Restricted.jpg",
                        "imageinfo": [
                            {
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Restricted.jpg",
                                "url": "https://upload.wikimedia.org/r.jpg",
                                "mime": "image/jpeg",
                                "width": 1200,
                                "height": 900,
                                "size": 200000,
                                "extmetadata": {"LicenseShortName": {"value": "Fair use"}},
                            }
                        ],
                    },
                }
            }
        }
        with patch.object(acquire, "http_get_json", return_value=mock_resp):
            rows = acquire.search_commons("lawrence", "image", 5)
        by_title = {r["title"]: r for r in rows}
        self.assertTrue(by_title["File:Lcamel.jpg"]["license_ok"])
        self.assertEqual(by_title["File:Lcamel.jpg"]["artist"], "Unknown")
        self.assertFalse(by_title["File:Restricted.jpg"]["license_ok"])

    def test_ytdlp_windows_uses_node_runtime(self):
        with patch.object(common.os, "name", "nt"), patch.object(common.shutil, "which", side_effect=lambda x: f"C:/bin/{x}.exe"):
            cmd = common.ytdlp_base_cmd()
        self.assertIn("--js-runtimes", cmd)
        self.assertIn("node", cmd)

    def test_init_episode_scaffold(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            ep = Path(tmp) / "ep_demo"
            res = cinema.init_episode(ep, language="pl", channel="Test Channel", title="Demo Title")
            self.assertTrue(res["created"])
            self.assertTrue((ep / "episode_config.json").is_file())
            self.assertTrue((ep / "scripts/media_inventory.csv").is_file())
            self.assertTrue((ep / "assets/visuals/maps_gfx").is_dir())
            self.assertTrue((ep / "out").is_dir())


if __name__ == "__main__":
    unittest.main()
