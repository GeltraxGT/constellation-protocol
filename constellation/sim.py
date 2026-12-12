"""Simulation harness: constellation names vs a directory baseline.

Everything here is a simulation. Latency figures are *modelled* message
counts (one message per anchor consulted for constellation locating, one
message for a directory lookup), not measured network latency.

Churn model, applied once per tick before evaluating every service:

- ``none``: nothing moves or dies. Both systems are exact; the directory
  wins on modelled messages (1 vs k). That honest loss is kept visible.
- ``move``: a fraction of landmarks take a gaussian step each tick.
- ``death``: a fraction of landmarks die each tick and are replaced by new
  landmarks elsewhere. Existing names keep their old (now dead) anchors;
  only re-encoding would pick up the replacements.
- ``both``: movement and death together.
- In every churn mode except ``none``, services also drift slightly each
  tick, which is what makes directory snapshots go stale.

All randomness flows from ``random.Random`` seeded per call, so every
scenario is deterministic per seed.
"""

from __future__ import annotations

import math
import random

from .core import LocateResult, Node, World, encode_name, locate

CHURN_MODES = ("none", "move", "death", "both")

# Churn parameters (per tick). Tuned so 40 ticks visibly degrades both
# systems without instantly destroying either; see module docstring.
_LANDMARK_MOVE_FRACTION = 0.15
_LANDMARK_MOVE_SIGMA = 2.0
_LANDMARK_DEATH_FRACTION = 0.02
_SERVICE_DRIFT_SIGMA = 0.4


def make_world(seed, n_services: int = 60, n_landmarks: int = 12) -> World:
    """A deterministic world: landmarks ``L0..``, services ``S0..``."""
    if n_services < 0 or n_landmarks < 0:
        raise ValueError("n_services and n_landmarks must be >= 0")
    rng = random.Random(seed)
    world = World()
    for i in range(n_landmarks):
        node_id = f"L{i}"
        world.nodes[node_id] = Node(
            id=node_id,
            x=rng.uniform(0.0, world.width),
            y=rng.uniform(0.0, world.height),
            landmark=True,
        )
    for i in range(n_services):
        node_id = f"S{i}"
        world.nodes[node_id] = Node(
            id=node_id,
            x=rng.uniform(0.0, world.width),
            y=rng.uniform(0.0, world.height),
        )
    return world


class Directory:
    """Baseline: a name -> (x, y) snapshot taken at registration time.

    The snapshot never updates, so it goes stale exactly as fast as the
    service drifts away from where it registered.
    """

    def __init__(self) -> None:
        self.snapshots: dict[str, tuple[float, float]] = {}

    def register(self, world: World, target_id: str) -> None:
        target = world.nodes.get(target_id)
        if target is None:
            raise ValueError(f"unknown target: {target_id!r}")
        if not target.alive:
            raise ValueError(f"target is dead: {target_id!r}")
        self.snapshots[target_id] = (target.x, target.y)

    def register_all(self, world: World) -> None:
        """Register every alive non-landmark node (the services)."""
        for node in world.nodes.values():
            if not node.landmark and node.alive:
                self.snapshots[node.id] = (node.x, node.y)

    def locate(
        self, target_id: str, world: World, tolerance: float = 5.0
    ) -> LocateResult:
        """Succeed iff the registration snapshot is within tolerance of now."""
        if tolerance < 0:
            raise ValueError(f"tolerance must be >= 0, got {tolerance}")
        target = world.nodes.get(target_id)
        if target is None or not target.alive:
            return LocateResult(False, None, None, None, 0, 0, "target-dead")
        snapshot = self.snapshots.get(target_id)
        if snapshot is None:
            return LocateResult(False, None, None, None, 0, 0, "not-registered")
        x, y = snapshot
        error = math.hypot(x - target.x, y - target.y)
        if error <= tolerance:
            return LocateResult(True, x, y, error, 0, 0, "ok")
        return LocateResult(False, x, y, error, 0, 0, "drifted")


def _clamp(value: float, limit: float) -> float:
    return min(max(value, 0.0), limit)


def _apply_churn(world: World, churn: str, rng: random.Random, counter: list[int]) -> None:
    if churn in ("move", "both"):
        for node in world.landmarks(alive_only=True):
            if rng.random() < _LANDMARK_MOVE_FRACTION:
                node.x = _clamp(node.x + rng.gauss(0.0, _LANDMARK_MOVE_SIGMA), world.width)
                node.y = _clamp(node.y + rng.gauss(0.0, _LANDMARK_MOVE_SIGMA), world.height)
    if churn in ("death", "both"):
        # Snapshot the list: replacements added below must not die this tick.
        for node in list(world.landmarks(alive_only=True)):
            if rng.random() < _LANDMARK_DEATH_FRACTION:
                node.alive = False
                counter[0] += 1
                replacement_id = f"Lr{counter[0]}"
                world.nodes[replacement_id] = Node(
                    id=replacement_id,
                    x=rng.uniform(0.0, world.width),
                    y=rng.uniform(0.0, world.height),
                    landmark=True,
                )
    # Services drift slightly under any churn; "none" means truly static.
    for node in world.nodes.values():
        if not node.landmark and node.alive:
            node.x = _clamp(node.x + rng.gauss(0.0, _SERVICE_DRIFT_SIGMA), world.width)
            node.y = _clamp(node.y + rng.gauss(0.0, _SERVICE_DRIFT_SIGMA), world.height)


class _Tally:
    """Accumulates locate outcomes for one system across a scenario."""

    def __init__(self) -> None:
        self.attempts = 0
        self.successes = 0
        self.errors: list[float] = []
        self.anchors_used_total = 0
        self.messages_total = 0

    def record(self, result: LocateResult, messages: int) -> None:
        self.attempts += 1
        if result.success:
            self.successes += 1
        if result.error is not None:
            self.errors.append(result.error)
        self.anchors_used_total += result.anchors_used
        self.messages_total += messages

    def summary(self) -> dict:
        attempts = self.attempts
        success_rate = self.successes / attempts if attempts else 0.0
        mean_messages = self.messages_total / attempts if attempts else 0.0
        return {
            "attempts": attempts,
            "successes": self.successes,
            "success_rate": success_rate,
            # Alias: bench/results.json calls this field "success".
            "success": success_rate,
            "mean_error": (sum(self.errors) / len(self.errors)) if self.errors else None,
            "mean_anchors_used": (
                self.anchors_used_total / attempts if attempts else 0.0
            ),
            # Modelled message count, not measured network latency.
            "mean_messages": mean_messages,
            "modelled_latency_messages": mean_messages,
        }


def run_scenario(
    seed,
    churn: str,
    ticks: int = 40,
    k: int = 4,
    tolerance: float = 5.0,
) -> dict:
    """Run one churn scenario and compare constellation vs directory.

    Names are encoded and directory snapshots taken once, before any churn;
    neither system re-encodes or re-registers during the run. Every service
    is located once per tick, after that tick's churn (with ``ticks=0`` the
    untouched world is evaluated once). Deterministic per ``seed``.
    """
    if churn not in CHURN_MODES:
        raise ValueError(f"churn must be one of {CHURN_MODES}, got {churn!r}")
    if ticks < 0:
        raise ValueError(f"ticks must be >= 0, got {ticks}")
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    if tolerance < 0:
        raise ValueError(f"tolerance must be >= 0, got {tolerance}")

    world = make_world(seed)
    services = [node.id for node in world.nodes.values() if not node.landmark]
    names = {service_id: encode_name(world, service_id, k=k) for service_id in services}
    directory = Directory()
    directory.register_all(world)

    rng = random.Random(f"constellation:{seed}:{churn}")
    replacement_counter = [0]
    constellation = _Tally()
    directory_tally = _Tally()

    for _tick in range(max(ticks, 1)):
        if churn != "none" and ticks > 0:
            _apply_churn(world, churn, rng, replacement_counter)
        for service_id in services:
            result = locate(names[service_id], world, tolerance=tolerance)
            # Modelled latency: one message per surviving anchor consulted.
            constellation.record(result, messages=result.anchors_used)
            directory_result = directory.locate(service_id, world, tolerance=tolerance)
            # Modelled latency: a single directory lookup message.
            directory_tally.record(directory_result, messages=1)

    return {
        "seed": seed,
        "churn": churn,
        "ticks": ticks,
        "k": k,
        "tolerance": tolerance,
        "simulation": True,
        "latency_model": (
            "modelled message counts (constellation: one per surviving "
            "anchor; directory: one lookup), not measured network latency"
        ),
        "constellation": constellation.summary(),
        "directory": directory_tally.summary(),
    }
