"""Evaluate one isolated, empty level-50 trial. Never emit raw game records."""

import json
import math
from pathlib import Path
import stat

from evidence import assess, campaign_ready, lan_ready
from experiments.windows import check_dlc
from steam_session import (announcement_ready, loader_ready, mission_ready,
                           selection_ready, stations_ready)


STREAMS = ("world", "lan", "join", "mission", "loader", "compare", "dlc", "startup")


def _stamp(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Not a regular trial file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("Invalid trial file length")
    return data


def _number(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite measurement")
    return result


def _record(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate observation key")
    return row


def _rows(path):
    data = _read(path, 524288)
    if not data.endswith(b"\n"):
        raise ValueError("Incomplete observation")
    rows = [json.loads(line, object_pairs_hook=_record, parse_float=_number, parse_constant=_number)
            for line in data.decode("utf-8").splitlines()]
    if not rows or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Invalid observation")
    return rows


def _empty(world):
    # A previous admission, even followed by a logout, invalidates a blank trial.
    events = [row["event"] for row in world]
    return (events[0] == "init" and events.count("init") == events.count("ready") == 1
            and all(row.get("local") in (None, 0) and row.get("players") in (None, 0)
                    and not event.endswith((":PreLogin", ":Login", ":PostLogin", ":Logout"))
                    for row, event in zip(world, events)))


def check_empty(observer: Path, launch_log: Path, udp_seconds: float,
                beacon_seconds: float) -> dict[str, bool]:
    """Durations must be continuous observations of this BL2 process, in seconds.

    Use a fresh observer and Launch.log for every trial. Retry incomplete snapshots.
    """
    try:
        if any(type(t) not in (int, float) or not math.isfinite(t) or t < 0
               for t in (udp_seconds, beacon_seconds)):
            return {"ready": False}
        paths = {name: observer / (name + ".jsonl") for name in STREAMS}
        files = [launch_log, *paths.values()]
        before = [_stamp(path) for path in files]
        data = _read(launch_log, 16 * 1024 * 1024)
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        log = data.decode(encoding)
        if not log.endswith("\n") or any(marker in log.lower() for marker in
                                         ("fatal error", "assertion failed", "unhandled exception")):
            return {"ready": False}
        rows = {name: _rows(path) for name, path in paths.items()}
        world, lan, steps = rows["world"], rows["lan"], rows["loader"]
        dlc = check_dlc.evaluate(rows["dlc"], rows["startup"])
        checks = dict(
            empty=_empty(world),
            dlc_sequence=dlc["ready"] and not dlc["capped"],
            dedicated=assess(log, world, udp_seconds, "Interlude_P")["dedicated"],
            lan=lan_ready(lan, beacon_seconds),
            announcement=announcement_ready(lan, 50),
            selection=selection_ready(rows["join"]),
            missions=mission_ready(rows["mission"], complete=True),
            loader=loader_ready(steps, rows["compare"], require_early=False),
            stations=stations_ready(steps),
            campaign=campaign_ready(world, rows["dlc"], rows["startup"], 287,
                                    "Interlude_P", complete=True),
        )
        if before != [_stamp(path) for path in files]:
            return {"ready": False}
        return dict(checks, ready=all(checks.values()))
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError,
            OverflowError, RecursionError):
        return {"ready": False}
