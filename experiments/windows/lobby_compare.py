"""Summarise passive menu telemetry without exporting raw records or identifiers."""
import json
import math
from pathlib import Path
import stat
import sys


LIMIT = 3 * 1024 * 1024
_FLAGS = ("bIsLanMatch", "bIsDedicated", "bShouldAdvertise", "bUsesPresence", "bAllowInvites",
          "bAllowJoinViaPresence", "bAllowJoinViaPresenceFriendsOnly", "bAllowJoinInProgress",
          "bUsesStats", "bUsesArbitration", "bWasFromInvite", "bAntiCheatProtected")
_SLOTS = ("NumPublicConnections", "NumPrivateConnections",
          "NumOpenPublicConnections", "NumOpenPrivateConnections")
_SPARK = ("instance", "init", "WithSpark", "WithShift", "IsSparkEnabled", "IsShiftEnabled",
          "IsInitializing", "IsInitialized", "IsDisabled", "IsTmsComplete", "Waiting", "spark_login")
_STEPS = ("StartProcess", "PerformStep", "CheckForTMS", "HttpInit",
          "CompleteInitialization", "TriggerSparkInitializedDelegates")
_TIMED = ("InitWithController",) + _STEPS
# Keep the offline reader standalone. A parity test checks these explicit
# export permissions against the hooks in spark_path._PRESS_ROUTES.
_PRESS = "WillowGame.WillowGFxMoviePressStart:"
_PATCHER = "Engine.IniLocPatcher:"
_PRESS_PATHS = tuple(prefix + method for prefix, methods in (
    ("WillowGame.WillowPlayerController:", ("DownloadPatcherFiles", "DownloadPatcherFilesComplete",
                                            "HandleDownloadPatcherFileResponse", "OnDownloadedPatcherFile",
                                            "OnDownloadPatcherFilesComplete", "AddDownloadPatcherFilesCompleteDelegate",
                                            "ClearDownloadPatcherFilesCompleteDelegate")),
    (_PRESS, ("BeginStartupProcess", "PerformStartupStep", "GotoNextStartupStep",
              "DoDlcEnumeration", "DlcRefreshComplete", "DlcRefreshCompleteFromBusy",
              "DownloadPatcherFiles", "PatcherDownloadProcessComplete", "DoSparkAuthentication",
              "SessionCreationComplete", "CreateSession", "ContinueToMenu")),
    ("GearboxFramework.SparkInterfaceImpl:", ("GetDownloadPatcherFileName", "SetTmsComplete",
                                             "StartSparkInitialization", "IssueSparkRequest",
                                             "IssueSparkStringRequest", "OnSparkRequestComplete")),
    (_PATCHER, ("Init", "AddFileToDownload", "DownloadFiles", "AddReadFileDelegate", "ClearReadFileDelegate",
                "OnReadFileComplete", "OnReadTitleFileComplete", "ProcessIniLocFile")),
    ("OnlineSubsystemSteamworks.OnlineSubsystemSteamworks:", ("ReadTitleFile", "OnReadTitleFileComplete",
                                                             "GetTitleFileState", "GetTitleFileContents")),
) for method in methods)
_PRESS_LIMIT = 20 * len(_PRESS_PATHS)  # Ten entries and ten exits per hook.
_MATCH = ("SMT_Invalid", "SMT_Lobby", "SMT_GameServer", "SMT_Internet", "SMT_LAN",
          "SMT_Server", "SMT_LobbyGame", "SMT_LobbyServer")
_METHODS = ("CreateOnlineGame", "StartOnlineGame", "UpdateOnlineGame", "DestroyOnlineGame",
            "OnCreateOnlineGameComplete", "OnStartOnlineGameComplete", "OnDestroyOnlineGameComplete",
            "HostOnlineGame", "CreateLobby", "OnUpdateOnlineGameComplete", "EndOnlineGame",
            "OnSparkInitialized", "SetNetworkMode", "SetNetworkOptions", "SetOnlineStatus",
            "StartSparkInitialization") + _STEPS


def _number(value, maximum):
    return value if type(value) is int and 0 <= value <= maximum else None


def _switches(data, names):
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k in names if type(data.get(k)) is bool}


def _flags(data):
    result = _switches(data, _FLAGS)
    if isinstance(data, dict):
        for key in _SLOTS:
            count = _number(data.get(key), 255)
            if count is not None:
                result[key] = count
    return result


def _snapshot(row):
    result = dict(state=_number(row.get("state"), 5), cached=_number(row.get("cached"), 5),
                sessions=_number(row.get("sessions"), 255), local=_number(row.get("local"), 4),
                net=_number(row.get("net"), 3), flags=_flags(row.get("flags")),
                match=row.get("match") if row.get("match") in _MATCH else None,
                spark=_switches(row.get("spark"), _SPARK))
    result.update(_switches(row, ("linked", "named", "server_key", "signed_in")))
    if isinstance(row.get("spark"), dict):
        step = row["spark"].get("CurrentStep")
        step = step if type(step) is int and -1 <= step <= 255 else None
        if step is not None:
            result["spark"]["CurrentStep"] = step
    for key in ("create_listeners", "start_listeners"):
        count = _number(row.get(key), 255)
        if count is not None:
            result[key] = count
    return result


def _process_event(row):
    """Same allowlist for a menu log and a server log. Preserve missing returns."""
    method, phase = row.get("method"), row.get("phase")
    if method not in _TIMED or phase not in ("pre", "post"):
        return None
    ms, ordinal = _number(row.get("ms"), 900000), _number(row.get("ordinal"), 1024)
    if ms is None or not ordinal:
        return None
    result = dict(method=method, phase=phase, ordinal=ordinal, ms=ms)
    result.update(_switches(row, ("expected", "same", "waiting")))
    current = row.get("current")
    if type(current) is int and -1 <= current <= 255:
        result["current"] = current
    if phase == "post":
        result.update(_switches(row, ("boolean",)))
        code = _number(row.get("byte"), 255)
        if code is not None and "boolean" not in result:
            result["byte"] = code
    return result


def _press_event(row):
    """Keep observed nesting only. Other functions may be running between hooks."""
    path = row.get("path")
    if path not in _PRESS_PATHS:
        return None
    if "gap" in row:
        return dict(path=path, gap=True) if row["gap"] is True else None
    enter = row.get("enter")
    order, depth = _number(row.get("order"), 10), _number(row.get("depth"), 48)
    if type(enter) is not bool or not order or depth is None or not 0 <= depth - int(enter) < 48:
        return None
    result = dict(path=path, enter=enter, order=order, depth=depth)
    if enter:
        outer = row.get("outer")
        # Never join the two sides of an invalid stack by filtering out a frame.
        if (not isinstance(outer, list) or len(outer) != min(depth - 1, 12)
                or any(frame not in _PRESS_PATHS for frame in outer)):
            return None
        result["outer"] = list(outer)
        if order == 1 and path == _PRESS + "DownloadPatcherFiles":
            result.update(_switches(row, ("has_owner",)))
        if path == "WillowGame.WillowPlayerController:OnDownloadedPatcherFile":
            result.update(_switches(row, ("success",)))
    else:
        result.update(_switches(row, ("boolean",)))
        if path == "GearboxFramework.SparkInterfaceImpl:GetDownloadPatcherFileName":
            result.update(_switches(row, ("has_name",)))
    files = _number(row.get("files"), 255)
    if path.startswith(_PATCHER) and files is not None:
        result["files"] = files
    t = row.get("t")
    if type(t) in (float, int) and 0 <= t <= 900:
        result["t"] = round(t, 4)
    return result


def compare(rows):
    """Keep menu samples separate from whole-run calls, which need not carry a map."""
    calls = {}
    periods, events = [], []
    timeline, installed = [], []
    startup = None
    prior_menu = False
    counts = dict(menu=0, other=0, active=0, absent=0)
    states, cached = {}, {}
    first = last = prior = latest = last_active = None
    total = faults = 0
    for row in rows:
        total += 1
        if not isinstance(row, dict):
            raise ValueError("Invalid record")
        kind = row.get("event")
        if kind == "sp_press" or row.get("action") == "sp_press":
            if startup is None:
                startup = dict(registered=[], events=[], gaps=0, truncated=False)
            keys = row.get("installed")
            if isinstance(keys, list):
                startup["registered"] = [path for path in _PRESS_PATHS if path in keys]
            item = _press_event(row)
            if item:
                if item.get("gap"):
                    startup["gaps"] += 1
                if len(startup["events"]) < _PRESS_LIMIT:
                    startup["events"].append(item)
                else:
                    startup["truncated"] = True
            continue
        if kind == "sp_timing" or row.get("action") == "sp_timing":
            keys = row.get("installed")
            if isinstance(keys, list):
                installed = [key for name in _TIMED for key in (name + "_pre", name + "_post") if key in keys]
            item = _process_event(row)
            if item and len(timeline) < 210:
                timeline.append(item)
            continue
        if kind == "fault":
            faults += 1
        if kind not in ("sample", "call"):
            continue
        t = row.get("t")
        if (type(t) not in (int, float) or not math.isfinite(t) or t < 0
                or prior is not None and t < prior):
            raise ValueError("Invalid observation clock")
        prior = t
        if kind == "call":
            method, phase = row.get("method"), row.get("phase")
            if method not in _METHODS or phase not in ("pre", "post"):
                continue
            stats = calls.setdefault(method, dict(pre=0, post=0, post_true=0, post_false=0))
            stats[phase] += 1
            if phase == "post":
                stats["post_true"] += int(row.get("ok") is True)
                stats["post_false"] += int(row.get("ok") is False)
                # Stack frames may include both a wrapper and the named
                # Game request. Never count them as separate lobby launches.
                named = row.get("key") in ("Game", "GameSession")
                if method in _STEPS:
                    events.append(dict(t=round(t, 4), method=method, code=_number(row.get("code"), 255)))
                elif named or method in ("StartSparkInitialization", "OnSparkInitialized"):
                    ok = row.get("ok")
                    events.append(dict(t=round(t, 4), method=method, named=named,
                                       ok=ok if type(ok) is bool else None))
            elif method in ("CreateOnlineGame", "UpdateOnlineGame") and _flags(row.get("flags")):
                stats["last_requested"] = _flags(row["flags"])
            continue
        if row.get("map") not in ("MenuMap", "menumap"):
            counts["other"] += 1
            prior_menu = False
            continue
        if first is None:
            first = t
        last = t
        counts["menu"] += 1
        latest = _snapshot(row)
        status = row.get("status")
        latest["status"] = status if status in ("active", "absent", "unavailable") else None
        # Preserve temporary settings and updates on the same session.
        # Never infer the on-screen visibility selection from their names.
        if not prior_menu or periods[-1]["values"] != latest:
            periods.append(dict(first=round(t, 4), count=0, values=latest))
        periods[-1]["count"] += 1
        periods[-1]["last"] = round(t, 4)
        prior_menu = True
        if status in ("active", "absent"):
            counts[status] += 1
        if status == "active":
            last_active = latest
        for name, bucket in (("state", states), ("cached", cached)):
            key = "unknown" if latest[name] is None else str(latest[name])
            bucket[key] = bucket.get(key, 0) + 1
    result = dict(samples=counts, menu_span_s=round(last - first, 3) if first is not None else None,
                  states=states, cached_states=cached, last_menu=latest, calls=calls,
                  visual_confirmation_required=True, faults=faults, capped=total >= 1400,
                  menu_periods=periods, events=events)
    if last_active is not None and last_active != latest:
        result["last_active_menu"] = last_active
    if timeline or installed:
        result["spark_timing"] = dict(registered=installed, events=timeline)
    if startup is not None:
        result["spark_startup"] = startup
    return result


def _unique(items):
    row = dict(items)
    if len(row) != len(items):
        raise ValueError("Duplicate key")
    return row


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Invalid number")
    return value


def read_report(path):
    path = Path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= LIMIT:
        raise ValueError("Expected a bounded file")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    after = path.lstat()
    if (len(data) != before.st_size or not data.endswith(b"\n")
            or before.st_ino != after.st_ino or after.st_mtime_ns != before.st_mtime_ns
            or after.st_size != before.st_size):
        raise ValueError("Incomplete observation")
    return compare(json.loads(line.decode("utf-8"), object_pairs_hook=_unique,
                              parse_constant=_finite, parse_float=_finite)
                   for line in data.splitlines())


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        if len(args) != 1:
            raise ValueError("Expected one lobby JSONL file")
        result = read_report(args[0])
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        print('{"invalid_report":true}')
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
