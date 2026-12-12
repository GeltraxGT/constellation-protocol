"""Slice C demo tests: files exist, no external resources, label present."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


class DemoFiles(unittest.TestCase):
    def test_files_exist(self):
        self.assertTrue((WEB / "index.html").is_file())
        self.assertTrue((WEB / "constellation.js").is_file())
        self.assertTrue((ROOT / "index.html").is_file())

    def test_root_redirects_to_web(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("web/", html)

    def test_no_external_urls(self):
        for path in (WEB / "index.html", WEB / "constellation.js",
                     ROOT / "index.html"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"https?://", text),
                              f"external URL in {path}")
            self.assertIsNone(
                re.search(r"""(?:src|href)\s*=\s*["']//""", text),
                f"protocol-relative external resource in {path}")

    def test_simulation_label_present(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn("In-browser simulation", html)
        self.assertIn("not byte-identical", html)
        js = (WEB / "constellation.js").read_text(encoding="utf-8")
        self.assertIn("in-browser simulation", js)
        self.assertIn("not byte-identical", js)

    def test_controls_and_accessibility_hooks(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        for element_id in ("chart", "btn-encode", "btn-move", "btn-kill",
                           "btn-locate", "directory-toggle", "loading",
                           "status", "service-select"):
            self.assertIn(f'id="{element_id}"', html)
        for label in ("Encode name", "Move landmarks", "Kill a landmark",
                      "Locate", "Directory comparison"):
            self.assertIn(label, html)
        self.assertIn("prefers-reduced-motion", html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('src="constellation.js"', html)

    def test_js_mirrors_core_rules(self):
        js = (WEB / "constellation.js").read_text(encoding="utf-8")
        for token in ("encodeName", "multilaterate", "too-few-anchors",
                      "drifted", "TOLERANCE = 5.0", "prefers-reduced-motion"):
            self.assertIn(token, js)


if __name__ == "__main__":
    unittest.main()
