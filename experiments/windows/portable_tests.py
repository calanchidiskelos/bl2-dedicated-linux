"""Run diagnosi50 tests on Windows, without Steam, sockets or a real save."""
from pathlib import Path
import os
import sys
import tempfile
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.windows.export_server import export_server


# Skip only tests that require Linux namespace APIs, POSIX semantics or
# permission to create symlinks. Do not mask failures with a blanket skip.
UNSUPPORTED = (
    "test_broadcast.IsolationTests.",
    "test_listen_session.ListenSessionTests.test_broadcast_keeps_normal_menu",
    "test_lan_peer.SearchOnlyTests.test_listener_only_reports_success_from_forwarding_and_removes_endpoint",
    "test_lan_peer.SearchOnlyTests.test_recovery_listener_one_accept_and_rollback_on_error",
    "test_reconnect_peer.ReconnectTests.test_listener_passes_gate_to_same_peer_only",
    "test_ps_reconnect.PrepareClientTests.test_exact_private_copy_with_absolute_helper_and_windows_newlines",
    "test_ps_reconnect.PrepareClientTests.test_no_overwrites_or_following_links",
    "test_ps_reconnect.PrepareClientTests.test_missing_and_symlinked_helper",
    "test_ps_reconnect.PrepareClientTests.test_unsafe_source_or_destination_path",
    "test_reference.ReferenceTests.test_symlink_never_used_for_seed",
)


def flattened(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flattened(test)
        else:
            yield test


def main():
    # Windows may supply an 8.3 alias for TEMP. The seed fixture requires
    # canonical paths, just as the real lab rejects redirected folders.
    tempfile.tempdir = str(Path(tempfile.gettempdir()).resolve())
    for key in list(os.environ):
        if key.upper().startswith(("BL2_", "STEAM")):
            del os.environ[key]
    with tempfile.TemporaryDirectory(prefix="bl2-tests-") as tmp:
        source = Path(tmp).resolve() / "server"
        export_server(source)
        sys.path.insert(0, str(source))
        blocked = []

        def audit(event, args):
            if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.startfile", "os.system")):
                blocked.append(event)
                raise PermissionError(event)

        # After the source export only Python unit tests should run in this process.
        sys.addaudithook(audit)
        tests = list(flattened(unittest.defaultTestLoader.discover(str(source))))
        selected = [case for case in tests if not case.id().startswith(UNSUPPORTED)]
        print(f"diagnosi50: {len(tests)} found, {len(selected)} selected, {len(tests)-len(selected)} excluded")
        if (len(tests), len(selected)) != (492, 479):
            raise RuntimeError("Recheck test discovery and the platform exclusions")
        result = unittest.TextTestRunner(verbosity=0).run(unittest.TestSuite(selected))
        return 0 if result.wasSuccessful() and not blocked else 1


if __name__ == "__main__":
    sys.exit(main())
