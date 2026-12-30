"""Prepare a private Windows LAN client for this copy of the VPS helper."""
import os
from pathlib import Path
import re
import sys


MARKER = '__BL2_HELPER__'


def prepare(destination):
    folder = Path(__file__).resolve().parent
    helper = folder / 'peer_stdio.py'
    template = folder / 'BL2-LAN.ps1'
    if helper.is_symlink() or not helper.is_file() or helper.resolve(strict=True) != helper:
        raise ValueError('Expected a regular peer_stdio.py beside prepare_lan.py')
    if template.is_symlink() or not template.is_file():
        raise ValueError('Expected the local BL2-LAN.ps1 template')
    # The helper path goes inside both a PowerShell string and an SSH command.
    for path in (helper, Path(destination)):
        if not re.fullmatch(r'[A-Za-z0-9_./-]+', str(path)) or MARKER in str(path):
            raise ValueError('Use paths containing only ASCII letters, digits, dot, slash, underscore or dash')
    source = template.read_text(encoding='ascii')
    if source.count(MARKER) != 1:
        raise ValueError('Expected one helper marker in BL2-LAN.ps1')
    data = source.replace(MARKER, str(helper)).replace('\n', '\r\n').encode('ascii')
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as output:
        output.write(data)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python3 -B -I prepare_lan.py <new-dest-path>')
    try:
        prepare(sys.argv[1])
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
