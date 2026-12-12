# Constellation Protocol — Specification

```text
Independent specification                 Constellation Protocol
Category: Experimental (simulation)       Crazy slate 5
Status: Draft — not an IETF document
```

> **This is not an IETF RFC.** It borrows the *style* of an RFC (numbered
> sections, requirement keywords, security considerations) for readability.
> It has no RFC number, no IETF stream, no IANA registry, and no claim of
> standardisation or interoperability. It specifies a **simulation**: the
> reference implementation in this repository models nodes as points in a
> 2-D plane and messages as counted, modelled quantities — not measured
> network traffic. Nothing here has been deployed on a real network.

## Abstract

The Constellation Protocol names a service by its *relative position*
rather than by an address. A service's name is its constellation: the
distances (and advisory bearings) from the service to `k` landmark nodes
at encoding time. Locating a service means multilateration
(triangulation from ranges): intersecting distance circles around the
surviving landmarks' current positions to recover an estimated position.
If landmarks die, the name degrades gracefully until fewer than three
anchors survive; if landmarks move, the estimate drifts. A conventional
directory (name → snapshot coordinates) is the baseline throughout, and
it wins whenever nothing moves.

## 1. Introduction

Address-based naming answers "where is it?" with a stored location that
is exactly right until the thing moves, then exactly wrong. Relative
naming answers with a set of relationships that degrade gradually: each
surviving landmark still constrains the answer, and losing one anchor
weakens — rather than voids — the name.

This document specifies:

- the name format (§4),
- the encode and locate procedures (§5, §6),
- landmark selection and rotation (§7),
- behaviour under churn and landmark death (§8),
- re-encoding (name refresh) (§9),
- attacks and mitigations (§10),
- honest limits (§11), including where a directory is simply better.

The key words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT**, and
**MAY** are to be interpreted as in RFC 2119 style usage. (Referencing
that convention does not make this an IETF document; see the banner
above.)

### 1.1 Scope and non-goals

In scope: naming and locating points in a 2-D plane relative to landmark
points, under movement and death, in simulation.

Out of scope: routing to the located point, transport, authentication of
nodes (discussed only as attack surface in §10), 3-D or geographic
coordinates, latency-based ranging on real networks, and any wire format
for production use. Distances in the simulation are exact Euclidean
distances; a real deployment would measure ranges noisily (e.g. via
round-trip time) and would need the error handling sketched in §6.3.

## 2. Terminology

- **Node** — a point `(x, y)` in the plane with a string identifier and
  an alive/dead state.
- **Landmark** — a node designated as a reference point. Landmarks are
  assumed comparatively stable, well-known, and discoverable; their
  current positions are assumed obtainable at locate time.
- **Service** (target) — a non-landmark node being named and located. A
  landmark MAY also be named, but it MUST NOT anchor its own name (§5).
- **Anchor** — one entry of a constellation name: a landmark identifier
  plus the distance (and bearing) recorded at encoding time.
- **Constellation name** — the ordered set of anchors for one target.
- **Encode** — mint a constellation name for a target from the current
  world state.
- **Locate** — estimate a target's current position from a constellation
  name and the landmarks' current positions.
- **Directory** — the baseline system: a map from name to a coordinate
  snapshot taken at registration. It never updates unless re-registered.
- **Churn** — change over time: landmarks moving, landmarks dying (and
  possibly being replaced by new landmarks elsewhere), and services
  drifting.
- **Tolerance** — the maximum estimation error, in plane units, for a
  locate to count as a success. The simulation default is 5.0 units in a
  100 × 100 world.

## 3. Model

The world is a rectangle (default 100 × 100 units) containing nodes.
Time advances in ticks. On each tick, depending on the churn mode,
landmarks may move by a small random step, landmarks may die and be
replaced by new landmarks at unrelated positions, and services drift
slightly. Old names keep their old anchors: a replacement landmark does
not inherit its predecessor's identity or position, so names anchored to
a dead landmark simply lose that anchor (§8).

Two assumptions do heavy lifting and are flagged here rather than buried:

1. **Landmark positions are knowable at locate time.** Locating uses
   each surviving anchor landmark's *current* position with the
   *recorded* distance. If a landmark has moved since encoding, those
   two facts are inconsistent, and the estimate absorbs the error (§6,
   §8). A deployment would need a landmark directory — which is itself
   a directory, for a smaller and more stable set of nodes (§11).
2. **Ranges are exact at encoding time.** Real ranging is noisy; §6.3
   describes the least-squares treatment that noise requires, and the
   simulation's exact ranges make its zero-churn error ~0 by
   construction, not by merit.

## 4. Name format

A constellation name is a record:

```text
ConstellationName {
  target_id : string                  ; identifier of the named service
  anchors   : list of Anchor          ; sorted by distance, ascending
}
Anchor {
  landmark_id : string                ; identifier of the landmark node
  distance    : float >= 0            ; Euclidean distance at encode time
  bearing     : float                 ; radians, advisory (see §4.2)
}
```

Example (illustrative values):

```json
{
  "target_id": "svc-17",
  "anchors": [
    {"landmark_id": "lm-03", "distance": 12.41, "bearing": 0.72},
    {"landmark_id": "lm-09", "distance": 18.03, "bearing": -2.10},
    {"landmark_id": "lm-01", "distance": 25.66, "bearing": 2.88},
    {"landmark_id": "lm-07", "distance": 31.20, "bearing": -0.44}
  ]
}
```

### 4.1 Ordering and size

Anchors MUST be sorted by recorded distance, ascending, so that two
encodings of the same state produce identical names and so that
truncation (keeping the nearest anchors) is well-defined. The anchor
count `k` is chosen at encode time; the simulation evaluates
`k ∈ {3, 4, 6}`. `k` MUST be at least 1 to encode, but locating
requires at least 3 surviving anchors (§6), so encoders SHOULD use
`k ≥ 4` to tolerate one landmark death. Larger `k` buys redundancy at
the cost of name size and locate-time messages (§6.4).

### 4.2 Bearing is advisory

The bearing (angle from target to landmark at encode time, radians) is
recorded but **advisory**: distance is the primary signal. Bearings MAY
aid disambiguation (e.g. choosing between mirror solutions when only
two anchors survive, or sanity-checking an estimate), but a locate MUST
NOT depend on bearings being current, because a moved landmark
invalidates its bearing exactly as it invalidates its distance. In a
real deployment bearings are also far harder to measure than ranges.

### 4.3 What a name does not contain

A name contains no absolute coordinates of the target, no timestamp, and
no epoch. That is the point of the scheme — and also a limitation:
staleness cannot be detected from the name alone, only inferred from
locate residuals (§6.3) or anchor survival (§8). Deployments SHOULD
carry an encoding epoch alongside the name (§7.2, §9) even though the
simulation's name record does not.

## 5. Encoding

`encode_name(world, target_id, k=4)`:

1. The target MUST exist and be alive; otherwise encoding fails
   (the reference implementation raises `ValueError`). `k < 1` likewise
   fails.
2. Candidate anchors are the **alive landmarks**, excluding the target
   itself if the target is a landmark. A name MUST NOT anchor to its
   own target: a zero-distance self-anchor carries no positional
   information and would falsely inflate the surviving-anchor count.
3. Candidates are ranked by current distance to the target; the nearest
   `k` are selected (fewer if fewer landmarks are alive — encoding with
   `< 3` anchors produces a name that can never locate successfully,
   and encoders SHOULD warn rather than silently mint it).
4. For each selected landmark, record `(landmark_id, distance, bearing)`
   and sort anchors by distance ascending (§4.1).

Nearest-first selection minimises range error in any future noisy
ranging and favours landmarks whose movement matters least in relative
terms, but it can pick geometrically poor sets (three near-collinear
landmarks). §7.1 discusses selection beyond pure nearness.

## 6. Locating (multilateration)

`locate(name, world, tolerance=5.0)`:

1. If the target is dead, locating fails with reason `target-dead`.
   (In a deployment the locator may not know this; the simulation
   checks ground truth to score success, and a real system would
   discover death by failing to reach the estimated position.)
2. Collect **surviving anchors**: anchors whose landmark is currently
   alive. If fewer than 3 survive, locating fails with reason
   `too-few-anchors`. Two circles intersect in at most two points and
   one circle in infinitely many; three non-collinear ranges are the
   minimum for a unique 2-D fix.
3. Estimate the position by multilateration (§6.1) from surviving
   landmarks' **current** positions and the **recorded** distances.
4. The locate **succeeds** iff at least 3 anchors survive **and** the
   estimate lies within `tolerance` of the target's true current
   position; otherwise it fails with reason `drifted`. Success reason
   is `ok`. Reasons are reported in words, never colour alone.

The result record carries `success`, the estimate `(x, y)` when one was
computed, the `error` against ground truth (simulation scoring only —
a real locator cannot know its own error), `anchors_used`,
`anchors_total`, and the `reason` string.

### 6.1 Triangulation method

Each surviving anchor `i` at current position `(xi, yi)` with recorded
distance `di` constrains the target `(x, y)` to a circle:

```text
(x - xi)^2 + (y - yi)^2 = di^2
```

Subtracting one anchor's equation (the reference anchor, conventionally
the nearest) from each other anchor's equation linearises the system:

```text
2 (xi - x0) x + 2 (yi - y0) y = d0^2 - di^2 + xi^2 + yi^2 - x0^2 - y0^2
```

With exactly 3 anchors this is a 2 × 2 linear system; with more, it is
overdetermined and MUST be solved by least squares. When nothing has
moved, the circles concur and the estimate is exact (error ~0). When
landmarks have moved, the circles no longer concur and least squares
spreads the inconsistency across anchors — which is why constellation
locating degrades gradually under landmark movement instead of failing
outright, until the accumulated drift exceeds tolerance.

### 6.2 Geometry dilution

Accuracy depends on anchor geometry, not just anchor count. Anchors
that are near-collinear, or all clustered in one direction from the
target, produce an ill-conditioned linear system: small range or
landmark-position errors amplify into large position errors along the
poorly constrained axis (the same effect as GDOP — geometric dilution
of precision — in satellite navigation). Encoders SHOULD prefer
angularly spread anchors (§7.1); locators MAY report a conditioning
measure alongside the estimate. The simulation's nearest-`k` selection
does not optimise geometry, so its results include this penalty.

### 6.3 Residuals and inconsistency detection

After estimating, a locator SHOULD compute per-anchor residuals
`|dist(estimate, landmark_i) - di|`. Large residuals indicate that
landmarks moved, ranges were noisy, or an anchor is lying (§10). A
locator MAY drop the worst-residual anchor and re-solve if at least 3
anchors remain (robust multilateration), and MUST NOT silently present
a high-residual estimate as trustworthy. The simulation scores success
against ground truth; residuals are the deployable proxy.

### 6.4 Modelled cost

Locating costs one message per surviving anchor consulted
(`anchors_used` messages) — to fetch each landmark's current position —
versus one message for a directory lookup. This is a **modelled** cost,
labelled as such everywhere it appears; it is not measured network
latency, and it ignores caching of landmark positions, which would
amortise the constellation cost toward the directory's.

## 7. Landmark selection and rotation

### 7.1 Selection

Landmarks SHOULD be nodes that are stable (rarely move), long-lived,
well-provisioned, and spread across the plane so that every service has
angularly diverse anchors nearby. At encode time, pure nearest-`k` is
the simulation's rule; a deployment SHOULD consider, in order:

1. **Angular spread** — prefer anchors in different directions from the
   target to control geometry dilution (§6.2).
2. **Stability history** — prefer landmarks that have not moved
   recently; a landmark that moves invalidates every name anchored to
   it, partially.
3. **Load** — landmarks are consulted at locate time (§6.4); selection
   SHOULD spread anchor load rather than concentrating it on a few
   popular landmarks (which also become high-value attack targets,
   §10).

### 7.2 Rotation

Landmarks MUST be rotatable: hardware dies, operators leave, keys
compromise. Rotation proceeds by epochs:

1. A new landmark joins and is announced with the new epoch number.
2. During an overlap window, encoders SHOULD include both retiring and
   incoming landmarks where `k` permits, and existing names anchored to
   the retiring landmark remain locatable.
3. Services re-encode (§9) before the retiring landmark is switched
   off; after the window, names still anchored to it lose that anchor
   and degrade per §8 — they do not break outright unless they fall
   below 3 surviving anchors.
4. A landmark that is compromised (not merely retired) SHOULD be
   revoked immediately and names re-encoded urgently; the overlap
   window is a security liability in that case (§10.1).

Rotation is where relative naming earns its keep: retiring one
landmark touches only names anchored to it, and those names degrade by
one anchor rather than dangling like a directory entry pointing at a
dead address.

## 8. Churn and death handling

- **Landmark death.** The anchor is simply absent at locate time.
  Names encoded with `k ≥ 4` survive one death with a still-unique fix;
  `k = 3` names fail (`too-few-anchors`) on the first death. Death is
  the graceful case: no wrong answers, only weaker ones. Replacement
  landmarks do **not** rescue old names — anchors name specific
  landmark identities, not roles.
- **Landmark movement.** The dangerous case. The landmark answers with
  its new position, the recorded distance refers to its old position,
  and the estimate is pulled wrong by an amount that grows with the
  movement and shrinks with anchor count and geometric spread. Movement
  produces *confidently wrong* estimates where death produces honest
  failure; residual checks (§6.3) are the mitigation.
- **Service drift.** The target moves after encoding. Recorded
  distances now describe where the service *was*. Constellation
  locating estimates the old position (exactly, if landmarks are
  still), so drift beyond tolerance fails as `drifted` — the same
  failure a stale directory entry has. Relative naming does not solve
  target mobility; re-encoding does (§9).
- **Target death.** Locate fails `target-dead` regardless of anchors.
- **Directory under churn.** The directory snapshot is exact at
  registration and never improves; service drift makes it stale, while
  landmark churn does not affect it at all. Which system wins depends
  entirely on *what* moves (§11).

## 9. Re-encoding (name refresh)

A constellation name is a snapshot of relationships; re-encoding mints a
fresh one from current positions. Services SHOULD re-encode when any
of the following holds:

- surviving anchors have fallen to 3 (one more death is fatal);
- a landmark rotation epoch (§7.2) retires any of its anchors;
- the service has moved a significant fraction of tolerance since
  encoding;
- locate residuals (§6.3) reported by clients exceed a threshold;
- a maximum name age expires (the simulation does not model age; a
  deployment MUST, because silent landmark movement is otherwise
  undetectable from the name, §4.3).

Re-encoding is cheap (one encode, no coordination) but the new name
must reach clients, which reintroduces a distribution problem: clients
holding the old name keep using it until they refresh. Systems SHOULD
therefore treat names as versioned, cacheable records with a TTL, much
like DNS records — at which point the honest comparison is "constellation
names with TTL refresh" versus "directory entries with TTL refresh",
and the constellation's edge is graceful degradation between refreshes,
not freedom from refresh.

## 10. Attacks

Relative naming moves the trust anchor — literally — to the landmarks.
The following attacks are in scope for any deployment discussion; the
simulation models none of them, and its success rates assume honest
landmarks.

### 10.1 Landmark spoofing

An attacker impersonates a landmark and answers locate-time position
queries with a false position, pulling every estimate anchored to that
landmark toward a chosen wrong answer. Mitigations: authenticated
landmark identities (signed position announcements), pinning landmark
keys in encoders, and residual checks (§6.3) — a spoofed anchor usually
disagrees with the honest majority when `k` is large enough to have a
majority. With `k = 3` there is no majority and no detection.

### 10.2 Eclipse

An attacker who controls a victim's view of the landmark set — which
landmarks exist, or all answers from them — controls the victim's
position estimates entirely, and can make a service appear to be
anywhere, or nowhere. Mitigations: landmark discovery over multiple
independent channels, consistency checks between independently obtained
landmark positions, and refusing to locate when the surviving anchor
set is suspiciously uniform or newly appeared. Eclipse is the
constellation analogue of DNS hijacking and is at least as serious.

### 10.3 Sybil landmarks

If landmark status is open, an attacker mints many landmark identities
placed to surround a target, so nearest-`k` selection (§5) picks
attacker anchors and the name itself is poisoned at birth. Mitigations:
landmark admission control (landmarks are a curated, costly role, not a
self-declared flag), selection diversity rules (§7.1) that cap how many
anchors one operator or one region can supply, and stability history —
Sybil landmarks are typically young.

### 10.4 Anchor poisoning

Corrupting the recorded distances themselves — at encode time via false
ranging, or in transit/storage by editing a name — shifts the estimate
without touching any landmark. Mitigations: signed names (the encoder
signs the anchor list), integrity-protected distribution, and residual
checks at locate time. Note the asymmetry: poisoning one distance in a
`k = 6` name is detectable and droppable (§6.3); in a `k = 3` name it
is undetectable in principle.

### 10.5 Privacy: names leak location

A constellation name *is* an approximate location: anyone holding a name
and the landmarks' positions can locate the service — that is the
protocol working as intended. Names therefore MUST be treated as
location disclosures. Systems needing location privacy must encrypt
names to authorised locators or not use relative naming; there is no
way to keep the locating property and hide the location from the
locator. Bearings (§4.2) leak slightly more and SHOULD be omitted where
privacy matters and disambiguation does not.

## 11. Honest limits

- **Needs ≥ 3 surviving anchors.** Below that, locating is impossible,
  not merely inaccurate. Redundancy (`k ≥ 4`, ideally 6) is mandatory
  in any churny deployment, and it costs name size and messages.
- **Geometry dilution.** Poorly spread anchors amplify error (§6.2);
  nearest-`k` selection does not prevent this.
- **Coordinates leak.** Names disclose approximate location to any
  holder (§10.5).
- **The directory wins when nothing moves.** With no churn, a directory
  lookup is one message, exact, and trivially simple; constellation
  locating spends `k` messages to reconstruct what the directory
  already knows. The constellation case rests entirely on churn —
  landmark death especially, where it degrades gracefully — and even
  there, service drift hurts both systems equally (§8).
- **Landmark movement is worse than landmark death.** Death is honest
  failure; movement is silent error. A deployment with mobile landmarks
  needs residual checking and frequent re-encoding, eroding the
  simplicity advantage.
- **A landmark directory is still a directory.** Locating assumes
  current landmark positions are obtainable (§3). The scheme shrinks
  the directory problem to a stable, curated set; it does not abolish
  it.
- **Simulation, not measurement.** Exact ranges, a flat plane,
  modelled message counts, and ground-truth scoring. Real ranging
  noise, non-Euclidean network distances, and adversarial landmarks
  would all worsen constellation numbers; the benchmark in this
  repository should be read as an upper bound on the idea, not a
  deployment forecast.

## 12. Security considerations

See §10. In short: authenticate landmarks, curate landmark admission,
sign names, check residuals, treat names as location disclosures, and
assume that whoever controls a victim's landmark view controls the
victim's reality (eclipse). The simulation implements none of these
defences; they are specified here so the gap is explicit.

## 13. IANA considerations

None. This document is not an IETF RFC and requests no registries,
code points, or port assignments.

## 14. References

Conceptual background only; no normative references. Relative-coordinate
systems (e.g. Vivaldi-style network coordinates), landmark-based
routing, and multilateration / GDOP in satellite navigation are the
nearest relatives of this design. The reference implementation and
benchmark in this repository are the authoritative description of what
was actually built and measured (in simulation).
