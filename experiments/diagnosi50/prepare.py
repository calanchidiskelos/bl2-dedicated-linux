"""Recreate only the BL2 instrumented source trees. Never start Steam or the game."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "round50"
PATCHES = {
    "limits": "2859694735166f9e1484dd8a61a6812a38eee67407c7220d6a386cca690d941e",
    "server": "c79f7716eddc2f991c51e17c977003c6d5e19396c452dd3d9093ec65bc919f7f",
    "diag": "4763602789ad7e8d031c7da8dc2d763751e22b3d28d5319a0fed28bfca6b4920",
    "final": "4f1cb07333687486ad35842e6bb3570c1ed296339a323e6a6bffd09cb13622dc",
    "clock": "e579776815e94eb38799eba6554803e231dfcacba0a963faeb52d19d5c2c092a",
}


def source(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular source file for {path.name}")
    return path.read_bytes().replace(b"\r\n", b"\n")


def apply(path, variant):
    data = source(HERE / (variant + ".patch"))
    if sha256(data).hexdigest() != PATCHES[variant]:
        raise ValueError(f"Unexpected {variant} patch")
    subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "--silent"],
                   input=data, cwd=path, check=True)


def prepare(destination, vps_limits=False):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a destination that does not exist")
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp)
        server = stage / "bl2-round50"
        guest = stage / "guest"
        subprocess.run([sys.executable, "-I", "-B", str(BASE / "prepare.py"), str(server)], check=True)
        apply(server, "server")
        if vps_limits:
            apply(server, "limits")
        for name in ("test_closure_diagnostics.py", "clock_samples.py", "timeline.py", "measure.py", "test_measure.py"):
            (server / name).write_bytes(source(HERE / name))
        guest.mkdir(mode=0o700)
        for name in ("lan_client.py", "test_lan_client.py", "guest_peer.py"):
            (guest / name).write_bytes(source(BASE / "guest" / name))
        for variant in ("diag", "final", "clock"):
            name = variant + "_client.py"
            original = "lan_client.py" if variant == "diag" else "diag_client.py"
            shutil.copyfile(guest / original, guest / name)
            apply(guest, variant)
            (guest / ("test_" + name)).write_bytes(source(HERE / ("test_" + name)))
        destination.mkdir(mode=0o700)
        for tree in (server, guest):
            tree.rename(destination / tree.name)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--vps-limits", action="store_true",
                     help="Export the test VPS resource settings instead of the round50 defaults")
    args = cli.parse_args()
    try:
        prepare(args.destination, args.vps_limits)
    except (ValueError, OSError, subprocess.CalledProcessError) as err:
        cli.exit(1, f"{err}\n")
