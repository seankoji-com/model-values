"""Exercise the Pages build without publishing or loading the page."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SRC = ROOT / "src"


class ReportSmokeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.report = self.work / "data.json"
        self.page = self.work / "index.html"

    def run_script(self, script, *args):
        return subprocess.run(
            [sys.executable, SRC / script, *args], cwd=self.work,
            capture_output=True, text=True, timeout=30,
        )

    def build(self):
        return self.run_script("build.py", self.report, DATA / "logos.json", self.page)

    def check_report(self, report):
        points = report["benchmarks"]["coding"]["modes"]["public"]
        self.assertIsInstance(points, list)
        self.assertTrue(points, "no public coding results")
        self.assertIsInstance(report["plans"], dict)
        self.assertTrue(report["plans"])
        # The plan rows print price, tasks a month and cost per task side by side, so they must agree.
        prices = {plan["plan"]: plan["price"] for plan in report["plans"].values()}
        for p in points:
            self.assertEqual(p["price"], prices[p["plan"]], p["label"])
            self.assertAlmostEqual(p["tasks"] * p["per_task"], p["price"], delta=p["price"] * 0.02 + p["per_task"], msg=p["label"])

    def check_page(self, html):
        for token in ("__CSS__", "__BODY__", "__LOGOS__", "__DATA__", "__BUILT__"):
            self.assertNotIn(token, html, f"unresolved {token}")
        logos = json.loads((DATA / "logos.json").read_text())
        self.assertTrue(logos)
        for key in logos:
            self.assertIn(f'<symbol id="logo-{key}"', html, f"missing logo {key}")
        data = self.report.read_text().replace("</", "<\\/")
        self.assertIn(f"const DATA = {data};", html, "missing inline data")
        script = (SRC / "script.js").read_text().replace("__DATA__", data)
        self.assertIn(f"<script>\n{script}</script>", html, "missing inline report script")

    def test_report(self):
        result = self.run_script("generate.py", DATA, self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.check_report(json.loads(self.report.read_text()))
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.check_page(self.page.read_text())

    def test_empty_results_rejected(self):
        report = {"benchmarks": {"coding": {"modes": {"public": []}}}, "plans": {"a": {}}}
        with self.assertRaisesRegex(AssertionError, "no public coding results"):
            self.check_report(report)

    def test_unresolved_placeholder_rejected(self):
        with self.assertRaisesRegex(AssertionError, "unresolved __BODY__"):
            self.check_page("__BODY__")

    def test_inline_data_escapes_script_end(self):
        payload = {"label": "</script>"}
        self.report.write_text(json.dumps(payload))
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        inline = self.page.read_text().split("const DATA = ", 1)[1].split(";", 1)[0]
        self.assertIn("<\\/script>", inline)
        self.assertEqual(json.loads(inline), payload)

    def test_invalid_json_fails_build(self):
        self.report.write_text("invalid")
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("JSONDecodeError", result.stderr)
        self.assertFalse(self.page.exists())

    def test_empty_snapshots_fail_generation(self):
        for snapshot in DATA.glob("aa-coding-agents-*.json"):
            (self.work / snapshot.name).write_text('{"records":[]}')
        result = self.run_script("generate.py", self.work, self.report)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("FileNotFoundError", result.stderr)
        self.assertFalse(self.report.exists())
