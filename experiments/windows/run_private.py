"""Time-limited, explicit trial for a separate Windows VM behind a verified, outbound NAT."""
import argparse
import json
import hashlib
import math
import re
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.windows import check_dlc, lab_windows as lab, private_profile, run_empty as base

# Keep the LAN launcher intact. Host-side enforcement verifies switch ACLs and no mappings.
TOPOLOGY = r"""
$active = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
   Where-Object { $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback' })
if ($active.Count -ne 2) {exit 3}
foreach($a in $active){
    if($a.NetworkInterfaceType -ne 'Ethernet'){exit 3}
    $ip=$a.GetIPProperties()
    $v4=@($ip.UnicastAddresses|Where-Object {$_.Address.AddressFamily -eq 'InterNetwork'})
    if($v4.Count -ne 1 -or @($ip.UnicastAddresses|Where-Object {
        $_.Address.AddressFamily -eq 'InterNetworkV6' -and !$_.Address.IsIPv6LinkLocal}).Count){exit 3}
    switch($a.GetPhysicalAddress().ToString()){
      '0215B10250DD' {
        if ($ip.GatewayAddresses.Count -or $v4[0].Address.ToString() -ne '192.0.2.50' -or
            $v4[0].IPv4Mask.ToString() -ne '255.255.255.252'){exit 3}
        $isolatedMac=$true
      }
      '0215B10250DE' {
        if ($ip.GatewayAddresses.Count -ne 1 -or $ip.GatewayAddresses[0].Address.ToString() -ne '192.168.249.1' -or
            $v4[0].Address.ToString() -ne '192.168.249.2' -or $v4[0].IPv4Mask.ToString() -ne '255.255.255.248'){exit 3}
        $testMac=$true
      }
      default {exit 3}
    }
}
if (!$isolatedMac -or !$testMac){exit 3}
"""
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2")


def snapshot():
    script = TOPOLOGY + base.SNAPSHOT
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
                            check=True, capture_output=True, timeout=25,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(result.stdout.decode("utf-8-sig"))


def attested_index(data, user, profile, timestamp, pins):
    """Only a previously reviewed online index and the exact local lab profile.

    Steam can retain remote timestamps for profile.bin even with sync disabled.
    All character records must still have zero local and remote times and sizes.
    """
    if len(data) > 4096 or len(profile) not in (357, 362) or not isinstance(pins, tuple):
        return False
    expected = (hashlib.sha256(data).hexdigest(), hashlib.sha256(profile).hexdigest())
    # A first visit to the stock menu produced a different test profile.
    # Its exact pair of hashes AND its size must be approved separately.
    if len(profile) == 362:
        expected += ("362",)
    cold_index = len(profile) == 357 and pins == expected + ("cold",)
    if not cold_index and pins != expected:
        return False
    pattern = rb'(?i)"my games/borderlands 2/willowgame/savedata/[0-9]+/profile\.bin"\s*\{([^{}]*)\}'
    found = list(re.finditer(pattern, data))
    if len(found) != 1:
        return False
    row = found[0][1]
    remote = re.findall(rb'"remotetime"\s*"(0|[1-9][0-9]{0,10})"', row, re.I)
    if (len(remote) != 1 or (remote != [b"0"] if cold_index else not 0 < int(remote[0]) < timestamp) or
            re.findall(rb'"localtime"\s*"([0-9]+)"', row, re.I) != [str(timestamp).encode()]):
        return False
    # Check the real size before translating the lab profile fields for the
    # offline parser. No character record is normalized, even in memory.
    if re.findall(rb'"size"\s*"([0-9]+)"', row, re.I) != [str(len(profile)).encode()]:
        return False
    # No Steam file is ever written or replaced.
    adjusted = re.sub(rb'("remotetime"\s*")[0-9]+"', rb'\g<1>0"', row, flags=re.I)
    if len(profile) == 362:
        adjusted = re.sub(rb'("size"\s*")362"', rb'\g<1>357"', adjusted, flags=re.I)
    parsed = data[:found[0].start(1)] + adjusted + data[found[0].end(1):]
    return base.zero_length_index(parsed, user, generated_sha=hashlib.sha1(profile).hexdigest().encode())


def lab_slots(state, config_hash=None):
    """Only the disposable lab may opt into an individually verified bifrostcfg."""
    if config_hash is None:
        return base.no_local_slots(state)
    if not re.fullmatch(r"[a-f0-9]{64}", config_hash):
        return False
    data = base.profile_root(state) / "WillowGame/SaveData"
    if data.is_symlink() or data.resolve(strict=True) != data:
        return False
    folders = list(data.iterdir())
    if len(folders) != 1:
        return False
    folder = folders[0]
    if (not folder.name.isdecimal() or not folder.is_dir() or folder.is_symlink()
            or folder.resolve(strict=True) != folder):
        return False
    paths = {p.name: p for p in folder.iterdir()}
    if not {"profile.bin", "bifrostcfg"} <= paths.keys() <= {"profile.bin", "profile.bin.bak", "bifrostcfg"}:
        return False
    for item in paths.values():
        if (item.is_symlink() or not item.is_file() or item.resolve(strict=True) != item
                or item.stat().st_nlink != 1):
            return False
    cfg = lab.stock(paths["bifrostcfg"])
    return cfg.stat().st_size == 5 and hashlib.sha256(cfg.read_bytes()).hexdigest() == config_hash


def cloud_off(state, pins, config_hash=None):
    if not pins:
        return base.cloud_disabled(GAME, state, reuse=True)
    home = GAME.parent.parent.parent
    root = home / "userdata"
    if (Path(state["steam_path"]) != home / "steam.exe" or root.resolve(strict=True) != root
            or not lab_slots(state, config_hash)):
        return False
    users = [p for p in root.iterdir() if p.is_dir()]
    if len(users) != 1 or not re.fullmatch(r"[1-9][0-9]{0,9}", users[0].name):
        return False
    user = users[0]
    shared = lab.stock(user / "7/remote/sharedconfig.vdf")
    if shared.stat().st_size > 4194304:
        return False
    app = re.findall(rb'"49520"\s*\{([^{}]*)\}', shared.read_bytes())
    if len(app) != 1 or re.findall(rb'"cloudenabled"\s*"([^"]*)"', app[0], re.I) != [b"0"]:
        return False
    saves = base.profile_root(state) / "WillowGame/SaveData"
    directory = saves / str(76561197960265728 + int(user.name))
    cache = user / "49520"
    index = lab.stock(cache / "remotecache.vdf")
    file = lab.stock(directory / "profile.bin")
    expected = {file, directory / "bifrostcfg"} if config_hash else {file}
    if (list(saves.iterdir()) != [directory] or set(directory.iterdir()) != expected
            or list(cache.iterdir()) != [index] or index.stat().st_size > 4096
            or index.stat().st_nlink != 1 or file.stat().st_nlink != 1
            or file.stat().st_size not in (357, 362)):
        return False
    return attested_index(index.read_bytes(), user, file.read_bytes(), int(file.stat().st_mtime), pins)


def environment(s, steam_pid, game_pid=None, pins=None, config_hash=None):
    if (s["admin"] is not False or s["desktop"] is not True or s["steam"] is not True
            or not steam_pid or s["steam_pid"] != steam_pid or s["isolated"] or s["private_lab"]
            or s["servers"] != ([] if game_pid is None else [game_pid])
            or s["beacon"] or any(p != game_pid for p in s["game"])
            or Path.home() != Path(r"C:\Users\BL2Test") or Path(s["docs"]) != Path.home() / "Documents"
            or not lab_slots(s, config_hash) or not cloud_off(s, pins, config_hash)):
        raise ValueError("environment")


def session_sample(samples, now, previous=None):
    """Track game time and the producer's monotonic clock across complete reads."""
    cursor = None
    for row in samples:
        stamp = row.get("t"), row.get("wall")
        if (any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in stamp)
                or cursor is not None and (stamp[0] <= cursor[0] or stamp[1] <= cursor[1])):
            raise ValueError("sample time")
        cursor = stamp
    if cursor is None:
        return previous, False, False
    if (previous is not None and cursor != previous
            and (cursor[0] <= previous[0] or cursor[1] <= previous[1])):
        raise ValueError("sample regression")
    # Only an advancing sample can renew freshness, even when other rows are appended.
    fresh = 0 <= now - cursor[1] <= 10
    latest = samples[-1]
    live = (fresh and latest.get("status") == "active" and type(latest.get("state")) is int
            and latest["state"] == 3 and latest.get("confirmed") is True)
    return cursor, fresh, live


def session_diagnostic(row):
    """Report divergence without granting permission to start, join or invite."""
    if row.get("readback") is not True:
        return {}
    native, saved = row.get("current_state"), row.get("cached_state")
    if not all(type(v) is int and 0 <= v <= 5 for v in (native, saved)):
        return {"unknown_state": True}
    if native != saved:
        result = {"state_mismatch": True}
        info = row.get("indicators")
        if (native == 0 and saved == 1 and isinstance(info, dict)
                and type(info.get("sessions")) is int and info["sessions"] == 1
                and info.get("named") is True and info.get("linked") is True
                and info.get("name_match") is True
                and type(info.get("linked_state")) is int and info["linked_state"] == 1):
            result["named_pending"] = True
        return result
    if type(row.get("state")) is not int or row["state"] != native:
        return {"state_mismatch": True}
    return {"no_session": True} if native == 0 else {}


def isolated_check(s, steam, game_pid, pins, config_hash):
    """Only for inspection and local user trials on the isolated VM."""
    if (pins or config_hash or s["admin"] is not False or s["desktop"] is not True
            or s["private_lab"] is not True or s["steam"] is not True or not steam
            or s["steam_pid"] != steam or not base.cloud_disabled(GAME, s, reuse=True)
            or Path.home() != Path(r"C:\Users\BL2Test") or Path(s["docs"]) != Path.home() / "Documents"
            or s["servers"] != ([] if game_pid is None else [game_pid])
            or s["beacon"] or any(p != game_pid for p in s["game"]) or not base.no_local_slots(s)):
        raise ValueError("environment")


SURFACE_MODES = {"baseline": (), "offscreen": ("-RenderOffScreen",), "nullrhi": ("-NullRHI",)}


def surface_args(args, mode):
    # Behaviour of the two experimental switches in this build is unknown.
    if (mode not in SURFACE_MODES or args[0] != "server" or args.count("-unattended") != 1
            or any(arg.lower() in ("-renderoffscreen", "-nullrhi") for arg in args)):
        raise ValueError("environment")
    return [*args, *SURFACE_MODES[mode]]


def launch(control, create, *, inspect_offline=False, spark_only=False, spark_private=False, spark_menu=False,
           attended=False, title_read=False, startup_files=False, controller_files=False, menu_listener=False,
           preflight=False, server_login=False, local_user=False, local_menu=False, retain_local=False,
           pair_local=False, bind_view=False, initial_local=False, view_only=False, surface_mode=None,
           trace_decision=False):
    if trace_decision and (not spark_only or not preflight or local_user or server_login or create
                           or inspect_offline or surface_mode is not None):
        raise ValueError("environment")
    if surface_mode is not None and (surface_mode not in SURFACE_MODES or not inspect_offline or not preflight
                                     or local_user or create or server_login or attended):
        raise ValueError("environment")
    if view_only and (not bind_view or not inspect_offline or pair_local):
        raise ValueError("environment")
    if initial_local and (not inspect_offline or not local_user or local_menu or retain_local or view_only):
        raise ValueError("environment")
    if bind_view and (not inspect_offline or not local_user or retain_local):
        raise ValueError("environment")
    if pair_local and (not inspect_offline or not local_menu or not local_user or retain_local):
        raise ValueError("environment")
    if retain_local and (not local_user or not inspect_offline or local_menu):
        raise ValueError("environment")
    if local_menu and (not local_user or not (spark_only or pair_local or bind_view)):
        raise ValueError("environment")
    if local_user and (inspect_offline == spark_only or not preflight or server_login or create
                       or spark_private or spark_menu or title_read or startup_files or controller_files):
        raise ValueError("environment")
    if server_login and (not preflight or not spark_only or inspect_offline or create):
        raise ValueError("environment")
    if preflight and (not (spark_only or inspect_offline) or title_read or startup_files or create):
        raise ValueError("environment")
    if menu_listener and not controller_files:
        raise ValueError("environment")
    if controller_files and (not spark_menu or title_read or startup_files):
        raise ValueError("environment")
    if startup_files and (not (spark_only or spark_menu) or title_read):
        raise ValueError("environment")
    if title_read and not spark_only:
        raise ValueError("environment")
    if attended and not spark_menu:
        raise ValueError("environment")
    if sum((spark_only, spark_private, spark_menu)) > 1:
        raise ValueError("environment")
    if (spark_only or spark_private or spark_menu) and (inspect_offline or create or os.environ.get("BL2_INVITE_FRIEND")
                       or os.environ.get("BL2_PRIVATE_START")):
        raise ValueError("environment")
    if spark_private:
        create = True
    if inspect_offline and (create or os.environ.get("BL2_INVITE_FRIEND") or os.environ.get("BL2_PRIVATE_START")):
        raise ValueError("environment")
    take_snapshot = base.snapshot if inspect_offline else snapshot
    verify_state = isolated_check if inspect_offline else environment
    state = take_snapshot()
    steam = state["steam_pid"]
    pair = os.environ.get("BL2_VERIFIED_LAB_FILES")
    pins = tuple(pair.lower().split(",")) if pair else None
    config_hash = os.environ.get("BL2_VERIFIED_MENU_CONFIG")
    if config_hash is not None:
        config_hash = config_hash.lower()
        if not pins or os.environ.get("BL2_INVITE_FRIEND"):
            raise ValueError("environment")
    verify_state(state, steam, None, pins, config_hash)
    if lab.runtime_missing():
        raise ValueError("runtime")
    root = Path(os.environ["LOCALAPPDATA"])
    game_files, plan = lab.build(GAME, Path(r"D:\BL2\Input\Save0003.sav"),
                                 Path(r"D:\BL2\Input\willow2-sdk.zip"), "empty")
    if preflight:
        fixed, fixed_plan = lab.build(GAME, Path(r"D:\BL2\Input\Save0003.sav"),
                                      Path(r"D:\BL2\Input\willow2-sdk.zip"), "caverns4")
        overlay, args = private_profile.prepare(fixed, fixed_plan, preflight=True)
        if surface_mode is not None:
            args = surface_args(args, surface_mode)
    else:
        overlay, args = private_profile.prepare(game_files, plan, create=create)
    if attended:
        if args.count("-unattended") != 1 or args[0] != "server":
            raise ValueError("environment")
        args = [v for v in args if v != "-unattended"]
    log = base.profile_root(state) / "WillowGame/Logs/Launch.log"
    trial = base.reuse_copy(root, game_files, control, log)
    obs = trial / "sdk_mods"
    out = obs / "private_session.jsonl"
    reports = [out, *(obs / name for name in ("origin.jsonl", "throws.jsonl", "play.jsonl"))]
    if any(item.exists() or item.is_symlink() for item in reports):
        raise ValueError("existing report")
    exe = trial / lab.WIN / "Borderlands2.exe"
    child = None
    changed = []
    try:
        # Only the disposable lab copy is changed, with a byte-verified rollback.
        for rel, data in overlay.items():
            dest = lab.stock(trial / rel)
            if dest.read_bytes() != game_files[rel] or dest.stat().st_nlink != 1:
                raise ValueError("overlay drift")
            backup = control.path / (dest.name + ".original")
            dest.rename(backup)
            changed.append((rel, backup))
            with dest.open("xb") as fp:
                fp.write(data)
        verify_state(take_snapshot(), steam, None, pins, config_hash)
        if control.stopping():
            return "stopped"
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("BL2_", "PYTHON"))}
        if inspect_offline and preflight:
            env["BL2_SERVICE_INSPECT"] = "1"
            if surface_mode is not None:
                env["BL2_SURFACE_MODE"] = surface_mode
        if local_user:
            env["BL2_LOCAL_USER"] = "1"
            if initial_local:
                env["BL2_INITIAL_PLAYER"] = "1"
            if bind_view:
                env["BL2_LOCAL_VIEW"] = "1"
                if view_only:
                    env["BL2_VIEW_ONLY"] = "1"
            if retain_local:
                env["BL2_LOCAL_RETAIN"] = "1"
            if local_menu:
                env["BL2_LOCAL_MENU"] = "1"
            if pair_local:
                env["BL2_LOCAL_PAIR"] = "1"
        if server_login:
            env["BL2_SERVER_LOGIN"] = "1"
        if spark_only:
            env["BL2_SPARK_PROBE"] = "1"
            if trace_decision:
                env["BL2_TRACE_DECISION"] = "1"
            if title_read:
                env["BL2_SPARK_TITLE"] = "1"
        elif spark_private:
            env["BL2_SPARK_PROBE"] = "private"
        elif spark_menu:
            env["BL2_SPARK_PROBE"] = "menu"
        if startup_files or controller_files:
            env["BL2_SPARK_FILES"] = "1"
        if controller_files:
            env["BL2_SPARK_CONTROLLER"] = "1"
            if menu_listener:
                env["BL2_MENU_LISTENER"] = "1"
        if create and os.environ.get("BL2_PRIVATE_START") == "1" and not os.environ.get("BL2_INVITE_FRIEND"):
            env["BL2_PRIVATE_START"] = "1"
        elif create and os.environ.get("BL2_INVITE_FRIEND"):
            env["BL2_INVITE_FRIEND"] = os.environ["BL2_INVITE_FRIEND"]
            env["BL2_INVITE_SIGNAL"] = str(Path(__file__).resolve().parents[3] / control.path.name / "INVITE")
        child = subprocess.Popen([str(exe), *args], cwd=exe.parent, env=env)
        control.pid = child.pid
        control.write("starting")
        deadline = time.monotonic() + (300 if local_user or surface_mode or trace_decision
                                       else 120 if controller_files else 900)
        previous = None
        while child.poll() is None and time.monotonic() < deadline:
            if control.stopping():
                return "stopped"
            s = take_snapshot()
            verify_state(s, steam, child.pid, pins, config_hash)
            summary = dict(udp=bool(s["game"]))
            phase = "loading"
            if out.is_file():
                if lab.stock(out).stat().st_size > 512000:
                    raise ValueError("report size")
                with out.open("rb") as fp:
                    records = [json.loads(line) for line in fp if line.endswith(b"\n")]
                samples = [v for v in records if v.get("action") == "sample"]
                if local_menu and samples:
                    raise ValueError("unexpected travel")
                if local_user and any(v.get("action") == "local_finish" for v in records):
                    return "stopped"
                if trace_decision and any(v.get("action") == "sp_finish" for v in records):
                    return "stopped"
                if server_login and any(v.get("action") == "server_finish" and v.get("passed") is False
                                        for v in records):
                    return "stopped"
                if controller_files:
                    if samples:
                        raise ValueError("unexpected travel")
                    if any(v.get("action") == "sp_finish" for v in records):
                        return "stopped"
                if any(v["status"] in ("active", "conflicting") and
                       (v["flags"].get("bShouldAdvertise") is not False or
                        v["flags"].get("NumPublicConnections") != 0 or
                        v["flags"].get("bAllowJoinViaPresence") is not False or
                        v["flags"].get("bIsLanMatch") is not False)
                       for v in samples):
                    raise ValueError("visibility")
                if samples:
                    latest = samples[-1]
                    dlc = check_dlc.check_dlc(obs, fixed=True)["ready"] if preflight else check_dlc.check_dlc(obs)["ready"]
                    previous, fresh, live = session_sample(samples, time.monotonic(), previous)
                    summary.update(auth=fresh and latest["logged_in"] is True,
                                   eligible=fresh and latest["eligible"] is True,
                                   session=live, dlc=dlc)
                    phase = "observing"
                    if (surface_mode and fresh and dlc and latest["eligible"] is True
                            and len(samples) >= 3 and not live
                            and any(v.get("action") == "surface_scan" and v.get("stage") == "arrival"
                                    for v in records)):
                        return "stopped"
                    if all(summary.values()):
                        phase = "private_session"
                    elif fresh:
                        summary.update(session_diagnostic(latest))
            control.write(phase, summary)
            time.sleep(2)
        return "exited" if child.poll() is not None else "timeout"
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=20)
        for rel, backup in reversed(changed):
            dest = trial / rel
            if backup.read_bytes() != game_files[rel] or dest.is_symlink():
                raise ValueError("restore")
            if dest.exists():
                dest.rename(control.path / (dest.name + ".experimental"))
            backup.rename(dest)
        for item in reports:
            if item.is_file() and not item.is_symlink():
                item.rename(control.path / item.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--control-dir", type=Path, required=True)
    parser.add_argument("--create-private", action="store_true")
    parser.add_argument("--caverns-preflight", action="store_true",
                        help="Four-slot world. Use --spark-only or --inspect-offline. Never advertises.")
    parser.add_argument("--inspect-offline", action="store_true")
    parser.add_argument("--trace-decision", action="store_true",
                        help="Observe a single native Spark request without a viewport in four-slot preflight.")
    parser.add_argument("--surface-mode", choices=tuple(SURFACE_MODES),
                        help="Offline four-slot trial. Compare native startup without creating a local player.")
    parser.add_argument("--local-user", action="store_true",
                        help="Caverns test only. One local user without an actor, no online session creation.")
    parser.add_argument("--local-menu", action="store_true",
                        help="Use the local user only in the dedicated MenuMap. Stop before map travel.")
    parser.add_argument("--retain-local", action="store_true",
                        help="Offline comparison only. Keep the two new objects alive until process exit.")
    parser.add_argument("--pair-local", action="store_true",
                        help="Offline MenuMap only. Pair an unpossessed controller and verify for ten seconds.")
    parser.add_argument("--bind-view", action="store_true",
                        help="Offline only. Associate the engine-owned non-rendering viewport client.")
    parser.add_argument("--view-only", action="store_true",
                        help="Offline with --bind-view. Observe attachment without ever creating a player.")
    parser.add_argument("--initial-local", action="store_true",
                        help="Offline only. Ask the engine to select the initial player without an actor.")
    parser.add_argument("--server-login", action="store_true",
                        help="Check native GameInfo login once in the four-slot online preflight")
    parser.add_argument("--spark-only", action="store_true")
    parser.add_argument("--spark-private", action="store_true")
    parser.add_argument("--spark-menu", action="store_true")
    parser.add_argument("--attended", action="store_true")
    parser.add_argument("--title-read", action="store_true")
    parser.add_argument("--startup-files", action="store_true")
    parser.add_argument("--controller-files", action="store_true")
    parser.add_argument("--menu-listener", action="store_true")
    cli = parser.parse_args()
    control = base.ServerControl(cli.control_dir)
    try:
        phase = launch(control, cli.create_private, inspect_offline=cli.inspect_offline, spark_only=cli.spark_only,
                       spark_private=cli.spark_private, spark_menu=cli.spark_menu, attended=cli.attended,
                       title_read=cli.title_read, startup_files=cli.startup_files,
                       controller_files=cli.controller_files, menu_listener=cli.menu_listener,
                       preflight=cli.caverns_preflight, server_login=cli.server_login, local_user=cli.local_user,
                       local_menu=cli.local_menu, retain_local=cli.retain_local, pair_local=cli.pair_local,
                       bind_view=cli.bind_view, initial_local=cli.initial_local, view_only=cli.view_only,
                       surface_mode=cli.surface_mode, trace_decision=cli.trace_decision)
        control.write(phase)
    except Exception as exc:
        # Never copy untrusted exception messages or paths into telemetry.
        control.write("failed", dict(runtime=isinstance(exc, OSError), network=isinstance(exc, subprocess.SubprocessError),
                                     **{k: str(exc) == k for k in ("environment", "visibility", "restore")}))
        raise SystemExit(2)
