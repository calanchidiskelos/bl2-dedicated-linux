"""Assemble native server profiles from verified Windows sources."""
import ast
import os
from pathlib import Path
import re

from campaign import campaign, completed_seed, visited_stations
from private_audio import audio_settings
from read_wsg import decode_wsg

FIXED_PROFILES = ("caverns", "caverns4")
PROFILES = ("empty", "round50", *FIXED_PROFILES)
TARGET = "Interlude_P"
CAVERNS = "Caverns_P"
CAVERN_LAYERS = tuple("Caverns_" + name for name in
                       ("Audio", "Combat", "Dynamic", "FX", "Light", "Skybox", "Top"))
OPTIONS = "?dedicated=true?bIsLanMatch=true?MaxPlayers=1"
# Borderlands2.exe receives the server command directly. Launcher.exe consumes -NoLauncher.
WINDOW_ARGS = ("-Windowed", "-ResX=720", "-ResY=576")
ARGS = ("server", TARGET + OPTIONS, "-log", "-forcelogflush", "-unattended",
        "-NoStartupMovies", *WINDOW_ARGS)
RESUME = ("BL2_LAB_RESUME", "BL2_SELECTION_RECOVERY", "BL2_DELAY_REOPEN", "BL2_EARLY_RETURN")


def arguments(profile):
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    if profile in FIXED_PROFILES:
        return [ARGS[0], CAVERNS + options(profile), *ARGS[2:]]
    return list(ARGS)


def options(profile):
    return OPTIONS.replace("MaxPlayers=1", "MaxPlayers=4") if profile == "caverns4" else OPTIONS


def _caverns(source, profile):
    """Adapt only known code in the pinned export, never mission or station data."""
    def once(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("Unexpected fixed-map template")
        source = source.replace(old, new)

    # Keep the loader's 73 original station names. The map lock is enforced on
    # the server, independently of what the client shows in the terminal.
    source = source.replace("'interlude_p'", "'caverns_p'").replace("'Interlude_P'", "'Caverns_P'")
    once("world.ServerTravel('Interlude_P" + OPTIONS + "',True,False)",
         "world.ServerTravel('Caverns_P" + OPTIONS + "',True,False)")
    once("elif len(requested)!=6:return",
         f"elif sorted(str(x.PackageName) for x in requested)!={sorted(CAVERN_LAYERS)!r}:return")
    once("elif loaded!=6 or visible!=loaded:return",
         "elif loaded!=len(requested) or visible!=loaded:return")
    capacity = 4 if profile == "caverns4" else 1
    if capacity == 4:
        # Keep the one-guest profile untouched. Never write open-slot counters.
        for marker, count in (("world.Game.MaxPlayers!=1", 10), ("int(world.Game.MaxPlayers)==1", 1),
                              (OPTIONS, 3), ("NumPublicConnections=1", 1)):
            if source.count(marker) != count:
                raise ValueError("Unexpected capacity template")
            source = source.replace(marker, marker[:-1] + "4")
    fixed = Path(__file__).with_name("fixed_travel.py").read_text(encoding="utf-8")
    once("GUEST_TRAVEL = None", "GUEST_TRAVEL = None\n" + fixed +
         f"\nFIXED_TRAVEL = FixedTravel(unrealsdk, DEST.with_name('fixed_travel.jsonl'), capacity={capacity})")
    once("        LAN.observe(world,engine)\n    if (TRAVEL_TARGET",
         "        if FIXED_TRAVEL.ready(world,engine):\n"
         "            LAN.observe(world,engine)\n    if (TRAVEL_TARGET")
    if capacity == 4:
        status = Path(__file__).with_name("community_status.py").read_text(encoding="utf-8")
        # PrivateSession derives from LanSession. Check the exact class before
        # creating a LAN heartbeat, including in the four-slot online preflight.
        once("travel_attempted=False\nLIFECYCLE=", status +
             "\nCOMMUNITY_STATUS = (CommunityStatus(unrealsdk, FIXED_TRAVEL, DEST.with_name('community_status.json'))"
             "\n                    if type(LAN) is LanSession else None)\ntravel_attempted=False\nLIFECYCLE=")
        once("        global last\n        if count>=MAX_ROWS:return",
             "        global last\n"
             "        if COMMUNITY_STATUS is not None and event=='Engine.GameInfo:Timer':\n"
             "            COMMUNITY_STATUS.poll(obj)\n"
             "        if count>=MAX_ROWS:return")
    return source


def reference(path: Path):
    """Read a single WSG. Never use a default slot or copy player data."""
    if (not re.fullmatch(r"Save[0-9A-Fa-f]{4}\.sav", path.name) or path.is_symlink()
            or not path.is_file() or Path(os.path.abspath(path)) != path.resolve(strict=True)):
        raise ValueError("Expected a regular PC reference save")
    with path.open("rb") as stream:
        data = stream.read(262169)
    if not 24 < len(data) <= 262168:
        raise ValueError("Invalid reference size")
    try:
        return project(decode_wsg(data))
    except (ValueError, StopIteration, TypeError, IndexError, OverflowError) as exc:
        raise ValueError("Invalid or incompatible UVHM level 50 reference") from exc


def project(decoded):
    seed = completed_seed(decoded)
    stations = visited_stations(decoded)
    if (seed["level"] != 50 or len(stations) != 73
            or not {"Interlude", "Sanctuary"}.issubset(stations)
            or campaign(decoded)["station"] != "Sanctuary"):
        raise ValueError("Unexpected level or station list")
    return seed, stations


def engine_ini(data, profile):
    """Apply the same dedicated options to a private, disposable INI only."""
    if profile not in PROFILES or data.count(b"Map=MenuMap.umap") != 2 or data.count(b";LocalOptions=?listen") != 1:
        raise ValueError("Unexpected profile or engine defaults")
    data = data.replace(b";LocalOptions=?listen", b"LocalOptions=" + options(profile).encode("ascii"))
    if profile == "round50":
        driver = b"[IpDrv.TcpNetDriver]\r\nInitialConnectTimeout=60.0\r\nConnectionTimeout=30.0\r\n"
        if data.count(driver) != 1:
            raise ValueError("Unexpected private LAN config")
        data = data.replace(driver, driver.replace(b"=60.0", b"=120.0").replace(b"=30.0", b"=120.0"))
        data = data.replace(b"[Core.System]", b"[Core.System]\r\n-Suppress=DevNet")
    return audio_settings(data)


def _guest_reader(source):
    """Extract only the remote controller lookup from the verified level-50 export."""
    functions = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name == "gp_guest"]
    if len(functions) != 1:
        raise ValueError("Expected one guest reader")
    fn = functions[0]
    calls = {ast.unparse(node.func) for node in ast.walk(fn) if isinstance(node, ast.Call)}
    if (fn.decorator_list or fn.returns or getattr(fn, "type_params", ())
            or ast.unparse(fn.args) != "world, engine"
            or calls != {"globals", "globals().get", "str", "lt_package", "iw_interlude", "iw_remote_pri"}):
        raise ValueError("Unexpected guest reader dependencies")
    return ast.get_source_segment(source, fn) + "\n"


def observer(server: Path, seed, stations, profile):
    """Compile the SDK entry point without importing UnrealSDK or running it."""
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    guest = profile == "round50"

    def read(name):
        return (server / (name + ".py")).read_text(encoding="utf-8")

    def parts(*names):
        return "\n".join(read(name) for name in names) + "\n"

    # Keep the original execution order. These scripts share globals
    # inside sdk_mods/__main__.py, including during their constructors.
    bindings = {
        "TRAVEL_TARGET": repr(TARGET),
        "LAN": "LanSession(unrealsdk, TRAVEL_TARGET, DEST.with_name('lan.jsonl'), refresh=False, campaign_level=50)",
        "TRACE": "DlcTrace(DEST.with_name('dlc.jsonl'), hooks, before=True, compatibility=True)",
        "INIT_WATCH": "InitWatch(DEST.with_name('startup.jsonl'), unrealsdk, guest=True, listen=False)",
        "WORLD_SEED": f"WorldSeed(unrealsdk, INIT_WATCH, {seed!r},{TARGET!r})",
        "JOIN_FLOW": "JoinFlow(DEST.with_name('join.jsonl'), INIT_WATCH, 'selection')",
        "MISSION_TRACK": "MissionTrack(DEST.with_name('mission.jsonl'), INIT_WATCH, WORLD_SEED)",
        "MAP_START": "MapStart(DEST.with_name('map_start.jsonl'), MISSION_TRACK)",
        "WORLD_COMPARE": "InitCompare(DEST.with_name('compare.jsonl'), INIT_WATCH)",
        "LOADER_TRIAL": (f"LoaderTrial(DEST.with_name('loader.jsonl'), WORLD_SEED, {stations!r}, "
                         "first_layer=False, defer=False, route=False, refresh_dynamic=False, "
                         "garage=False, check=False)"),
    }
    modules = {
        "JOIN_FLOW": ("join_flow",),
        "MISSION_TRACK": ("mission_track",),
        "MAP_START": ("garage_probe", "map_start"),
        "WORLD_COMPARE": (() if guest else ("dialog_watch", "ai_watch")) + (
            "compare_dialog", "compare_ai", "compare_garage", "compare_init"),
        "LOADER_TRIAL": ("loader_trial",),
    }
    if guest:
        modules.update(PLAY_PROBE=("shot_origin", "play_probe", "throw_probe"), AI_WATCH=("ai_watch",),
                       DIALOG_WATCH=("dialog_watch",), GUEST_TRAVEL=("guest_travel",))
        bindings.update(
            AI_WATCH="AIWatch(DEST.with_name('ai.jsonl'), MISSION_TRACK)",
            DIALOG_WATCH="DialogWatch(DEST.with_name('dialog.jsonl'), MISSION_TRACK)",
            PLAY_PROBE=("PlayProbe(DEST.with_name('play.jsonl'), INIT_WATCH, fix_origin=True, instant=True)"
                        "\nPLAY_PROBE.tracking=True"),
            GUEST_TRAVEL=("GuestTravel(DEST.with_name('guest_travel.jsonl'), LOADER_TRIAL, "
                          "reconnect=True,cleanup=True,keep_lan=False,round_trip=True,lan_ip=False,"
                          "source_cleanup=False,purge_window=False,native_rejoin=True,recover_dust=True)"),
        )
    source = read("sensor")
    if profile in FIXED_PROFILES:
        # Substitute the private reference only after adapting the code.
        bindings["WORLD_SEED"] = "WorldSeed(unrealsdk, INIT_WATCH, __FIXED_SEED__, TRAVEL_TARGET)"
        bindings["LOADER_TRIAL"] = bindings["LOADER_TRIAL"].replace(repr(stations), "__FIXED_STATIONS__")
    for key, value in bindings.items():
        marker = key + " = None"
        if source.count(marker) != 1:
            raise ValueError(f"Unknown sensor template for {key}")
        code = parts(*modules[key]) if key in modules else ""
        if not guest and key == "MISSION_TRACK":
            # MissionTrack.player also runs after a first admission to empty.
            # The shared SDK namespace skips mission_track's standalone imports.
            code = _guest_reader(read("play_probe")) + code
        source = source.replace(marker, code + key + " = " + value)
    source = parts("discovery", "world_seed", "init_watch", "dlc_trace") + source
    if profile in FIXED_PROFILES:
        source = _caverns(source, profile)
        if source.count("__FIXED_SEED__") != 1 or source.count("__FIXED_STATIONS__") != 1:
            raise ValueError("Unexpected campaign template")
        source = re.sub(r"__FIXED_(SEED|STATIONS)__",
                        lambda m: repr(seed if m[1] == "SEED" else stations), source)
    compile(source, "sdk_mods/__main__.py", "exec")
    return source.encode("utf-8")
