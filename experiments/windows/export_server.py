"""Export the reviewed Windows server and its offline tests without external tools."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
SOURCES = """
ai_watch.py campaign.py compare_ai.py compare_dialog.py compare_garage.py compare_init.py
compare_summary.py dialog_watch.py discovery.py dlc_trace.py evidence.py garage_probe.py
guest_travel.py guest_travel_evidence.py init_watch.py join_flow.py journal_resume.py
loader_trial.py lzo1x.py map_start.py measure.py mission_track.py normal_lan.py play_probe.py
private_audio.py read_wsg.py reconnect_evidence.py sensor.py shot_origin.py steam_session.py
throw_probe.py world_seed.py
""".split()
TESTS = """
test_ai_watch.py test_closure_diagnostics.py test_compare_ai.py test_compare_dialog.py
test_compare_garage.py test_compare_init.py test_compare_summary.py test_completed_world.py
test_dialog_watch.py test_discovery.py test_dlc_trace.py test_evidence.py test_garage_probe.py
test_guest_travel.py test_guest_travel_evidence.py test_init_watch.py test_join_flow.py
test_journal_resume.py test_listen_session.py test_listen_watch.py test_loader_trial.py
test_map_start.py test_measure.py test_mission_track.py test_normal_lan.py test_play_probe.py
test_private_audio.py test_reconnect_evidence.py test_reference.py test_restore_selection.py
test_round50_resume.py test_roundtrip_session.py test_selection_transport.py test_sensor.py
test_shot_origin.py test_throw_probe.py
""".split()
SERVER_SHA256 = "678cfd71f1f2c3cc18653acaf76fc0d1661d6cd83e3e9960481174b624faab02"


def fingerprint(files):
    """Hash the ordered manifest, including filenames and normalised content."""
    digest = sha256()
    for name in SOURCES + TESTS:
        digest.update(name.encode("ascii") + b"\0" + files[name] + b"\0")
    return digest.hexdigest()


def verified_sources():
    files = {}
    for name in SOURCES + TESTS:
        path = ROOT / name
        if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
            raise ValueError(f"Missing or redirected source: {name}")
        files[name] = path.read_bytes().replace(b"\r\n", b"\n")
    if fingerprint(files) != SERVER_SHA256:
        raise ValueError("Source mismatch in the Windows server or its tests")
    return files


def export_server(destination: Path) -> int:
    """Publish a complete, verified directory without replacing existing files."""
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a destination that does not exist")
    files = verified_sources()
    with TemporaryDirectory(prefix="bl2-export-", dir=destination.parent) as tmp:
        server = Path(tmp) / "server"
        server.mkdir()
        for name, data in files.items():
            (server / name).write_bytes(data)
        server.rename(destination)
    return len(files)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path, help="New folder inside an existing directory")
    args = cli.parse_args()
    try:
        count = export_server(args.destination)
    except (OSError, ValueError) as error:
        cli.exit(1, f"{error}\n")
    print(f"Exported {count} dedicated source files.")
