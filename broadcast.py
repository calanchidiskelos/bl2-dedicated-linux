"""Enable IPv4 limited broadcast only in a new, loopback-only child of the lab."""
import os
from pathlib import Path
import socket
import subprocess
import sys


def require(condition):
    if not condition:
        raise SystemExit(f'Private LAN namespace check failed at line {sys._getframe(1).f_lineno}')


def namespace(kind):
    return str(Path('/proc/self/ns',kind).stat().st_ino)


def isolate(outer):
    # The first stage already has a separate network and UID 1000 in Bubblewrap.
    require(outer.isdigit() and namespace('net')!=outer and os.getuid()==1000)
    require(socket.if_nameindex()==[(1,'lo')] and Path.home()==Path('/home/bl2'))
    os.execv('/usr/bin/unshare', ['unshare','--map-current-user','--net','--keep-caps',
             '/usr/bin/python3','-I','-B','/broadcast.py',outer,namespace('net'),namespace('user')])


def setup(outer, previous, user):
    # A new user namespace owns only the inner network. Require a pristine
    # network before making any change. Never touch the parent or host network.
    require(all(i.isdigit() for i in (outer,previous,user)))
    require(outer!=previous and namespace('net') not in (outer,previous))
    require(namespace('user')!=user and os.getuid()==1000)
    require(Path('/proc/self/uid_map').read_text().split()==['1000','1000','1'])
    require(socket.if_nameindex()==[(1,'lo')] and Path.home()==Path('/home/bl2'))
    require(not subprocess.check_output(['/usr/bin/ip','-4','route','show','table','all']).strip())
    subprocess.run(['/usr/bin/ip','link','set','lo','up'],check=True)
    subprocess.run(['/usr/bin/ip','-4','route','add','broadcast','255.255.255.255/32',
                    'dev','lo','src','127.0.0.1','table','local'],check=True)
    os.execv('/usr/bin/setpriv',['setpriv','--no-new-privs','--bounding-set=-all',
             '--ambient-caps=-all','--inh-caps=-all','/usr/bin/dbus-run-session','--',
             '/usr/bin/python3','-I','-B','/inside.py',
             'steam-menu' if os.environ.get('BL2_LISTEN_GUEST')=='1' else 'steam-travel',outer])


if __name__=='__main__':
    require(os.environ.get('BL2_PRIVATE_BROADCAST')=='1')
    if len(sys.argv)==2:
        isolate(sys.argv[1])
    elif len(sys.argv)==4:
        setup(*sys.argv[1:])
    else:
        raise SystemExit('Unexpected arguments')
