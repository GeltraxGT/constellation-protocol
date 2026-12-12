"""Core of the Constellation Protocol (simulation).

A service's name is its constellation: distances (and advisory bearings) to
its k nearest landmark nodes, not an address. Locating a name means
multilaterating from the surviving landmarks' *current* positions using the
distances recorded when the name was encoded. If landmarks have moved since
encoding, the estimate drifts; if fewer than three anchors survive, locating
fails outright. That fragility is the point of the simulation and is reported
honestly in :class:`LocateResult` rather than hidden.

Python standard library only. All coordinates are in abstract world units.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Node:
    """A node in the simulated world (a service, or a landmark if flagged)."""

    id: str
    x: float
    y: float
    landmark: bool = False
    alive: bool = True


@dataclass
class World:
    """A rectangular simulated world holding nodes by id."""

    nodes: dict[str, Node] = field(default_factory=dict)
    width: float = 100.0
    height: float = 100.0

    def landmarks(self, alive_only: bool = True) -> list[Node]:
        """Landmark nodes, by default only the ones still alive."""
        return [
            node
            for node in self.nodes.values()
            if node.landmark and (node.alive or not alive_only)
        ]

    def _get(self, node_id: str) -> Node:
        try:
            return self.nodes[node_id]
        except KeyError:
            raise KeyError(f"unknown node: {node_id!r}") from None

    def move(self, node_id: str, x: float, y: float) -> None:
        node = self._get(node_id)
        node.x = float(x)
        node.y = float(y)

    def kill(self, node_id: str) -> None:
        self._get(node_id).alive = False

    def revive(self, node_id: str) -> None:
        self._get(node_id).alive = True


@dataclass(frozen=True)
class ConstellationName:
    """A name: distances/bearings from a target to its landmark anchors.

    ``anchors`` is a tuple of ``(landmark_id, distance, bearing_radians)``
    sorted by distance ascending. Bearing is the direction of the target as
    seen from the landmark (``atan2(ty - ly, tx - lx)``) at encode time. It is
    advisory only; locating uses distances as the primary signal.
    """

    target_id: str
    anchors: tuple[tuple[str, float, float], ...]


@dataclass(frozen=True)
class LocateResult:
    """Outcome of a locate attempt.

    ``reason`` is one of ``"ok"``, ``"target-dead"``, ``"too-few-anchors"``
    or ``"drifted"`` for constellation locating (the directory baseline in
    ``sim.py`` may also report ``"not-registered"``). ``x``/``y``/``error``
    are ``None`` when no estimate could be produced at all.
    """

    success: bool
    x: float | None
    y: float | None
    error: float | None
    anchors_used: int
    anchors_total: int
    reason: str


def encode_name(world: World, target_id: str, k: int = 4) -> ConstellationName:
    """Encode ``target_id`` as distances/bearings to its k nearest landmarks.

    Only alive landmarks are eligible, and the target itself is excluded even
    if it is a landmark. If fewer than k landmarks are available, the name
    simply carries as many anchors as exist (locating will then fail with
    ``"too-few-anchors"`` if that is under three).

    Raises ``ValueError`` for an unknown or dead target, or ``k < 1``.
    """
    if k < 1:
        raise ValueError(f"k must be >= 1, got {k}")
    target = world.nodes.get(target_id)
    if target is None:
        raise ValueError(f"unknown target: {target_id!r}")
    if not target.alive:
        raise ValueError(f"target is dead: {target_id!r}")

    candidates = []
    for node in world.landmarks(alive_only=True):
        if node.id == target_id:
            continue
        dx = target.x - node.x
        dy = target.y - node.y
        candidates.append((math.hypot(dx, dy), node.id, math.atan2(dy, dx)))
    # Sort by distance, then id, so encoding is deterministic on ties.
    candidates.sort(key=lambda item: (item[0], item[1]))
    anchors = tuple(
        (landmark_id, distance, bearing)
        for distance, landmark_id, bearing in candidates[:k]
    )
    return ConstellationName(target_id=target_id, anchors=anchors)


def _linearised_estimate(
    points: list[tuple[float, float, float]],
) -> tuple[float, float] | None:
    """Least-squares multilateration from (x, y, distance) anchor points.

    Subtracting the reference anchor's circle equation from each other
    anchor's linearises the system; the resulting 2x2 normal equations are
    solved directly. Returns ``None`` if the geometry is degenerate (e.g.
    all surviving anchors collinear) for every choice of reference anchor.
    """
    for ref in range(len(points)):
        x0, y0, d0 = points[ref]
        # Normal equations A^T A p = A^T b, accumulated directly.
        sxx = sxy = syy = sxb = syb = 0.0
        for i, (xi, yi, di) in enumerate(points):
            if i == ref:
                continue
            ax = 2.0 * (xi - x0)
            ay = 2.0 * (yi - y0)
            b = d0 * d0 - di * di + xi * xi + yi * yi - x0 * x0 - y0 * y0
            sxx += ax * ax
            sxy += ax * ay
            syy += ay * ay
            sxb += ax * b
            syb += ay * b
        det = sxx * syy - sxy * sxy
        scale = sxx * syy
        if scale <= 0.0 or abs(det) <= 1e-12 * scale:
            continue  # degenerate geometry; try another reference anchor
        x = (sxb * syy - syb * sxy) / det
        y = (sxx * syb - sxy * sxb) / det
        return (x, y)
    return None


def _residual_sum(points: list[tuple[float, float, float]], x: float, y: float) -> float:
    return sum((math.hypot(x - px, y - py) - d) ** 2 for px, py, d in points)


def _refine(
    points: list[tuple[float, float, float]], x: float, y: float
) -> tuple[float, float]:
    """A few Gauss-Newton steps on distance residuals.

    A step is accepted only if it reduces the total squared residual, so
    refinement can never make a drifted estimate worse than the linearised
    solution it started from.
    """
    best = _residual_sum(points, x, y)
    for _ in range(20):
        sxx = sxy = syy = sxr = syr = 0.0
        for px, py, d in points:
            dx = x - px
            dy = y - py
            dist = math.hypot(dx, dy)
            if dist < 1e-12:
                continue
            ux, uy = dx / dist, dy / dist
            r = dist - d
            sxx += ux * ux
            sxy += ux * uy
            syy += uy * uy
            sxr += ux * r
            syr += uy * r
        det = sxx * syy - sxy * sxy
        if abs(det) < 1e-15:
            break
        step_x = (sxr * syy - syr * sxy) / det
        step_y = (sxx * syr - sxy * sxr) / det
        new_x, new_y = x - step_x, y - step_y
        new_cost = _residual_sum(points, new_x, new_y)
        if new_cost >= best:
            break
        x, y, best = new_x, new_y, new_cost
        if math.hypot(step_x, step_y) < 1e-12:
            break
    return (x, y)


def locate(name: ConstellationName, world: World, tolerance: float = 5.0) -> LocateResult:
    """Locate a constellation name against the world's current state.

    Multilaterates from the surviving anchors' current positions and the
    distances recorded in the name. Success requires at least three surviving
    anchors, a live target, and an estimate within ``tolerance`` of the
    target's true current position. A drifted estimate is still returned
    (with ``success=False`` and ``reason="drifted"``) so callers can see how
    far off it was.
    """
    if tolerance < 0:
        raise ValueError(f"tolerance must be >= 0, got {tolerance}")
    total = len(name.anchors)
    surviving = [
        (world.nodes[landmark_id], distance)
        for landmark_id, distance, _bearing in name.anchors
        if landmark_id in world.nodes and world.nodes[landmark_id].alive
    ]
    used = len(surviving)

    target = world.nodes.get(name.target_id)
    if target is None or not target.alive:
        return LocateResult(False, None, None, None, used, total, "target-dead")
    if used < 3:
        return LocateResult(False, None, None, None, used, total, "too-few-anchors")

    points = [(node.x, node.y, distance) for node, distance in surviving]
    estimate = _linearised_estimate(points)
    if estimate is None:
        # Degenerate anchor geometry: no trustworthy estimate exists.
        return LocateResult(False, None, None, None, used, total, "drifted")
    x, y = _refine(points, estimate[0], estimate[1])
    error = math.hypot(x - target.x, y - target.y)
    if error <= tolerance:
        return LocateResult(True, x, y, error, used, total, "ok")
    return LocateResult(False, x, y, error, used, total, "drifted")
