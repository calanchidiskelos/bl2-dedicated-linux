"""Run the menu with the original INI in the disposable BL2Test copy only."""
import os
from pathlib import Path
import re
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.windows import lab_windows as lab, run_empty as base

GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2")
MAIN = Path("sdk_mods/__main__.py")
ARGS = ("-Windowed", "-ResX=640", "-ResY=360", "-NoStartupMovies", "-forcelogflush", "-nosound")
CHECK_INTERVAL = 12


def _cloud_off(data):
    if len(data) > 4 * 1024 * 1024:
        return False
    entries = re.findall(rb'"49520"\s*\{([^{}]*)\}', data)
    return len(entries) == 1 and re.findall(rb'"cloudenabled"\s*"([^"]*)"', entries[0], re.I) == [b"0"]


def _steam_profile(expected):
    """Keep the original profile directory in memory only. Do not read the live save index."""
    root = GAME.parent.parent.parent / "userdata"
    if root.resolve(strict=True) != root:
        raise ValueError("environment")
    users = [p for p in root.iterdir() if p.is_dir()]
    if (len(users) != 1 or not re.fullmatch(r"[1-9][0-9]{0,9}", users[0].name)
            or users[0].resolve(strict=True) != users[0] or expected is not None and users[0] != expected):
        raise ValueError("environment")
    path = lab.stock(users[0] / "7/remote/sharedconfig.vdf")
    with path.open("rb") as stream:
        if not _cloud_off(stream.read(4 * 1024 * 1024 + 1)):
            raise ValueError("environment")
    return users[0]


def _check_state(state, online, steam, profile, child_pid=None):
    """The snapshot provider enforces the online topology or identifies the isolated lab."""
    private_lab = not online
    if (Path.home() != Path(r"C:\Users\BL2Test") or Path(state["docs"]) != Path.home() / "Documents"
            or state["admin"] is not False or state["desktop"] is not True
            or state["isolated"] is not False or state["private_lab"] is not private_lab
            or state["steam"] is not True or not steam or state["steam_pid"] != steam
            or not state["steam_path"] or Path(state["steam_path"]) != GAME.parent.parent.parent / "steam.exe"):
        raise ValueError("environment")
    if (state["servers"] != ([] if child_pid is None else [child_pid])
            or any(child_pid is None or pid != child_pid for pid in state["game"] + state["beacon"])):
        raise ValueError("busy")
    return _steam_profile(profile)


def run(control, online):
    if Path.home() != Path(r"C:\Users\BL2Test"):
        raise ValueError("environment")
    slots_safe = base.no_local_slots
    if online:
        from experiments.windows import run_private
        take_snapshot = run_private.snapshot
        pins = os.environ.get("BL2_VERIFIED_LAB_FILES")
        pins = tuple(pins.lower().split(",")) if pins else None
        config_hash = os.environ.get("BL2_VERIFIED_MENU_CONFIG")
        if config_hash:
            config_hash = config_hash.lower()

        def preflight(state):
            run_private.environment(state, state["steam_pid"], pins=pins, config_hash=config_hash)

        def slots_safe(state):
            return run_private.lab_slots(state, config_hash)
    else:
        take_snapshot = base.snapshot

        def preflight(state):
            if not base.cloud_disabled(GAME, state, reuse=True):
                raise ValueError("environment")

    state = take_snapshot()
    steam = state["steam_pid"]
    profile = _check_state(state, online, steam, None)
    preflight(state)
    defaults = lab.verify_game(GAME)
    files, _ = lab.build(GAME, Path(r"D:\BL2\Input\Save0003.sav"),
                         Path(r"D:\BL2\Input\willow2-sdk.zip"), "empty")
    root = Path(os.environ["LOCALAPPDATA"])
    game_dir = base.profile_root(state) / "WillowGame"
    trial = base.reuse_copy(root, files, control, game_dir / "Logs/Launch.log")
    obs = trial / "sdk_mods"
    report = obs / "lobby.jsonl"
    if report.exists() or report.is_symlink():
        raise ValueError("report")
    sensor = (Path(__file__).with_name("spark_path.py").read_bytes() + b"\n"
              + Path(__file__).with_name("lobby_probe.py").read_bytes())
    compile(sensor, str(MAIN), "exec")
    if (lab.stock(trial / lab.CONFIG).read_bytes() != files[lab.CONFIG]
            or lab.stock(trial / MAIN).read_bytes() != files[MAIN]):
        raise ValueError("overlay")
    changed = []
    child = None
    try:
        for relative, content in ((lab.CONFIG, defaults), (MAIN, sensor)):
            file = lab.stock(trial / relative)
            if file.stat().st_nlink != 1:
                raise ValueError("link")
            copy = control.path / (file.name + ".original")
            file.rename(copy)
            changed.append((file, copy))
            with file.open("xb") as fp:
                fp.write(content)
        if control.stopping():
            return "stopped"
        exe = trial / lab.WIN / "Borderlands2.exe"
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("BL2_", "PYTHON"))}
        state = take_snapshot()
        _check_state(state, online, steam, profile)
        preflight(state)
        if control.stopping():
            return "stopped"
        child = subprocess.Popen([str(exe), *ARGS], cwd=exe.parent, env=env)
        control.pid = child.pid
        deadline = time.monotonic() + 900
        next_check = time.monotonic() + CHECK_INTERVAL
        while child.poll() is None and time.monotonic() < deadline:
            if control.stopping():
                return "stopped"
            now = time.monotonic()
            if now >= next_check:
                state = take_snapshot()
                if child.poll() is not None:
                    break
                _check_state(state, online, steam, profile, child.pid)
                next_check = now + CHECK_INTERVAL
            if not slots_safe(state):
                raise ValueError("slot")
            active = report.is_file() and lab.stock(report).stat().st_size > 0
            control.write("menu_probe" if active else "starting")
            time.sleep(2)
        return "exited" if child.poll() is not None else "timeout"
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=20)
        for file, copy in reversed(changed):
            if file.exists():
                file.rename(control.path / (file.name + ".trial"))
            copy.rename(file)
        if report.is_file() and not report.is_symlink():
            report.rename(control.path / report.name)


if __name__ == "__main__":
    control = base.ServerControl(Path(sys.argv[1]))
    try:
        phase = run(control, sys.argv[2] == "online")
        control.write(phase)
    except Exception as exc:
        control.write("failed", {k: str(exc) == k for k in ("environment", "busy", "overlay", "slot", "report")})
        raise SystemExit(2)
