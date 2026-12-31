#!/usr/bin/env python3
"""Export an isolated round50 source tree. No Steam, saves, Git or network required."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
PATCH_SHA256 = "a7b26e092dc1bf1b89fb0df778e59d809b5f2d0595e40a9294a6c3fc8e731039"
BASE_SHA256 = "8a7c5c916996ac16a2dd9b38c1274749a0a081805b9eb437151d37c24ac4d53d"
RESULT_SHA256 = "ce374b77587d4694620e811d0e4ccfd204187c441f778f0e6509df1ac9d00232"
INIT_TEST_SHA256 = "c3fb3b9783de9b8ac4597273ed68918fd2bc2f3c27d32e24c374e24c82fa21a5"

# Exact inputs only. Never copy a checkout, previous trial, generated client,
# local launcher, observer directory or file selected via a recursive glob.
SOURCES = """
ai_watch.py broadcast.py campaign.py compare_ai.py compare_dialog.py compare_garage.py
compare_init.py compare_summary.py dialog_watch.py discovery.py dlc_trace.py evidence.py
garage_probe.py guest_travel.py guest_travel_evidence.py init_watch.py inside.py join_flow.py
journal_resume.py lab.py lan_peer.py loader_trial.py lzo1x.py map_start.py
menu_view.py mission_track.py normal_lan.py observe.py options.py peer_stdio.py
platform_lab.py play_probe.py prepare_lan.py private_audio.py read_wsg.py reconnect_evidence.py
sensor.py shot_origin.py steam_session.py test_ai_watch.py test_broadcast.py test_compare_ai.py
test_compare_dialog.py test_compare_garage.py test_compare_init.py test_compare_summary.py
test_completed_world.py test_dialog_watch.py test_discovery.py test_dlc_trace.py
test_evidence.py test_garage_probe.py test_guest_travel.py test_guest_travel_evidence.py
test_join_flow.py test_journal_resume.py test_lan_peer.py test_listen_session.py
test_listen_watch.py test_loader_trial.py test_map_start.py test_mission_track.py
test_normal_lan.py test_play_probe.py test_private_audio.py test_ps_reconnect.py
test_reconnect_evidence.py test_reconnect_peer.py test_reference.py test_roundtrip_session.py
test_sensor.py test_shot_origin.py test_throw_probe.py throw_probe.py world_seed.py
BL2-LAN.ps1
""".split()
ADDED = ["test_round50_resume.py", "test_restore_selection.py", "test_selection_transport.py"]


def read_source(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file for {path.name}")
    return path.read_bytes().replace(b"\r\n", b"\n")


def verify(files, expected):
    digest = sha256()
    for name in sorted(files):
        digest.update(name.encode("ascii") + b"\0" + sha256(files[name]).digest())
    if digest.hexdigest() != expected:
        raise ValueError("Source mismatch. Use the root, patch and preparation script from the same revision.")


def prepare(root, destination):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a destination that does not exist")
    diff = read_source(HERE / "round50.patch")
    if sha256(diff).hexdigest() != PATCH_SHA256:
        raise ValueError("Unexpected round50.patch")
    files = {name: read_source(root / name) for name in SOURCES}
    # The PowerShell tests read the generic template. Keep examples anonymous.
    template = "BL2-LAN.ps1"
    files[template] = re.sub(rb"(-Login )[a-zA-Z0-9_.-]+@alias\b", rb"\1utente@alias", files[template])
    verify(files, BASE_SHA256)

    with tempfile.TemporaryDirectory(prefix="round50-") as work:
        stage = Path(work)
        for name, data in files.items():
            (stage / name).write_bytes(data)
        subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "-p1", "--silent"],
                       input=diff, cwd=stage, check=True)
        files = {name: read_source(stage / name) for name in SOURCES + ADDED}
        verify(files, RESULT_SHA256)

    # The standalone observer test is unchanged and absent in older exports.
    test = root / "test_init_watch.py"
    if test.exists() or test.is_symlink():
        data = read_source(test)
        if sha256(data).hexdigest() != INIT_TEST_SHA256:
            raise ValueError("Unexpected test_init_watch.py")
        files[test.name] = data
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in files.items():
        with (destination / name).open("xb") as out:
            out.write(data)
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for the experimental copy")
    parser.add_argument("--source", type=Path, default=HERE.parents[1],
                        help="Base source tree if this script and patch were extracted separately")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        count = prepare(args.source.resolve(strict=True), args.destination)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Prepared {count} files in {args.destination}")


if __name__ == "__main__":
    main()
