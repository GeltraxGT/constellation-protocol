#!/usr/bin/env python3
"""Benchmark: constellation naming vs directory baseline, under churn.

Imports constellation.sim (Slice A core). If the core is absent this
script exits 2 and refuses to fabricate numbers — there are no canned
results anywhere in this file.

Scenarios: churn in {none, move, death, both} x k in {3, 4, 6},
5 seeds each, averaged. Writes bench/results.json with schema:

    {generated_by,
     scenarios: [{churn, k,
                  constellation: {success, mean_error, mean_messages},
                  directory:     {success, mean_error, mean_messages}}]}

mean_messages is a modelled message count (constellation: anchors
consulted per locate; directory: 1 lookup), not measured latency.
results.json is generated output and is not committed.
"""
import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CHURNS = ("none", "move", "death", "both")
KS = (3, 4, 6)
SEEDS = (1, 2, 3, 4, 5)

_SUCCESS_KEYS = ("success", "success_rate", "successRate")
_ERROR_KEYS = ("mean_error", "meanError", "error")
_MESSAGE_KEYS = (
    "mean_messages", "mean_message_count", "messages",
    "modelled_latency", "modeled_latency", "mean_latency",
    "latency_messages", "mean_anchors_used", "anchors_used",
)


def load_sim():
    """Return constellation.sim, or None if the core package is absent.

    Only absence of the constellation package itself counts as "core
    absent"; an import error inside the core is a real bug and propagates.
    """
    try:
        from constellation import sim
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.split(".")[0] == "constellation":
            return None
        raise
    return sim


def _pick(mapping, keys):
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def extract_system(result, system):
    """Pull {success, mean_error, mean_messages} for one system out of a
    run_scenario result dict.

    Accepts the contract shape {system: {success_rate, mean_error,
    mean_anchors_used / modelled latency, ...}} and flat variants
    ({system}_success_rate, ...). Raises ValueError if a success rate
    cannot be found — guessing would be fabrication.
    """
    if not isinstance(result, dict):
        raise ValueError(f"run_scenario returned {type(result).__name__}, not dict")
    sub = result.get(system)
    if isinstance(sub, dict):
        success = _pick(sub, _SUCCESS_KEYS)
        error = _pick(sub, _ERROR_KEYS)
        messages = _pick(sub, _MESSAGE_KEYS)
    else:
        flat = {key[len(system) + 1:]: value for key, value in result.items()
                if key.startswith(system + "_")}
        success = _pick(flat, _SUCCESS_KEYS)
        error = _pick(flat, _ERROR_KEYS)
        messages = _pick(flat, _MESSAGE_KEYS)
    if success is None:
        raise ValueError(f"no success rate for {system!r} in {result!r}")
    if messages is None:
        # Contract: directory locate is 1 modelled message. For the
        # constellation there is no honest default, so refuse.
        if system == "directory":
            messages = 1.0
        else:
            raise ValueError(f"no message/anchor count for {system!r} in {result!r}")
    return {
        "success": float(success),
        "mean_error": None if error is None else float(error),
        "mean_messages": float(messages),
    }


def _mean(values):
    present = [v for v in values if v is not None]
    if not present:
        return None
    return round(sum(present) / len(present), 6)


def summarise(runs):
    """Average a list of extract_system dicts into one summary dict."""
    return {
        "success": _mean([r["success"] for r in runs]),
        "mean_error": _mean([r["mean_error"] for r in runs]),
        "mean_messages": _mean([r["mean_messages"] for r in runs]),
    }


def collect(sim, churns=CHURNS, ks=KS, seeds=SEEDS):
    """Run every scenario against sim.run_scenario; return scenario list."""
    scenarios = []
    for churn in churns:
        for k in ks:
            per_system = {"constellation": [], "directory": []}
            for seed in seeds:
                result = sim.run_scenario(seed, churn, k=k)
                for system in per_system:
                    per_system[system].append(extract_system(result, system))
            scenarios.append({
                "churn": churn,
                "k": k,
                "constellation": summarise(per_system["constellation"]),
                "directory": summarise(per_system["directory"]),
            })
    return scenarios


def build_results(sim):
    return {
        "generated_by": (
            "bench/run_bench.py via constellation.sim "
            f"(simulation; churn x k grid, seeds {list(SEEDS)}; "
            "mean_messages is a modelled message count, not measured latency)"
        ),
        "scenarios": collect(sim),
    }


def main(argv=None):
    sim = load_sim()
    if sim is None or not hasattr(sim, "run_scenario"):
        print(
            "refusing to fabricate benchmark numbers: constellation.sim "
            "(Slice A core) is not present in this checkout.",
            file=sys.stderr,
        )
        return 2
    try:
        results = build_results(sim)
    except Exception as exc:  # core present but incompatible/broken
        print(f"benchmark failed: {exc}", file=sys.stderr)
        return 1
    out = REPO_ROOT / "bench" / "results.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for s in results["scenarios"]:
        c, d = s["constellation"], s["directory"]
        print(
            f"churn={s['churn']:<5} k={s['k']}  "
            f"constellation success={c['success']} error={c['mean_error']} "
            f"msgs={c['mean_messages']}  |  "
            f"directory success={d['success']} error={d['mean_error']} "
            f"msgs={d['mean_messages']}"
        )
    print(f"wrote {out} (simulation; modelled message counts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
