# CONTRACT — Constellation Protocol (binding)

Naming by relative position: a service's name is its constellation — distances
(and bearings) to k landmark nodes — not an address. Locating = triangulating
(multilateration) from surviving landmarks. Simulation, labelled everywhere.
Python stdlib only. Identity GeltraxGT <88043201+GeltraxGT@users.noreply.github.com>.
Real PRs/issues, no backdating, never credentials. Geltrax69 untouched.

## Slice A (core) — clone ~/workspace/constellation-protocol-a, branch slice-a-core
Package `constellation/`:
- `core.py`: `Node(id:str, x:float, y:float, landmark:bool=False, alive:bool=True)`;
  `World(nodes: dict[str,Node], width=100.0, height=100.0)` with `landmarks()`,
  `move(node_id,x,y)`, `kill(node_id)`, `revive(node_id)`;
  `ConstellationName(target_id:str, anchors: tuple[tuple[str,float,float],...])`
  anchors = (landmark_id, distance, bearing_radians) sorted by distance;
  `encode_name(world, target_id, k=4) -> ConstellationName` (nearest k alive landmarks,
  excluding target itself; ValueError unknown/dead target or k<1);
  `LocateResult(success:bool, x:float|None, y:float|None, error:float|None,
  anchors_used:int, anchors_total:int, reason:str)`;
  `locate(name, world, tolerance=5.0) -> LocateResult`: multilateration from
  surviving anchors' CURRENT positions + recorded distances (least squares /
  linearised circle intersection); success iff >=3 anchors survive AND estimate
  within tolerance of target's true current position (target must be alive).
  Reasons in words: ok / target-dead / too-few-anchors / drifted.
  Bearing is advisory (recorded, may aid disambiguation) — distance is primary.
- `sim.py`: `make_world(seed, n_services=60, n_landmarks=12) -> World` deterministic;
  `Directory` baseline: name->(x,y) snapshot at registration, `locate(target_id, world,
  tolerance)` success iff snapshot within tolerance of current position (stale under churn);
  `run_scenario(seed, churn, ticks=40, k=4, tolerance=5.0) -> dict` churn in
  {none, move, death, both}: each tick a fraction of landmarks move (gaussian step)
  and/or die (and are replaced by new landmarks elsewhere — old names keep old anchors);
  services also drift slightly. Returns per-system success rate, mean error,
  mean anchors_used, modelled latency (constellation: anchors_used messages;
  directory: 1 message) — labelled modelled, not measured network latency.
  Deterministic per seed.
- Tests `tests/test_core.py`, `tests/test_sim.py` (unittest): encode/locate round-trip
  exact when nothing moved (error ~0), landmark death degrades gracefully,
  <3 anchors fails with reason, moved landmarks cause drift failure, directory
  stale under service drift, determinism, validation errors.

## Slice B (SPEC + bench + CLI) — clone -b, branch slice-b-spec-bench
- `SPEC.md` RFC-style, explicitly not IETF: name format, encode/locate protocol,
  triangulation, landmark selection/rotation, churn/death handling, re-encoding
  (name refresh), attacks (landmark spoofing, eclipse, Sybil landmarks, anchor
  poisoning), honest limits (needs >=3 surviving anchors, geometry dilution,
  coordinates leak approximate location, directory wins when nothing moves).
- `bench/run_bench.py`: imports constellation.sim; if core absent, exit 2 refusing
  to fabricate. Scenarios churn none/move/death/both x k in {3,4,6}, 5 seeds.
  Writes `bench/results.json` {generated_by, scenarios:[{churn,k,constellation:{success,
  mean_error,mean_messages},directory:{success,mean_error,mean_messages}}]}.
  Do NOT commit results.json in slice PR (integration generates real numbers);
  commit bench code + tests `tests/test_bench.py` (skip/refuse paths).
- `bin/constellation` executable CLI: `demo|bench` exit 0/2/1; demo prints a small
  encode->churn->locate walkthrough (refuses exit 2 if core absent); bench runs bench.
  Exec bit 100755 in git.

## Slice C (demo) — clone -c, branch slice-c-demo
- `web/index.html` + `web/constellation.js` (+css inline ok): star-chart canvas,
  landmarks as stars, selected service's constellation lines to anchors, buttons:
  encode name, move landmarks, kill a landmark, locate (shows estimate vs true,
  error, success/failure in words), directory comparison toggle. Labelled
  in-browser simulation mirroring core rules (not byte-identical). Loading state,
  keyboard + prefers-reduced-motion, status in words not colour alone, zero
  external resources. Root `index.html` redirect to web/.
- Tests `tests/test_demo.py`: files exist, no external URLs, label present.

## Integration (coordinator)
Merge slices after green CI (3.10+3.12), run bench for real numbers, screenshots/GIF
headless Chromium unique port + ffmpeg, README with honest losses, exec-bit fix if
API push drops it, fresh-clone tests, CI green final main, Pages 200.
