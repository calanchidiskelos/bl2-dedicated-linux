"""Sample Linux monotonic clocks for one isolated guest session."""
import os
from pathlib import Path
import time

if __name__ == "__main__":
    os.umask(0o077)
    sock = Path("peer-runtime/guest.sock")
    if not Path("bridge.log").is_file() or not sock.is_socket():
        raise SystemExit("Start the private relay before sampling.")
    with open("sync.txt", "x") as out:
        for _ in range(1600):
            before = time.monotonic_ns()
            raw = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            utc = time.time_ns()
            after = time.monotonic_ns()
            print(before, raw, utc, after, file=out, flush=True)
            if not sock.is_socket():
                break
            time.sleep(1)
