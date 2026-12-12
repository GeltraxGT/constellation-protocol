import math
import unittest

from constellation.core import Node, World, encode_name, locate


def hand_world():
    """Four landmarks at known spots plus one service at (30, 40)."""
    world = World()
    world.nodes["L0"] = Node("L0", 0.0, 0.0, landmark=True)
    world.nodes["L1"] = Node("L1", 100.0, 0.0, landmark=True)
    world.nodes["L2"] = Node("L2", 0.0, 100.0, landmark=True)
    world.nodes["L3"] = Node("L3", 100.0, 100.0, landmark=True)
    world.nodes["S0"] = Node("S0", 30.0, 40.0)
    return world


class EncodeTests(unittest.TestCase):
    def test_anchors_sorted_by_distance_with_bearings(self):
        world = hand_world()
        name = encode_name(world, "S0", k=4)
        self.assertEqual(name.target_id, "S0")
        self.assertEqual(len(name.anchors), 4)
        distances = [d for _id, d, _b in name.anchors]
        self.assertEqual(distances, sorted(distances))
        # Nearest landmark is L0 at distance exactly 50 (3-4-5 triangle).
        self.assertEqual(name.anchors[0][0], "L0")
        self.assertAlmostEqual(name.anchors[0][1], 50.0)
        self.assertAlmostEqual(name.anchors[0][2], math.atan2(40.0, 30.0))

    def test_k_limits_anchor_count(self):
        name = encode_name(hand_world(), "S0", k=2)
        self.assertEqual(len(name.anchors), 2)

    def test_dead_landmarks_not_encoded_and_target_excluded(self):
        world = hand_world()
        world.kill("L0")
        name = encode_name(world, "S0", k=4)
        self.assertNotIn("L0", [a[0] for a in name.anchors])
        # A landmark target never anchors to itself.
        own = encode_name(world, "L1", k=4)
        self.assertNotIn("L1", [a[0] for a in own.anchors])

    def test_validation_errors(self):
        world = hand_world()
        with self.assertRaises(ValueError):
            encode_name(world, "nope")
        with self.assertRaises(ValueError):
            encode_name(world, "S0", k=0)
        world.kill("S0")
        with self.assertRaises(ValueError):
            encode_name(world, "S0")


class LocateTests(unittest.TestCase):
    def test_round_trip_exact_when_nothing_moved(self):
        world = hand_world()
        result = locate(encode_name(world, "S0", k=4), world)
        self.assertTrue(result.success)
        self.assertEqual(result.reason, "ok")
        self.assertAlmostEqual(result.error, 0.0, places=9)
        self.assertAlmostEqual(result.x, 30.0, places=9)
        self.assertAlmostEqual(result.y, 40.0, places=9)
        self.assertEqual(result.anchors_used, 4)
        self.assertEqual(result.anchors_total, 4)

    def test_landmark_death_degrades_gracefully(self):
        world = hand_world()
        name = encode_name(world, "S0", k=4)
        world.kill("L3")  # one anchor gone, three survive: still exact
        result = locate(name, world)
        self.assertTrue(result.success)
        self.assertEqual(result.anchors_used, 3)
        self.assertEqual(result.anchors_total, 4)
        self.assertAlmostEqual(result.error, 0.0, places=9)

    def test_fewer_than_three_anchors_fails_with_reason(self):
        world = hand_world()
        name = encode_name(world, "S0", k=4)
        world.kill("L2")
        world.kill("L3")
        result = locate(name, world)
        self.assertFalse(result.success)
        self.assertEqual(result.reason, "too-few-anchors")
        self.assertEqual(result.anchors_used, 2)
        self.assertIsNone(result.x)
        self.assertIsNone(result.error)

    def test_dead_target_fails_with_reason(self):
        world = hand_world()
        name = encode_name(world, "S0", k=4)
        world.kill("S0")
        result = locate(name, world)
        self.assertFalse(result.success)
        self.assertEqual(result.reason, "target-dead")

    def test_moved_landmarks_cause_drift_failure(self):
        world = hand_world()
        name = encode_name(world, "S0", k=4)
        # Every landmark shifts 20 units east: the recorded distances now
        # triangulate to a point 20 units east of the true position.
        for landmark in world.landmarks():
            world.move(landmark.id, landmark.x + 20.0, landmark.y)
        result = locate(name, world, tolerance=5.0)
        self.assertFalse(result.success)
        self.assertEqual(result.reason, "drifted")
        self.assertAlmostEqual(result.error, 20.0, places=6)
        self.assertAlmostEqual(result.x, 50.0, places=6)

    def test_small_landmark_move_within_tolerance_still_succeeds(self):
        world = hand_world()
        name = encode_name(world, "S0", k=4)
        for landmark in world.landmarks():
            world.move(landmark.id, landmark.x + 1.0, landmark.y)
        result = locate(name, world, tolerance=5.0)
        self.assertTrue(result.success)
        self.assertAlmostEqual(result.error, 1.0, places=6)

    def test_negative_tolerance_rejected(self):
        world = hand_world()
        with self.assertRaises(ValueError):
            locate(encode_name(world, "S0"), world, tolerance=-1.0)


class WorldTests(unittest.TestCase):
    def test_move_kill_revive_and_landmarks_listing(self):
        world = hand_world()
        world.move("S0", 1.0, 2.0)
        self.assertEqual((world.nodes["S0"].x, world.nodes["S0"].y), (1.0, 2.0))
        self.assertEqual(len(world.landmarks()), 4)
        world.kill("L0")
        self.assertEqual(len(world.landmarks()), 3)
        self.assertEqual(len(world.landmarks(alive_only=False)), 4)
        world.revive("L0")
        self.assertEqual(len(world.landmarks()), 4)

    def test_unknown_node_raises_key_error(self):
        world = hand_world()
        for action in (
            lambda: world.move("nope", 0.0, 0.0),
            lambda: world.kill("nope"),
            lambda: world.revive("nope"),
        ):
            with self.assertRaises(KeyError):
                action()


if __name__ == "__main__":
    unittest.main()
