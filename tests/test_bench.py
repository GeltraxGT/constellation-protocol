"""Slice B tests: bench refuse/skip paths, aggregation, CLI exit codes.

These tests must pass in a checkout without the Slice A core (the bench
and demo refuse with exit 2 rather than fabricate) and also once the core
is merged (aggregation is tested against a fake sim, never by asserting
real benchmark numbers here).
"""
import importlib.util
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench" / "run_bench.py"
CLI = ROOT / "bin" / "constellation"
SPEC = ROOT / "SPEC.md"


def load_bench_module():
    spec = importlib.util.spec_from_file_location("run_bench", BENCH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def core_present():
    return importlib.util.find_spec("constellation") is not None


class FakeSim:
    """Deterministic stand-in with the contract's run_scenario shape."""

    @staticmethod
    def run_scenario(seed, churn, ticks=40, k=4, tolerance=5.0):
        return {
            "constellation": {
                "success_rate": 0.5 + 0.01 * seed,
                "mean_error": 2.0,
                "mean_anchors_used": float(k),
                "modelled_latency": float(k),
            },
            "directory": {
                "success_rate": 0.25,
                "mean_error": 4.0,
                "modelled_latency": 1.0,
            },
        }


class TestBenchAggregation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = load_bench_module()

    def test_collect_grid_and_schema(self):
        scenarios = self.bench.collect(FakeSim)
        self.assertEqual(len(scenarios), 12)  # 4 churns x 3 k values
        self.assertEqual(
            {(s["churn"], s["k"]) for s in scenarios},
            {(c, k) for c in ("none", "move", "death", "both") for k in (3, 4, 6)},
        )
        for s in scenarios:
            self.assertEqual(set(s), {"churn", "k", "constellation", "directory"})
            for system in ("constellation", "directory"):
                self.assertEqual(
                    set(s[system]), {"success", "mean_error", "mean_messages"})
        one = scenarios[0]
        self.assertAlmostEqual(one["constellation"]["success"], 0.53)  # seeds 1..5
        self.assertEqual(one["directory"]["mean_messages"], 1.0)

    def test_build_results_schema(self):
        results = self.bench.build_results(FakeSim)
        self.assertEqual(set(results), {"generated_by", "scenarios"})
        self.assertIn("simulation", results["generated_by"])

    def test_extract_flat_shape_and_directory_default(self):
        result = {
            "constellation_success_rate": 0.9,
            "constellation_mean_error": 1.5,
            "constellation_mean_anchors_used": 3.5,
            "directory_success_rate": 0.8,
            "directory_mean_error": 2.5,
        }
        self.assertEqual(
            self.bench.extract_system(result, "constellation"),
            {"success": 0.9, "mean_error": 1.5, "mean_messages": 3.5})
        self.assertEqual(
            self.bench.extract_system(result, "directory")["mean_messages"], 1.0)

    def test_extract_refuses_to_guess(self):
        with self.assertRaises(ValueError):
            self.bench.extract_system({"constellation": {}}, "constellation")
        with self.assertRaises(ValueError):
            self.bench.extract_system(
                {"constellation": {"success_rate": 1.0}}, "constellation")


class TestRefusePaths(unittest.TestCase):
    def run_cmd(self, *args):
        return subprocess.run(
            [sys.executable, *args], cwd=ROOT,
            capture_output=True, text=True, timeout=120)

    def test_bench_refuses_without_core(self):
        if core_present():
            self.skipTest("core present; refusal path not applicable")
        proc = self.run_cmd(str(BENCH))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("refusing to fabricate", proc.stderr)
        self.assertFalse((ROOT / "bench" / "results.json").exists()
                         and proc.returncode == 0)

    def test_cli_demo_refuses_without_core(self):
        if core_present():
            self.skipTest("core present; refusal path not applicable")
        proc = self.run_cmd(str(CLI), "demo")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("refusing to fabricate", proc.stderr)

    def test_cli_bench_refuses_without_core(self):
        if core_present():
            self.skipTest("core present; refusal path not applicable")
        proc = self.run_cmd(str(CLI), "bench")
        self.assertEqual(proc.returncode, 2)

    def test_cli_usage_exit_codes(self):
        for args in ([], ["bogus"], ["demo", "extra"]):
            proc = self.run_cmd(str(CLI), *args)
            self.assertEqual(proc.returncode, 1, args)
            self.assertIn("usage:", proc.stderr)
        proc = self.run_cmd(str(CLI), "--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage:", proc.stdout)


class TestSpec(unittest.TestCase):
    def test_spec_covers_contract_topics(self):
        text = SPEC.read_text(encoding="utf-8").lower()
        for phrase in (
            "not an ietf", "name format", "multilateration",
            "landmark selection", "rotation", "churn", "re-encoding",
            "spoofing", "eclipse", "sybil", "anchor poisoning",
            "geometry dilution", "directory wins when nothing moves",
            "simulation",
        ):
            self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
