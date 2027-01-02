"""Verify or prepare a BL2 Windows trial offline. Never launch Steam or BL2."""
import argparse
from hashlib import file_digest, sha256
import io
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from experiments.windows import compose
from experiments.windows.export_server import export_server
EXE_SHA = "1231b384aea791bc51286664627d03e27d6a77ffd4ec3bb5001186c136504c17"

WIN = Path("Binaries/Win32")
CONFIG = Path("WillowGame/Config/DefaultEngine.ini")
SDK_SHA256 = "e1862ddb282cf845369c9ca1ca70ac180d6104cce25d8a133557fc74e157b4c7"
SDK_FILES = ("ddraw.dll",) + tuple("Plugins/" + name for name in (
    "python3.dll", "python314.dll", "python314.zip", "python314._pth",
    "DLLs/libffi-8.dll", "DLLs/_ctypes.pyd", "unrealsdk.dll", "pyunrealsdk.dll", "unrealsdk.toml"))
RUNTIME = ("msvcp140.dll", "vcruntime140.dll")
MAPS = ("Interlude_P", "Loader", "SanctuaryAir_P")


def local_disk(path):
    """Reject UNC paths and mapped network drives before accessing them."""
    path = Path(os.path.abspath(path))
    if sys.platform == "win32":
        from ctypes import windll
        if not re.fullmatch(r"[a-zA-Z]:", path.drive) or windll.kernel32.GetDriveTypeW(path.anchor) != 3:
            raise ValueError("A local fixed drive is required")
    return path


def stock(path):
    local_disk(path)
    if not path.is_file() or Path(os.path.abspath(path)) != path.resolve(strict=True):
        raise ValueError(f"Missing or redirected file: {path.name}")
    return path


def verify_game(game):
    with stock(game / WIN / "Borderlands2.exe").open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != EXE_SHA:
            raise ValueError("Unexpected BL2 executable")
    manifest = stock(game.parent.parent / "appmanifest_49520.acf").read_bytes()
    for key, expected in ((b"appid", b"49520"), (b"buildid", b"9218157")):
        if re.findall(rb'"' + key + rb'"\s+"([0-9]+)"', manifest, re.I) != [expected]:
            raise ValueError("Unexpected Steam app or build")
    for name in MAPS:
        if stock(game / "WillowGame/CookedPCConsole" / (name + ".upk")).stat().st_size == 0:
            raise ValueError("Empty map")
    stock(game / WIN / "steam_api.dll")
    return stock(game / CONFIG).read_bytes()


def sdk_subset(archive):
    """Pin the official v3.8 zip and read only the files required by the native lab."""
    with stock(archive).open("rb") as stream:
        data = stream.read(12812754)
    if len(data) != 12812753 or sha256(data).hexdigest() != SDK_SHA256:
        raise ValueError("Expected the official Willow2 SDK v3.8 ZIP")
    with ZipFile(io.BytesIO(data)) as sdk:
        return {WIN / name: sdk.read((WIN / name).as_posix()) for name in SDK_FILES}


def runtime_missing():
    # Windows Server x64: BL2, ddraw.dll and the embedded Python are x86.
    if sys.platform != "win32":
        return list(RUNTIME)
    wow = Path(os.environ["SystemRoot"]) / "SysWOW64"
    return [name for name in RUNTIME if not (wow / name).is_file()]


def build(game, save, sdk, profile):
    """Return only disposable overlay files. No raw saves or account data."""
    local_disk(save)
    ini = verify_game(game)
    if profile in compose.FIXED_PROFILES:
        for name in (compose.CAVERNS, *compose.CAVERN_LAYERS):
            if not stock(game / "WillowGame/CookedPCConsole" / (name + ".upk")).stat().st_size:
                raise ValueError("Empty Caverns package")
    files = sdk_subset(sdk)
    seed, stations = compose.reference(save)
    files[CONFIG] = compose.engine_ini(ini, profile)
    with TemporaryDirectory(prefix="bl2-sources-") as tmp:
        server = Path(tmp) / "server"
        export_server(server)
        files[Path("sdk_mods/__main__.py")] = compose.observer(server, seed, stations, profile)
    plan = dict(profile=profile, args=compose.arguments(profile), app=49520, build=9218157,
                level=seed["level"], mode=seed["mode"], missions=len(seed["missions"]),
                stations=len(stations), sdk="3.8",
                environment={k: "1" for k in compose.RESUME} if profile == "round50" else {})
    return files, plan


def stage(destination, game, save, files, plan):
    """Publish a complete new folder next to an empty staging directory."""
    target = local_disk(destination)
    parent = target.parent.resolve(strict=True)
    if (parent != target.parent or target.exists() or target.is_symlink()
            or any(target.is_relative_to(root.resolve()) for root in (ROOT, game.parent.parent, save.parent))
            or {"savedata", "my games", "userdata", "steamapps"} & {s.lower() for s in target.parts}):
        raise ValueError("Choose a new private folder outside the game, profile, saves and repository")
    with TemporaryDirectory(prefix="bl2-stage-", dir=parent) as tmp:
        trial = Path(tmp) / "trial"
        for relative, content in files.items():
            path = trial / "overlay" / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(content)
        (trial / "plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        trial.rename(target)


def inputs(cli):
    cli.add_argument("--game", type=Path, required=True, help="Stock Steam game directory")
    cli.add_argument("--save", type=Path, required=True, help="Private reference, read only")
    cli.add_argument("--sdk", type=Path, required=True, help="Unmodified Willow2 SDK v3.8 ZIP")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    inputs(cli)
    cli.add_argument("--profile", choices=compose.PROFILES, default="empty")
    cli.add_argument("--stage", type=Path, help="Write the private overlay to a new folder. Default: RAM only")
    args = cli.parse_args()
    try:
        files, plan = build(args.game, args.save, args.sdk, args.profile)
        if args.stage:
            stage(args.stage, args.game, args.save, files, plan)
    except (OSError, ValueError, BadZipFile, SyntaxError) as error:
        # Keep user paths, SDK source and data derived from the save out of the report.
        message = str(error) if type(error) is ValueError else type(error).__name__
        cli.exit(1, f"Preparation failed: {message}\n")
    print(json.dumps(dict(profile=args.profile, build=plan["build"], mode=plan["mode"],
                          level=plan["level"], missions=plan["missions"], stations=plan["stations"],
                          sdk_files=len(SDK_FILES), observer_compiled=True, staged=bool(args.stage),
                          missing_system_x86=runtime_missing(), launched=False), sort_keys=True))


if __name__ == "__main__":
    main()
