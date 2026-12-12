# Constellation Protocol

Naming by relative position: a service's name is its constellation — the
distances (and bearings) to its k nearest landmark nodes — not an address.
Locating means triangulating (multilateration) from whichever of those
landmarks still survive, wherever they have drifted to.

**Live demo:** https://geltraxgt.github.io/constellation-protocol/
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not IETF)

![Star-chart demo](docs/screenshots/demo.png)
![Encode, drift, kill, re-encode](docs/screenshots/chart.gif)

Simulation throughout, labelled everywhere. Python standard library only.

## How it works

- **Encode:** `encode_name(world, target_id, k=4)` records the nearest k alive
  landmarks as `(landmark_id, distance, bearing)` anchors, sorted by distance.
  Bearing is advisory; distance is primary.
- **Locate:** `locate(name, world, tolerance=5.0)` runs linearised
  least-squares multilateration from the surviving anchors' *current*
  positions plus the recorded distances. Success needs ≥3 surviving anchors
  and an estimate within tolerance of the target's true position. Failures
  say why, in words: `target-dead`, `too-few-anchors`, `drifted` (the drifted
  estimate and its error are still returned).
- **Churn:** landmarks move (gaussian steps) and die-and-are-replaced
  elsewhere; old names keep their old anchors, so names age. Re-encoding
  against surviving landmarks refreshes a name.
- **Baseline:** a `Directory` snapshot (name → position at registration,
  1 modelled message per lookup) that goes stale only as services drift.

## Benchmark (real run, `bench/results.json`)

Churn × k grid, 5 seeds, 40 ticks, 60 services, 12 landmarks, tolerance 5.
Message counts are **modelled** (constellation = anchors used, directory = 1),
not measured network latency.

| churn | k | constellation success | mean error | msgs | directory success | mean error | msgs |
|---|---:|---:|---:|---:|---:|---:|---:|
| none | 3/4/6 | 1.000 | 0.00 | 3/4/6 | 1.000 | 0.00 | 1.0 |
| move | 3 | 0.566 | 11.86 | 3.0 | **0.954** | 2.11 | 1.0 |
| move | 4 | 0.714 | 4.40 | 4.0 | **0.954** | 2.11 | 1.0 |
| move | 6 | 0.827 | 3.20 | 6.0 | **0.954** | 2.11 | 1.0 |
| death | 3 | 0.365 | 1.54 | 2.0 | **0.959** | 2.19 | 1.0 |
| death | 4 | 0.570 | 1.80 | 2.7 | **0.959** | 2.19 | 1.0 |
| death | 6 | 0.831 | 2.07 | 4.1 | **0.959** | 2.19 | 1.0 |
| both | 3 | 0.274 | 12.11 | 2.2 | **0.955** | 2.16 | 1.0 |
| both | 4 | 0.491 | 5.46 | 2.9 | **0.955** | 2.16 | 1.0 |
| both | 6 | 0.669 | 5.21 | 4.4 | **0.955** | 2.16 | 1.0 |

### Honest reading

**The directory wins — on accuracy and on messages, in every churn mode.**
That is inherent to this model: recorded distances encode the old position,
so constellation error = service drift + landmark noise, while directory
error = service drift only. More anchors help a lot (death at k=6: 0.831 vs
0.365 at k=3 — redundancy is the whole defence), and when nothing moves the
fix is exact (error 0.00), but no k tested catches the directory.

What constellation naming actually buys is not accuracy: the name is
self-contained and relative — no central registry to trust, reach, or keep
alive, and it degrades gracefully anchor by anchor instead of failing when
one directory is down or lying. That outage/Byzantine case is *not* modelled
here, so it is a design claim, not a measured one. If you can run a
directory and reach it, run the directory.

Mean error under `move`/`both` at low k is outlier-dominated (geometry
dilution: near-collinear anchors produce wild estimates). It is reported
uncapped, not trimmed.

## Run it

```sh
./bin/constellation demo    # encode -> landmark death -> move -> re-encode
./bin/constellation bench   # churn x k grid, writes bench/results.json
python3 -m unittest discover -v
```

Exit codes: 0 ok, 2 refused (core absent — the bench will not fabricate
numbers), 1 usage error.

## Honest limits

- Simulation only: 2-D plane, exact distances, no measurement noise, no real
  network, no authentication. Landmark spoofing, eclipse, Sybil landmarks and
  anchor poisoning are discussed in SPEC.md, not solved.
- Needs ≥3 surviving anchors; below that, location is unrecoverable from the
  name alone.
- Geometry dilution: collinear or clustered anchors give poor fixes even
  with many anchors.
- A constellation name leaks approximate location to anyone holding it.
- Names age under churn; without re-encoding discipline they rot.
- The demo is a labelled in-browser simulation mirroring the core rules,
  not byte-identical to the Python core.

## Future work

Measurement-noise model, residual-based outlier rejection (drop the anchor
that disagrees), landmark rotation epochs with overlap, directory-outage
scenario to test the decentralisation claim properly, second implementation
against SPEC.md.

MIT licensed. Crazy slate 5.
