"""SSH command for the fixed, private BL2 socket. No routing parameters."""
import os
from pathlib import Path
import selectors
import socket
import stat
import sys
import time


def main():
    if len(sys.argv)!=1 or os.getuid()!=1000 or sys.stdin.isatty() or sys.stdout.isatty():
        raise SystemExit("Collegamento riservato al profilo della prova, senza terminale interattivo.")
    folder = Path(__file__).resolve().parent / "peer-runtime"
    if (folder.is_symlink() or not folder.is_dir() or folder.stat().st_uid!=os.getuid()
            or stat.S_IMODE(folder.stat().st_mode)!=0o700):
        raise SystemExit("Prova BL2 non disponibile.")
    os.chdir(folder)
    path=Path("guest.sock")
    if path.is_symlink() or not path.is_socket() or path.stat().st_uid!=os.getuid():
        raise SystemExit("Attendi la conferma di avvio della mappa BL2.")
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as peer, selectors.DefaultSelector() as watch:
        peer.settimeout(3)
        peer.connect(str(path))
        watch.register(0,selectors.EVENT_READ)
        watch.register(peer,selectors.EVENT_READ)
        deadline=time.monotonic()+720
        while time.monotonic() < deadline:
            for key, _ in watch.select(1):
                if key.fileobj is peer:
                    data=peer.recv(16384)
                    if not data:
                        return
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()
                else:
                    data=os.read(0,16384)
                    if not data:
                        return
                    peer.sendall(data)

if __name__=="__main__":
    try:
        main()
    except OSError:
        raise SystemExit("Canale BL2 chiuso o non disponibile.")
