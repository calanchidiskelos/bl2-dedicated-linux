"""Evaluate one isolated, empty level-50 trial. Never emit raw game records."""

import json
import math
from pathlib import Path
import stat

from evidence import WORLD, assess, campaign_ready, lan_ready
from experiments.windows import check_dlc
from steam_session import (announcement_ready, loader_ready, mission_ready,
                           selection_ready, stations_ready)


STREAMS = ("world", "lan", "join", "mission", "loader", "compare", "dlc", "startup")
_CAVERNS = "caverns_p"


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


def _counts(row, **values):
    return all(type(row.get(k)) is int and row[k] == v for k, v in values.items())


def _time(value):
    return type(value) in (int, float) and 0 <= value < math.inf


def _fixed_travel(rows, world):
    # This file is written once at registration and again only on a block or
    # failure. Its mtime need not track the continuously sampled world.
    first = rows[0]
    start, registered, end = world[0]["wall"], first["wall"], world[-1]["wall"]
    return (first["event"] == "registered" and _counts(first, guards=6)
            and type(first["hooks"]) is int and first["hooks"] >= 6
            and all(_time(t) for t in (start, registered, end))
            and start <= registered <= end
            and all(row["event"] == "blocked" for row in rows[1:]))


def _fixed_lan(lan, beacon_seconds, capacity):
    # Validate the actual active settings. A request only expresses intent.
    return (beacon_seconds >= 3 and len(lan) >= 2
            and all(row.get("status") == "active" and _counts(row, lan_state=1, lan_port=14001)
                    and row.get("settings_type") == "WillowOnlineGameSettings"
                    and isinstance(row.get("flags"), dict)
                    and _counts(row["flags"], bIsLanMatch=1, bIsDedicated=1, bShouldAdvertise=1,
                                bAllowJoinInProgress=1, NumPrivateConnections=0,
                                NumPublicConnections=capacity, NumOpenPublicConnections=capacity)
                    for row in lan[-2:]))


def _fixed_dedicated(log, world, udp_seconds, capacity):
    # evidence.assess has a closed list of maps. Require the actual final
    # ServerTravel destination and two clock samples in its last live segment.
    visits = [name.lower() for name in WORLD.findall(log)]
    if (not visits or visits[-1] != _CAVERNS or visits.count(_CAVERNS) != 1
            or "shutdownaftererror" in log.lower() or udp_seconds < 10):
        return False
    first = last = None
    for row in world:
        if row["event"] in ("init", "ready", "registration_error"):
            continue
        if (str(row.get("world")).lower() != _CAVERNS or row.get("level", "") is not None
                or not _counts(row, loading=0) or type(row.get("streaming")) is not int
                or row["streaming"] <= 0):
            first = last = None
            continue
        current = row.get("seconds")
        if (row.get("game") != "WillowCoopGameInfo"
                or not _counts(row, net=1, local=0, limit=capacity, players=0)
                or not _time(current) or (last is not None and current < last)):
            return False
        if first is None:
            first = current
        last = current
    return (last is not None and last > first and _counts(world[-1], identities=0)
            and world[-1]["world"].lower() == _CAVERNS)


def _fixed_campaign(startup):
    # The world and DLC gates check the direct map, content and compatibility.
    live = next(row for row in reversed(startup) if "world" in row)
    if (live["world"] != _CAVERNS or not _counts(live, net=1, local=0, players=0)
            or not _counts(live["live"], playback=2)
            or not _counts(live["campaign"]["WillowGame.WillowGameReplicationInfo"],
                           OverpowerLevelModifier=0)):
        return False
    checks = [row for row in startup if "journal_matches" in row
              and row.get("bootstrap") in ("readback", "retained")]
    if ([row["bootstrap"] for row in checks] != ["readback", "retained"]
            or checks[1]["t"] - checks[0]["t"] < 8):
        return False
    for row in checks:
        if (row["journal_matches"] is not True or row["complete"] is not True
                or row["no_active"] is not True or row["selected"] is not False
                or row["selected_field"] is not False or row["mismatches"] != []
                or not _counts(row, mode=2, subsets=287, statuses=287, sets=287,
                               progress=287, resolved=287)):
            return False
    counts = {row["objects"]: row["count"] for row in startup
              if row.get("bootstrap") == "retained" and "objects" in row}
    return _counts(counts, **{"WillowGame.WillowPlayerController": 0,
                               "WillowGame.WillowPlayerPawn": 0})


def _fixed_loader(steps, events):
    # Retain both independent journal checks from steam_session.loader_ready.
    # The garage observers are specific to The Dust. Check Caverns layers here.
    from experiments.windows.compose import CAVERN_LAYERS

    if (any("error" in row for row in steps + events)
            or any(row.get("phase") in ("guest", "joining") for row in events)
            or any(not _counts(row, seq=i) for i, row in enumerate(events))):
        return False
    prepare, = [r for r in steps if r.get("ready") is True]
    check, = [r for r in steps if r["phase"] == "journal" and "accepted" in r]
    commit, = [r for r in steps if "request" in r]
    layers = next(r for r in reversed(steps) if "layers" in r)
    transit, = [r for r in steps if "inherited" in r]
    mapped, = [r for r in steps if r.get("confirmed") is True]
    final = steps[-1]
    if (prepare["phase"] != "journal" or commit["request"] != "ServerTravel"
            or commit.get("destination", _CAVERNS).lower() != _CAVERNS
            or check["accepted"] is not True or check["verified"] is not True
            or check["validated"] is not True or transit["inherited"] is not False
            or type(transit["mode"]) is not int or transit["mode"] not in (0, 2)
            or type(mapped["streaming"]) is not int or mapped["streaming"] <= 0
            or final["phase"] != "retained" or final["verified"] is not True
            or not _counts(final, local=0, players=0)
            or not prepare["t"] <= check["t"] <= commit["t"] <= layers["t"]
            <= transit["t"] <= mapped["t"] <= final["t"] - 8):
        return False
    if (layers["layers"] != [7, 7, 7] or not isinstance(layers["visible"], list)
            or sorted(layers["visible"]) != sorted(CAVERN_LAYERS)):
        return False
    journal, = [r for r in events if "journal_result" in r and r.get("world") == "loader"]
    applied, = [r for r in events if "journal_result" in r and r.get("world") == _CAVERNS]
    if (journal["seq"] >= applied["seq"] or journal.get("observers")
            or not isinstance(applied["observers"], dict)
            or any(r["journal_result"] is not True or r["validated"] is not True
                   for r in (journal, applied))
            or not prepare["t"] <= journal["t"] <= commit["t"]
            or not transit["t"] <= applied["t"] <= mapped["t"]):
        return False
    latest = next(r for r in reversed(events) if "state" in r)
    state = latest["state"]
    return (latest["seq"] > applied["seq"] and latest["t"] >= final["t"]
            and latest["phase"] == "baseline" and _counts(latest, mode=2)
            and state["world"] == _CAVERNS and state["level"] in (None, _CAVERNS)
            and _counts(state, net=1, players=0, local=0, preparing=0)
            and state["validated"] is True and type(state["streaming"]) is int
            and state["streaming"] > 0)


def check_empty(observer: Path, launch_log: Path, udp_seconds: float,
                beacon_seconds: float, *, fixed=False, capacity=1) -> dict[str, bool]:
    """Durations must be continuous observations of this BL2 process, in seconds.

    Use a fresh observer and Launch.log for every trial. Retry incomplete snapshots.
    """
    try:
        if (type(fixed) is not bool or type(capacity) is not int
                or (capacity != 1 and not (fixed and capacity == 4))
                or not all(_time(t) for t in (udp_seconds, beacon_seconds))):
            return {"ready": False}
        paths = {name: observer / (name + ".jsonl") for name in STREAMS}
        if fixed:
            paths["fixed_travel"] = observer / "fixed_travel.jsonl"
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
        dlc = check_dlc.evaluate(rows["dlc"], rows["startup"], fixed=fixed)
        checks = dict(
            empty=_empty(world),
            dlc_sequence=dlc["ready"] and not dlc["capped"],
            announcement=announcement_ready(lan, 50),
            selection=selection_ready(rows["join"]),
            missions=mission_ready(rows["mission"], complete=True),
            stations=stations_ready(steps),
        )
        if fixed:
            checks.update(fixed_travel=_fixed_travel(rows["fixed_travel"], world),
                          dedicated=_fixed_dedicated(log, world, udp_seconds, capacity),
                          lan=_fixed_lan(lan, beacon_seconds, capacity),
                          loader=_fixed_loader(steps, rows["compare"]),
                          campaign=_fixed_campaign(rows["startup"]))
        else:
            checks.update(dedicated=assess(log, world, udp_seconds, "Interlude_P")["dedicated"],
                          lan=lan_ready(lan, beacon_seconds),
                          loader=loader_ready(steps, rows["compare"], require_early=False),
                          campaign=campaign_ready(world, rows["dlc"], rows["startup"], 287,
                                                  "Interlude_P", complete=True))
        if before != [_stamp(path) for path in files]:
            return {"ready": False}
        return dict(checks, ready=all(checks.values()))
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError,
            OverflowError, RecursionError, StopIteration):
        return {"ready": False}
