import unittest

from constellation.core import encode_name, locate
from constellation.sim import Directory, make_world, run_scenario


class MakeWorldTests(unittest.TestCase):
    def test_deterministic_per_seed(self):
        a = make_world(7)
        b = make_world(7)
        self.assertEqual(
            {nid: (n.x, n.y, n.landmark) for nid, n in a.nodes.items()},
            {nid: (n.x, n.y, n.landmark) for nid, n in b.nodes.items()},
        )
        c = make_world(8)
        self.assertNotEqual(
            [(n.x, n.y) for n in a.nodes.values()],
            [(n.x, n.y) for n in c.nodes.values()],
        )

    def test_counts_and_bounds(self):
        world = make_world(1, n_services=10, n_landmarks=3)
        self.assertEqual(len(world.landmarks()), 3)
        self.assertEqual(
            len([n for n in world.nodes.values() if not n.landmark]), 10
        )
        for node in world.nodes.values():
            self.assertTrue(0.0 <= node.x <= world.width)
            self.assertTrue(0.0 <= node.y <= world.height)

    def test_negative_counts_rejected(self):
        with self.assertRaises(ValueError):
            make_world(1, n_services=-1)
        with self.assertRaises(ValueError):
            make_world(1, n_landmarks=-1)

    def test_encode_locate_round_trip_in_generated_world(self):
        world = make_world(42)
        for service_id in ("S0", "S17", "S59"):
            result = locate(encode_name(world, service_id, k=4), world)
            self.assertTrue(result.success)
            self.assertAlmostEqual(result.error, 0.0, places=7)


class DirectoryTests(unittest.TestCase):
    def test_snapshot_exact_until_service_drifts(self):
        world = make_world(3)
        directory = Directory()
        directory.register_all(world)
        fresh = directory.locate("S0", world)
        self.assertTrue(fresh.success)
        self.assertAlmostEqual(fresh.error, 0.0)

        node = world.nodes["S0"]
        world.move("S0", node.x + 20.0, node.y)
        stale = directory.locate("S0", world, tolerance=5.0)
        self.assertFalse(stale.success)
        self.assertEqual(stale.reason, "drifted")
        self.assertAlmostEqual(stale.error, 20.0)

    def test_unregistered_and_dead_and_validation(self):
        world = make_world(3)
        directory = Directory()
        self.assertEqual(
            directory.locate("S0", world).reason, "not-registered"
        )
        directory.register(world, "S0")
        world.kill("S0")
        self.assertEqual(directory.locate("S0", world).reason, "target-dead")
        with self.assertRaises(ValueError):
            directory.register(world, "nope")
        with self.assertRaises(ValueError):
            directory.locate("S1", world, tolerance=-1.0)


class RunScenarioTests(unittest.TestCase):
    def test_no_churn_both_exact_directory_cheaper(self):
        result = run_scenario(11, "none")
        self.assertEqual(result["constellation"]["success_rate"], 1.0)
        self.assertEqual(result["directory"]["success_rate"], 1.0)
        self.assertAlmostEqual(result["constellation"]["mean_error"], 0.0, places=7)
        self.assertEqual(result["constellation"]["mean_messages"], 4.0)
        self.assertEqual(result["directory"]["mean_messages"], 1.0)
        self.assertIn("modelled", result["latency_model"])

    def test_deterministic_per_seed(self):
        self.assertEqual(run_scenario(5, "both"), run_scenario(5, "both"))
        self.assertNotEqual(
            run_scenario(5, "both")["constellation"]["mean_error"],
            run_scenario(6, "both")["constellation"]["mean_error"],
        )

    def test_churn_degrades_constellation(self):
        calm = run_scenario(11, "none")["constellation"]["success_rate"]
        for churn in ("move", "death", "both"):
            degraded = run_scenario(11, churn)["constellation"]["success_rate"]
            self.assertLess(degraded, calm, churn)

    def test_death_reduces_anchors_used_and_larger_k_helps(self):
        small_k = run_scenario(11, "death", k=3)["constellation"]
        large_k = run_scenario(11, "death", k=6)["constellation"]
        self.assertLess(small_k["mean_anchors_used"], 3.0)
        self.assertGreaterEqual(
            large_k["success_rate"], small_k["success_rate"]
        )

    def test_directory_goes_stale_under_churn(self):
        result = run_scenario(11, "move")
        self.assertLess(result["directory"]["success_rate"], 1.0)
        self.assertGreater(result["directory"]["mean_error"], 0.0)

    def test_validation_errors(self):
        with self.assertRaises(ValueError):
            run_scenario(1, "explode")
        with self.assertRaises(ValueError):
            run_scenario(1, "none", ticks=-1)
        with self.assertRaises(ValueError):
            run_scenario(1, "none", k=0)
        with self.assertRaises(ValueError):
            run_scenario(1, "none", tolerance=-1.0)

    def test_zero_ticks_evaluates_untouched_world(self):
        result = run_scenario(11, "both", ticks=0)
        self.assertEqual(result["constellation"]["success_rate"], 1.0)
        self.assertEqual(result["constellation"]["attempts"], 60)


if __name__ == "__main__":
    unittest.main()
