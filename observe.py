"""Evidence emitted by the test only. No communication with peers."""
import os
from pathlib import Path
from evidence import assess
import subprocess as sp
import time

def declarations():
    return ('check','server','lan','steam-lan','steam-map','steam-watch','steam-travel','steam-menu')

def local_ports():
    # This /proc was mounted inside the new PID and network namespaces.
    ports=set()
    for kind in ('udp','udp6','tcp','tcp6'):
        p=Path('/proc/net',kind)
        if not p.exists():continue
        for line in p.read_text().splitlines()[1:]:
            fields=line.split()
            if kind.startswith('tcp') and fields[3]!='0A':continue
            if kind.startswith('udp') and fields[3]!='07':continue
            ports.add((kind,int(fields[1].split(':')[-1],16)))
    return ports

def game_log():
    found=list(Path.home().glob('**/WillowGame/Logs/Launch.log'))
    if not found:return ''
    return found[0].read_bytes()[-256000:].decode('utf-8','replace')

def run(mode,wd,emit):
    head=['wine','Borderlands2.exe']
    if mode=='server':head+=['server','Interlude_P']
    elif mode=='lan':head+=['server','Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1']
    else:raise SystemExit('Client requires a listening server in this same namespace')
    args=head+['-log','-unattended','-NoSplash','-NoStartupMovies','-Windowed','-ResX=640','-ResY=360']
    before=local_ports()
    emit(command=args[1:],baseline=sorted(before))
    start=time.monotonic()
    proc=sp.Popen(args,cwd=wd,env={**os.environ,'WINEDEBUG':'-all,err+all,+debugstr'})
    last=None
    seen=set()
    while True:
        elapsed=time.monotonic()-start
        ports=local_ports()-before
        seen.update(ports)
        output=game_log()
        state=(round(elapsed//5),sorted(ports),len(output))
        if state!=last:
            emit(elapsed=round(elapsed,2),ports=sorted(ports),log_bytes=len(output))
            last=state
        if proc.poll() is not None or elapsed>=58:break
        time.sleep(.4)
    emit(exitcode=proc.poll(),ports_ever=sorted(seen),game_log=bool(output),seconds=round(elapsed,2))
    emit(**assess(output,[],0))
    # The entire disposable namespace closes on return. No process in another
    # namespace is signalled and no game files are modified.
    return 2 if proc.poll() is not None else 3
