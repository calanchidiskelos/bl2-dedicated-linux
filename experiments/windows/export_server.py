"""Export the dedicated diagnosi50 sources offline with Python and Git for Windows."""

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTICS = (
    "test_closure_diagnostics.py", "clock_samples.py", "timeline.py", "measure.py", "test_measure.py",
)
# LF-normalised round50, server.patch and the five diagnostic sources. This
# also catches a successful git apply that silently skipped a patch path.
SERVER_SHA256 = "edd3549902ecef349fef68ff7efce374a44f241630c8b7033402778ca13cf181"


def _git_apply(command, *, input, cwd, check):
    """Translate only the two exporters' pinned GNU patch invocation."""
    if command != ["patch", "--batch", "--forward", "--fuzz=0", "-p1", "--silent"] or not check:
        raise ValueError("Unexpected patch invocation")
    git = shutil.which("git")
    if not git:
        raise FileNotFoundError("Git must be on PATH to export the server")
    # Keep git apply outside any enclosing checkout, even for an in-repo temp dir.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CEILING_DIRECTORIES=Path(cwd).resolve().parent.as_posix(),
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run([git, "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", "-p1", "-"],
                   input=input, cwd=cwd, env=env, check=True)


def _exporter(profile):
    # Load private copies so the Linux exporters and the global subprocess
    # module stay unchanged. Both exporters verify their patch before applying it.
    path = ROOT / "experiments" / profile / "prepare.py"
    spec = importlib.util.spec_from_file_location(profile + "_export", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.subprocess = SimpleNamespace(run=_git_apply)
    return module


def export_server(destination: Path) -> int:
    """Create one new source directory without guest variants or VPS limits."""
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a destination that does not exist")
    base = _exporter("round50")
    diagnostic = _exporter("diagnosi50")
    with TemporaryDirectory(prefix="bl2-export-", dir=destination.parent) as tmp:
        server = Path(tmp) / "server"
        base.prepare(ROOT, server)
        diagnostic.apply(server, "server")
        for name in DIAGNOSTICS:
            with (server / name).open("xb") as out:
                out.write(diagnostic.source(diagnostic.HERE / name))
        # Keep the anonymised BL2-LAN.ps1 template for test_ps_reconnect.py.
        files = {path.name: base.read_source(path) for path in server.iterdir()}
        base.verify(files, SERVER_SHA256)
        server.rename(destination)
    return len(files)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path, help="New folder inside an existing directory")
    args = cli.parse_args()
    try:
        count = export_server(args.destination)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"{error}\n")
    print(f"Exported {count} dedicated source files.")
