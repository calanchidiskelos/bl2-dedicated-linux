"""Test every exported server module offline with synthetic Windows fixtures."""
from pathlib import Path
import os
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from experiments.windows.export_server import export_server
if __name__ == "__main__":
    sys.path.pop(0)  # Missing exports must not fall back to the working tree.


def flattened(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flattened(test)
        else:
            yield test


def main():
    # Windows may supply an 8.3 alias for TEMP.
    tempfile.tempdir = str(Path(tempfile.gettempdir()).resolve())
    for key in list(os.environ):
        if key.upper().startswith(("BL2_", "STEAM")):
            del os.environ[key]
    with tempfile.TemporaryDirectory(prefix="bl2-tests-") as tmp:
        source = Path(tmp).resolve() / "server"
        blocked = []

        def audit(event, args):
            if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.startfile", "os.system")):
                blocked.append(event)
                raise PermissionError(event)

        sys.addaudithook(audit)
        export_server(source)
        expected = {p.stem for p in ROOT.glob("test_*.py")}
        exported = {p.stem for p in source.glob("test_*.py")}
        if not expected or expected != exported:
            raise RuntimeError(f"Unexpected test export: {sorted(expected ^ exported)}")
        loader = unittest.TestLoader()
        tests = loader.discover(str(source), pattern="test_*.py")
        if loader.errors:
            raise RuntimeError("\n".join(loader.errors))
        discovered = {case.__class__.__module__ for case in flattened(tests)}
        if discovered != expected:
            raise RuntimeError(f"Unexpected test discovery: {sorted(expected ^ discovered)}")
        count = tests.countTestCases()
        print(f"Windows server: {count} tests in {len(discovered)} modules", flush=True)
        result = unittest.TextTestRunner(verbosity=0).run(tests)
        if blocked:
            print(f"Blocked audit events: {sorted(set(blocked))}", file=sys.stderr)
        return 0 if result.wasSuccessful() and result.testsRun == count and not result.skipped and not blocked else 1


if __name__ == "__main__":
    sys.exit(main())
