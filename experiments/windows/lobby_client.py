"""Run the menu with the original INI in the disposable BL2Test copy only."""
import os
from pathlib import Path
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.windows import lab_windows as lab, run_empty as base

GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Borderlands 2")
MAIN = Path("sdk_mods/__main__.py")
ARGS = ("-Windowed", "-ResX=640", "-ResY=360", "-NoStartupMovies", "-forcelogflush", "-nosound")


def run(control, online):
    if Path.home() != Path(r"C:\Users\BL2Test"):
        raise ValueError("environment")
    slots_safe = base.no_local_slots
    if online:
        from experiments.windows import run_private
        state = run_private.snapshot()
        pins = os.environ.get("BL2_VERIFIED_LAB_FILES")
        config_hash = os.environ.get("BL2_VERIFIED_MENU_CONFIG")
        if config_hash:
            config_hash = config_hash.lower()
        run_private.environment(state, state["steam_pid"], pins=tuple(pins.lower().split(",")) if pins else None,
                                config_hash=config_hash)
        def slots_safe(state):
            return run_private.lab_slots(state, config_hash)
    else:
        state = base.snapshot()
        if (state["admin"] or not state["desktop"] or not state["private_lab"] or not state["steam"]
                or not base.cloud_disabled(GAME, state, reuse=True)):
            raise ValueError("environment")
    if state["servers"] or state["game"] or state["beacon"] or not slots_safe(state):
        raise ValueError("busy")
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
        child = subprocess.Popen([str(exe), *ARGS], cwd=exe.parent, env=env)
        control.pid = child.pid
        deadline = time.monotonic() + 900
        while child.poll() is None and time.monotonic() < deadline:
            if control.stopping():
                return "stopped"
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
