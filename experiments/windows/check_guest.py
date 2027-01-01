"""Read a live Windows trial's three observers and Launch.log. No game access."""

import argparse
import json
from pathlib import Path
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evidence import WORLD, assess, publication_evidence
from experiments.windows.check_empty import _read, _rows, _stamp
from guest_travel_evidence import _counts, _live, _time, _LOGIN
from steam_session import selection_ready


_PRE = "begin/Engine.GameInfo:PreLogin"
_DUST = "interlude_p"
_WINDOW = 10


def _ordered(rows, key):
    return (all(_time(r.get(key)) for r in rows)
            and all(a[key] <= b[key] for a, b in zip(rows, rows[1:])))


def _admission(world, join, startup):
    """Pair a completed outer callback with its own empty PreLogin and selection."""
    pre = [i for i, row in enumerate(world) if row["event"] == _PRE]
    posts = [i for i, row in enumerate(world) if row["event"] in _LOGIN]
    ready = [i for i, row in enumerate(join) if row.get("join_status") == "ready"]
    boundary = [r for r in startup if "guest_boundary" in r]
    callbacks = [r for r in join if r.get("join_event") == "PostLogin"]
    if (len(pre) != 1 or not posts or pre[0] >= posts[0] or len(ready) != 1
            or not selection_ready(join[:ready[0] + 1])
            or len(boundary) != 1 or boundary[0]["guest_boundary"] != "prelogin"
            or not _counts(boundary[0], players=0)
            or [r.get("phase") for r in callbacks] != ["pre", "post"]
            or not _counts(callbacks[-1], players=1, gri_state=2)
            or not join[ready[0]]["t"] <= boundary[0]["t"] <= callbacks[0]["t"]
            or any("before_logout" in r for r in startup)
            or any(r.get("join_event") in ("Logout", "PlayerRemoved") or "join_status" in r
                   for r in join[ready[0] + 1:])):
        return None

    # One PostLogin can unwind through three classes in the same game tick.
    # A new admission, another map, or a return to the lobby invalidates it.
    start, end = world[pre[0]], world[posts[-1]]
    order = [_LOGIN.index(world[i]["event"]) for i in posts]
    if (order != sorted(set(order)) or end["event"] != _LOGIN[-1]
            or any(world[i]["seconds"] != end["seconds"] for i in posts)
            or not _counts(start, players=0, identities=0)
            or any(r.get("players") not in (0, None) or r.get("identities") not in (0, None)
                   for r in world[:pre[0]])
            or any(r["event"].endswith(":Logout") or r.get("prelogin_error")
                   or r.get("prelogin_code") or "error" in r for r in world)
            or any(r["event"].endswith((":PreLogin", ":Login", ":PostLogin"))
                   or not _live(r) for r in world[posts[-1] + 1:])
            or any(str(r.get("world")).lower() != _DUST or not _counts(r, net=1, local=0, limit=1)
                   for r in world[pre[0]:])
            or not _ordered(world[pre[0]:], "seconds") or not _live(end)):
        return None
    # 't' is relative to InitWatch, 'wall' is absolute monotonic time. Compare
    # elapsed intervals only, allowing for hook ordering and timer precision.
    if abs((end["wall"] - start["wall"]) - (callbacks[-1]["t"] - boundary[0]["t"])) > 1:
        return None
    return posts[-1]


def _stable(world, admission):
    if admission is None:
        return False
    samples = [r for r in world[admission + 1:] if r["event"].startswith(("Engine.", "WillowGame."))
               and r["event"].endswith((":Timer", ":Tick", ":PlayerTick"))]
    return (len(samples) >= 3
            and all(b["wall"] - a["wall"] <= _WINDOW for a, b in zip(samples, samples[1:]))
            and all(samples[-1][k] - samples[0][k] >= _WINDOW for k in ("wall", "seconds"))
            and world[-1]["wall"] - samples[-1]["wall"] <= _WINDOW)


def _equipment(join, startup):
    """Require the actual server application and a subsequent equipped remote pawn."""
    proof = publication_evidence(join)
    if not all(proof[k] for k in ("nested_publish", "update_received", "applied_player",
                                  "applied_weapon", "applied_inventory")):
        return False
    last_apply = max(r["t"] for r in join if r.get("phase") == "post"
                     and r.get("join_event") in ("ApplyPlayerSaveGameData", "ApplyWeaponSaveGameData",
                                                 "ApplyInventorySaveGameData"))
    states = [r for r in startup if "character" in r or "character_error" in r]
    if not states or "character_error" in states[-1] or states[-1]["t"] < last_apply:
        return False
    pawn = states[-1].get("character")
    level = proof["level"]
    return (isinstance(pawn, dict) and pawn.get("saving") is False
            and _counts(pawn, pri_level=level, level=level, save_level=level, mode=2)
            and all(pawn.get(k) is True for k in ("owner", "loaded", "possessed", "weapon",
                                                  "inventory_manager", "inventory_head",
                                                  "shield_capacity_positive")))


def check_guest(observer: Path, launch_log: Path, udp_seconds: float) -> dict[str, bool | int]:
    """Pass the continuous UDP duration measured externally for this server PID.

    A ready guest can still be selecting a character. Check equipment_loaded
    separately. A failed snapshot can be retried without touching the server.
    """
    failed = {"ready": False, "snapshot_ok": False}
    try:
        if not _time(udp_seconds):
            return failed
        files = [launch_log, *(observer / f"{name}.jsonl" for name in ("world", "join", "startup"))]
        before = [_stamp(path) for path in files]
        data = _read(launch_log, 16 * 1024 * 1024)
        encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        log = data.decode(encoding)
        world, join, startup = (_rows(path) for path in files[1:])
        if (not log.endswith("\n") or not _ordered(world, "wall") or not _ordered(join, "t")
                or not _ordered(startup, "t") or startup[0].get("begin") is not True
                or sum("begin" in r for r in startup) != 1
                or not all(_counts(r, seq=i) for i, r in enumerate(join, 1))
                or any(len(rows) >= cap for rows, cap in ((world, 1600), (join, 360), (startup, 500)))
                or world[0]["event"] != "init"
                or any(sum(r["event"] == key for r in world) != 1 for key in ("init", "ready"))):
            return failed
        maps = [name.lower() for name in WORLD.findall(log)]
        status = assess(log, world, udp_seconds, "Interlude_P")
        admission = _admission(world, join, startup)
        checks = dict(
            log_ok=not any(s in log.lower() for s in ("fatal error", "assertion failed",
                                                       "unhandled exception", "shutdownaftererror")),
            the_dust=maps[-1:] == [_DUST] and maps.count(_DUST) == 1
                     and str(world[-1].get("world")).lower() == _DUST,
            dedicated=status["dedicated"],
            no_local_player=_counts(world[-1], local=0) and all(
                _counts(r, local=0) for stream in (world, join, startup) for r in stream
                if r.get("local") is not None),
            post_login=admission is not None,
            one_guest=status["one_peer"] and _live(world[-1]),
            stable=_stable(world, admission),
            fresh=0 <= time.time_ns() - before[1][-1] <= _WINDOW * 10**9,
        )
        ready = all(checks.values())
        result = dict(checks, ready=ready, snapshot_ok=True,
                      equipment_loaded=ready and _equipment(join, startup),
                      world_rows=len(world), join_rows=len(join), startup_rows=len(startup))
        return result if before == [_stamp(path) for path in files] else failed
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError,
            OverflowError, RecursionError):
        return failed


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, '{"ready":false,"invalid_arguments":true}\n')


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--observer", required=True, type=Path)
    parser.add_argument("--launch-log", required=True, type=Path)
    parser.add_argument("--udp-seconds", required=True, type=float)
    args = parser.parse_args(argv)
    result = check_guest(args.observer, args.launch_log, args.udp_seconds)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ready"] else 3


if __name__ == "__main__":
    sys.exit(main())
