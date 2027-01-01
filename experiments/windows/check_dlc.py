"""Verify the dedicated MenuMap DLC refresh and final map observations."""

import argparse
import json
import math
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


_COUNTS = dict(InstalledContent=36, RejectedContent=0,
               NamedDLCCompatibilityBundles=21, ContentPackages=21)
_EXPECTED = dict(_COUNTS, HasCompatibilityData=True, NeedsCompatibilityPack=False)
_IDLE = ("bDlcEnumOutstanding", "bDlcOfferEnumOutstanding", "bDlcOfferEnumInstallPending")


def _session(rows, cap):
    """Each observer has its own monotonic clock and a bounded append-only file."""
    previous = -1
    for row in rows:
        t = row.get("t")
        if type(t) not in (int, float) or not 0 <= t < math.inf or t < previous:
            return False
        previous = t
    return (0 < len(rows) <= cap and sum("begin" in r for r in rows) == 1
            and rows[0].get("begin") is True)


def _dedicated(row):
    return (type(row.get("net")) is int and row["net"] == 1
            and type(row.get("local")) is int and row["local"] == 0)


def _settled(row):
    """Mirror the manager checks in DlcTrace.travel_ready on a sampled MenuMap."""
    # bDlcOfferEnumInstallPending may still be true until the map changes.
    return (row.get("world") == "menumap" and _dedicated(row)
            and row.get("bCanInstallCompatibilityContent") is True
            and row.get("bDlcEnumOutstanding") is False
            and row.get("bDlcOfferEnumOutstanding") is False
            and type(row.get("InstalledContent")) is int and row["InstalledContent"] > 0
            and type(row.get("RejectedContent")) is int and row["RejectedContent"] == 0)


def _refresh(rows):
    requests = [i for i, row in enumerate(rows) if "request" in row]
    results = [i for i, row in enumerate(rows) if "refresh_result" in row]
    gates = [i for i, row in enumerate(rows) if "travel_ready" in row]
    complete = [i for i, row in enumerate(rows)
                if row.get("call") == "RefreshDLCComplete" and row.get("phase") == "post"]
    request = rows[requests[0]] if len(requests) == 1 else {}
    accepted = rows[results[0]] if len(results) == 1 else {}
    gate = rows[gates[0]] if len(gates) == 1 else {}
    signals = dict(
        requests=len(requests), completions=len(complete),
        menu_request=(request.get("request") == "RefreshDLC"
                      and request.get("world_at_request") == "menumap"
                      and request.get("compatibility") is True),
        refresh_ok=accepted.get("refresh_result") is True,
        travel_ready=gate.get("travel_ready") is True,
        wait_ok=False, wait_short=False, enumerated=False, idle_sample=False,
    )
    conflict = (any("failure" in r for r in rows)
                or any(len(indices) > 1 for indices in (requests, results, gates, complete))
                or bool(request and not signals["menu_request"])
                or accepted.get("refresh_result") is False or gate.get("travel_ready") is False)
    if not (request and accepted and gate):
        return signals, conflict
    start, reply, end = requests[0], results[0], gates[0]
    if (not start < reply < end
            or (complete and not start < complete[0] < end)
            or any(r.get("world") not in (None, "menumap") for r in rows[:end])):
        return signals, True
    # ServerTravel is asynchronous. Further MenuMap samples before departure
    # are normal, but never combine observations from two visits to the menu.
    departed = False
    for row in rows[end + 1:]:
        if row.get("world") == "menumap" and departed:
            return signals, True
        if "world" in row and row["world"] != "menumap":
            departed = True

    # complete_at is private to DlcTrace. A late first poll can only provide a
    # lower bound on the wait. A short gap from that sample alone is inconclusive.
    settled = None
    for row in rows[reply + 1:end]:
        if "world" in row:
            settled = (settled or row) if _settled(row) else None
    signals["idle_sample"] = settled is not None
    anchor = rows[complete[0]] if complete else settled
    if settled and anchor and settled["t"] > anchor["t"]:
        # A later sample still reporting enumeration invalidates an earlier
        # completion. Do not start the timer at an unrelated notification.
        if any("world" in r and not _settled(r) and r["t"] >= anchor["t"]
               for r in rows[reply + 1:end]):
            anchor = settled
    if complete and any("world" in r and not _settled(r)
                        for r in rows[complete[0]+1:end]) and settled is None:
        anchor = None
    gate_ms = round(gate["t"] * 1000)
    signals["wait_short"] = gate_ms - round(accepted["t"] * 1000) < 5999
    if anchor is not None:
        signals["enumerated"] = True
        # Both endpoints were rounded to milliseconds by DlcTrace.log. Compare
        # integer ticks and keep the ±1 ms interval explicit at the threshold.
        elapsed = gate_ms - round(anchor["t"] * 1000)
        signals["wait_ms"] = elapsed
        signals["wait_ok"] = elapsed >= 6001
        if complete and elapsed < 5999:
            signals["wait_short"] = True
    return signals, conflict or signals["wait_short"]


def _metrics(dlc, startup, fixed):
    # Never backfill missing final values from Loader or an earlier good sample.
    manager = next((r for r in reversed(dlc) if "world" in r), {})
    game = next((r for r in reversed(startup) if "world" in r), {})
    target = "caverns_p" if fixed else "interlude_p"
    matched = all(r.get("world") == target and r.get("level") is None
                  for r in (manager, game))
    dedicated = _dedicated(manager) and _dedicated(game)
    idle = (all(manager.get(key) is False for key in _IDLE) and game.get("pending") is False
            and not any(dlc[-1].get(key) for key in ("wait_manager", "wait_enumerator")))
    signals = dict(dedicated=dedicated, idle=idle, metrics_ok=False)
    signals["caverns" if fixed else "the_dust"] = matched
    if not matched:
        return signals, False
    # Publish only known fields with validated primitive types. Missing values
    # must stay absent, especially RejectedContent and NeedsCompatibilityPack.
    values = {k: manager[k] for k in _COUNTS
              if type(manager.get(k)) is int and 0 <= manager[k] <= 65535}
    live = game.get("live")
    if isinstance(live, dict):
        for key, name in (("has_compatibility", "HasCompatibilityData"),
                          ("needs_pack", "NeedsCompatibilityPack")):
            if type(live.get(key)) is bool:
                values[name] = live[key]
    signals.update(values, metrics_ok=values == _EXPECTED)
    return signals, idle and any(value != _EXPECTED[key] for key, value in values.items())


def evaluate(dlc, startup, *, fixed=False):
    """Assess launch history. A full buffer cannot prove the current state."""
    if type(fixed) is not bool or not _session(dlc, 250) or not _session(startup, 500):
        return dict(snapshot_ok=False, ready=False, failed=False, insufficient_evidence=True)
    refresh, bad_refresh = _refresh(dlc)
    metrics, bad_metrics = _metrics(dlc, startup, fixed)
    capped = len(dlc) == 250 or len(startup) == 500
    failed = bad_refresh or bad_metrics
    ready = (not failed and refresh["menu_request"] and refresh["refresh_ok"]
             and refresh["travel_ready"] and refresh["wait_ok"]
             and metrics["dedicated"] and metrics["idle"] and metrics["metrics_ok"])
    return dict(**refresh, **metrics, snapshot_ok=True, ready=ready, failed=failed,
                capped=capped, insufficient_evidence=not (ready or failed))


def check_dlc(observer: Path, *, fixed=False) -> dict[str, int | bool]:
    """Read two logs from one private trial. Retry incomplete or changing snapshots."""
    # A local import also allows check_empty to import this verifier.
    from experiments.windows.check_empty import _rows, _stamp

    incomplete = dict(snapshot_ok=False, ready=False, failed=False, insufficient_evidence=True)
    try:
        paths = (observer / "dlc.jsonl", observer / "startup.jsonl")
        before = [_stamp(path) for path in paths]
        dlc, startup = (_rows(path) for path in paths)
        result = evaluate(dlc, startup, fixed=fixed)
        if before != [_stamp(path) for path in paths]:
            return incomplete
        return result
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError,
            OverflowError, RecursionError):
        return incomplete


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, '{"ready":false,"invalid_arguments":true}\n')


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--observer", type=Path, required=True)
    parser.add_argument("--caverns", action="store_true")
    args = parser.parse_args(argv)
    result = check_dlc(args.observer, fixed=args.caverns)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ready"] else 4 if result["failed"] else 3


if __name__ == "__main__":
    sys.exit(main())
