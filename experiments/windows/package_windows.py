"""Build the two reviewed Windows downloads in a new directory."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from experiments.windows import community_client, export_server

WINDOWS = """
COMMUNITY.md NOTE-TECNICHE.md README.md RISORSE.md SPARK.md check_dlc.py check_empty.py check_guest.py
community_bridge.py community_client.py community_status.py compose.py export_server.py
fixed_travel.py lab_windows.py lobby_client.py lobby_compare.py lobby_probe.py
package_windows.py portable_tests.py private_invite.py private_profile.py private_session.py
run_empty.py run_private.py spark_decision.py spark_path.py surface_scan.py test_check_dlc.py
test_check_empty.py test_check_guest.py test_community_bridge.py test_community_client.py
test_community_status.py test_community_tls.py test_export_server.py test_fixed_travel.py
test_lab_windows.py test_lobby_client.py test_lobby_compare.py test_lobby_probe.py
test_online_index.py test_private_invite.py test_private_profile.py test_private_session.py
test_run_empty.py test_serve.py test_server_seed.py test_spark_decision.py test_spark_path.py
test_surface_scan.py
""".split()
REFERENCE = "input/Save0003.sav"
REFERENCE_SHA256 = "d261066b432f697f6729ff6c39d349acea29f23795eacf8507bd69d2d42b50ed"
SERVER = "BL2-Server-Windows-Caustic-Caverns.zip"
CLIENT = "BL2-Community-Windows.zip"


def read_file(path):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"Expected a single, regular file: {path.name}")
    return path.read_bytes()


def archive(path, files):
    with ZipFile(path, "x") as output:
        for name, data in sorted(files.items()):
            # A common timestamp and stable ordering make repeat builds comparable.
            info = ZipInfo(name)
            info.create_system = 0
            info.external_attr = 0x20
            output.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(path) as check:
        if sorted(check.namelist()) != sorted(files) or any(check.read(k) != v for k, v in files.items()):
            raise ValueError("Invalid archive")
    return sha256(path.read_bytes()).hexdigest()


def build(destination):
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a fresh output directory")
    # Only the reduced world reference is suitable for the public archive.
    reference = read_file(ROOT / REFERENCE)
    if sha256(reference).hexdigest() != REFERENCE_SHA256:
        raise ValueError("Refusing to distribute a different save")
    server = export_server.verified_sources()
    server[REFERENCE] = reference
    # Preserve the PDF bytes, including annotations and embedded provenance.
    server["experiments/windows/Borderlands2_Link_Server.pdf"] = read_file(HERE / "Borderlands2_Link_Server.pdf")
    for name in ["README.md", *("experiments/windows/" + f for f in WINDOWS + ["LEGGIMI-CLIENT.txt"])]:
        server[name] = read_file(ROOT / name).replace(b"\r\n", b"\n")
    with TemporaryDirectory(dir=destination.parent) as tmp:
        tmp = Path(tmp)
        stage = tmp / "downloads"
        stage.mkdir()
        script = community_client.generate(tmp / "BL2-Community.ps1")
        guide = server["experiments/windows/LEGGIMI-CLIENT.txt"]
        client = {script.name: script.read_bytes(), "LEGGIMI.txt": guide.replace(b"\n", b"\r\n")}
        hashes = {SERVER: archive(stage / SERVER, server), CLIENT: archive(stage / CLIENT, client),
                  "Save0003.sav": REFERENCE_SHA256}
        manifest = "".join(f"{digest}  {name}\n" for name, digest in hashes.items())
        (stage / "SHA256SUMS.txt").write_bytes(manifest.encode("ascii"))
        stage.rename(destination)
    return manifest


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    try:
        print(build(cli.parse_args().destination), end="")
    except (OSError, ValueError) as error:
        cli.exit(1, f"{error}\n")
