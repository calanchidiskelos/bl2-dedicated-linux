"""Disposable virtual output inside the existing BL2 namespaces, without recording."""
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import time


def audio_settings(data):
    mute=b'bMuteAudioWhenNotInFocus=TRUE'
    if data.count(mute)!=1 or data.count(b'[Core.System]')!=1:
        raise ValueError('Unexpected audio defaults')
    data=data.replace(mute,b'bMuteAudioWhenNotInFocus=FALSE')
    data=data.replace(b'[Core.System]',b'[Core.System]\r\n-Suppress=DevAudio')
    for key in (b'DevDialog',b'DevSubtitle',b'Sound'):
        data=data.replace(b'+Suppress='+key+b'\r\n',b'-Suppress='+key+b'\r\n')
    return data


def audio_stats(objects):
    nodes=[obj['info'] for obj in objects if obj['type']=='PipeWire:Interface:Node']
    sinks=[n for n in nodes if n['props'].get('media.class')=='Audio/Sink']
    outputs=[n for n in nodes if n['props'].get('media.class')=='Stream/Output/Audio']
    if (any(n['props'].get('media.class')=='Audio/Source' for n in nodes)
            or [n['props'].get('node.name') for n in sinks] not in ([],['auto_null'])):
        raise RuntimeError('Unexpected audio node')
    return dict(sink=bool(sinks),streams=len(outputs),playing=sum(n['state']=='running' for n in outputs))


def inspect_audio():
    return audio_stats(json.loads(subprocess.check_output(
        ['/usr/bin/pw-dump','-N'],timeout=3,stderr=subprocess.DEVNULL)))


@contextlib.contextmanager
def private_output(emit):
    rt=Path('/run/user/1000')
    if (os.environ.get('XDG_RUNTIME_DIR')!=str(rt) or Path.home()!=Path('/home/bl2')
            or Path('/dev/snd').exists() or [i[1] for i in socket.if_nameindex()]!=['lo']
            or any((rt/name).exists() for name in ('pipewire-0','pulse'))
            or not any(row.split()[4]=='/run' and ' - tmpfs ' in row
                       for row in Path('/proc/self/mountinfo').read_text().splitlines())):
        raise RuntimeError('Private audio requires a fresh lab namespace')
    home=Path('/tmp/bl2-sink')
    custom=home/'.config/wireplumber'
    (custom/'main.lua.d').mkdir(parents=True)
    (custom/'main.lua.d/90-enable-all.lua').write_text('load_module("metadata")\ndefault_access.enable()\n')
    config=Path('/usr/share/wireplumber/wireplumber.conf').read_text().splitlines()
    (custom/'wireplumber.conf').write_text('\n'.join(x for x in config if 'bluetooth.lua' not in x)+'\n')
    os.environ.update(PULSE_SERVER='unix:'+str(rt/'pulse/native'),PULSE_SINK='auto_null')
    children=[]
    try:
        for program in ('pipewire','wireplumber','pipewire-pulse'):
            env=dict(os.environ,HOME=str(home),XDG_CONFIG_HOME=str(home/'.config'),
                     GIO_USE_VFS='local',PULSE_RUNTIME_PATH=str(rt/'pulse'))
            env.pop('PULSE_SINK',None)
            args=['/usr/bin/'+program]
            if program=='wireplumber':args+=['-c',str(custom/'wireplumber.conf')]
            children.append(subprocess.Popen(args,env=env,cwd=rt,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL))
            if program=='pipewire':
                for _ in range(50):
                    if (rt/'pipewire-0').is_socket():break
                    time.sleep(.1)
                else:raise RuntimeError('No private PipeWire server')
        for _ in range(60):
            if any(p.poll() is not None for p in children):break
            if (rt/'pulse/native').is_socket() and inspect_audio()['sink']:
                emit(private_audio=inspect_audio())
                yield
                return
            time.sleep(.1)
        raise RuntimeError('No private audio output '+str([(rt/'pulse/native').is_socket(),
                                                          [p.poll() for p in children]]))
    finally:
        for p in reversed(children):
            if p.poll() is None:p.terminate()
        for p in children:
            try:p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
