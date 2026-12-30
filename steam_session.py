"""Only runs inside the private network namespace. Summarize evidence, never print Steam identities."""
from pathlib import Path
import os,json,subprocess as sp,time,stat,socket
from observe import local_ports
from evidence import assess,exit_status,lan_ready,content_enumerated,campaign_ready
root=Path('/home/bl2/.steam/debian-installation')
apps=root/'steamapps'
game=apps/'common/Borderlands 2'
prefix=apps/'compatdata/49520'

def seed_copy(folder,seed):
    docs=folder/'pfx/drive_c/users/steamuser/Documents'
    if not docs.is_dir():
        return None
    src,=seed.glob('*/Save0001.sav')
    if not (src.parent.name.isdigit() and len(src.parent.name)==17 and
            src.resolve()==src and src.is_file() and 24<src.stat().st_size<=262168):
        raise ValueError('Invalid private reference')
    destination=docs/'My games/Borderlands 2/WillowGame/SaveData'/src.parent.name/src.name
    if destination.resolve()!=destination or folder.resolve()!=folder:
        raise ValueError('Unexpected save destination')
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with destination.open('xb') as fp:fp.write(src.read_bytes())
    return destination

def shutdown():
    path=Path.home()/'.steam/steam.pipe'
    # Do not signal a reader outside this PID namespace. A stale named pipe
    # can survive a previous launch in the private client's home.
    if not owned_fifo(path):
        return
    if path.is_fifo():
        try:
            fd=os.open(path,os.O_WRONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
            try:
                if stat.S_ISFIFO(os.fstat(fd).st_mode) and owned_fifo(path,fd):
                    os.write(fd,b'steam -shutdown\n')
            finally:os.close(fd)
        except OSError:pass

def owned_fifo(path, fd=None):
    try:
        info=path.lstat()
        if not stat.S_ISFIFO(info.st_mode):
            return False
        if fd is not None and not os.path.samestat(info,os.fstat(fd)):
            return False
        for proc in Path('/proc').glob('[0-9]*'):
            try:
                if (proc/'comm').read_text().strip()!='steam':
                    continue
                for opened in (proc/'fd').iterdir():
                    if os.path.samestat(info,opened.stat()):
                        return True
            except OSError:
                continue
    except OSError:
        pass
    return False

def summary(p):
    if not p.is_file():return ''
    with p.open('rb') as f:
        head=f.read(65536)
        if f.seek(0,2)>len(head):
            f.seek(max(f.tell()-65536,len(head)))
            head+=f.read()
        return head.decode('utf-8','replace')

def observations(path):
    if not path.is_file():
        return []
    try:
        if path.stat().st_size>524288:return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    except ValueError:
        return []
def run(emit,watch=False):
    if any(prefix.iterdir()) or any(p.exists()!=watch for p in (game/'Binaries/Win32/ddraw.dll',game/'Binaries/Win32/Plugins',game/'sdk_mods')):
        raise SystemExit('Game environment is not clean')
    if watch and sorted(p.name for p in (game/'sdk_mods').iterdir())!=['__main__.py']:
        raise SystemExit('Unexpected SDK modification')
    if [v for k,v in socket.if_nameindex()]!=['lo']:raise SystemExit('Not offline')
    hidden={'stdout':sp.DEVNULL,'stderr':sp.DEVNULL}
    Path('/tmp/.X11-unix').mkdir(mode=0o700,exist_ok=True)
    x=sp.Popen(['Xvfb',os.environ['DISPLAY'],'-nolisten','tcp','-screen','0','960x600x24','-noreset','-extension','MIT-SHM'],**hidden)
    for _ in range(60):
        if Path('/tmp/.X11-unix/X71').is_socket():break
        time.sleep(.1)
    if x.poll() is not None or not Path('/tmp/.X11-unix/X71').is_socket():raise SystemExit('No display')
    wm=sp.Popen(['/opt/bl2/usr/bin/openbox','--sm-disable'],env={**os.environ,'XDG_DATA_DIRS':'/opt/bl2/usr/share:/usr/share'},**hidden)
    target=os.environ['BL2_LAB_LEVEL']
    menu=os.environ.get('BL2_LAB_MENU')=='1'
    view=None
    if menu and os.environ.get('BL2_MENU_VIEW')=='1':
        from menu_view import MenuView
        view=MenuView()
    args=['/usr/games/steam','-offline','-silent','-language','italian','-applaunch','49520']
    args+=['-BL2LabMenu'] if menu else ['server',target+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1']
    emit(requested_offline=True,new_prefix=True,launch='menu' if menu else 'server',requested_map=target)
    start=time.monotonic()
    prev=None
    ever=False
    last_game=0
    base=Path('/tmp/steam-49520.log')
    udp_since=None
    s=''
    udp_seconds=peak_udp=0
    guest=Path('/run/bl2-peer').is_dir()
    seed=Path('/run/bl2-seed')
    staging=seed.is_dir()
    campaign=os.environ.get('BL2_CAMPAIGN_GUEST')=='1'
    if campaign and (not guest or staging or menu or target!='Glacial_P'):
        raise SystemExit('Private LAN campaign cannot mount a save')
    expected=int(os.environ['BL2_MISSION_COUNT']) if campaign else 0
    if staging and (guest or menu or os.environ.get('BL2_INIT_COMPATIBILITY')!='1'):
        raise SystemExit('Incompatible trial')
    staged=None
    link=None
    ended=None
    discovery=os.environ.get('BL2_DISCOVERY')=='1'
    beacon_since=None
    beacon_seconds=0
    announced=False
    deadline=start+(795 if guest else 285 if view else 142 if os.environ.get('BL2_DLC_TRACE')=='1' else 120 if discovery else 180)
    if staging and os.environ.get('BL2_WORLD_SEED')=='1':deadline=start+161
    steam=sp.Popen(args,**hidden)
    try:
        while time.monotonic()<deadline:
            now=time.monotonic()
            t=round(now-start,1)
            names=[]
            for pid in Path('/proc').glob('[0-9]*'):
                try:names.append((pid/'comm').read_text().strip().lower())
                except OSError:pass
            bl2='borderlands2.ex' in names
            if staging and staged is None:
                staged=seed_copy(prefix,seed)
                if staged is not None:emit(staged_reference=True,elapsed=t,already_in_game=bl2)
            if view and bl2:
                view.check(emit)
                if (Path('/run/bl2-view/finish').is_file() and t>=130):
                    emit(menu_observation_complete=True)
                    break
            if bl2:ever=True; last_game=now
            ports=local_ports()
            if bl2 and ('udp',14001) in ports:
                if beacon_since is None:
                    beacon_since=now
                    emit(beacon_14001=True,elapsed=t)
                beacon_seconds=now-beacon_since
            else:
                if beacon_since is not None:emit(beacon_14001=False,elapsed=t)
                beacon_since=None
                beacon_seconds=0
            logs=list(prefix.glob('pfx/drive_c/users/*/Documents/My [Gg]ames/Borderlands 2/WillowGame/Logs/Launch.log'))
            s=summary(logs[0]) if logs else ''
            state=(int(t//10), 'steam' in names,'launcher.exe' in names,bl2,bool(logs),bool(s),('udp',7777) in ports)
            if not (bl2 and state[-1]):
                udp_since=None
            elif udp_since is None:
                udp_since=now
            udp_seconds=now-udp_since if udp_since is not None else 0
            peak_udp=max(udp_seconds,peak_udp)
            if (guest or discovery) and link is None and udp_seconds>=10 and not announced:
                snap=observations(game/'sdk_mods/world.jsonl')
                lan_rows=observations(game/'sdk_mods/lan.jsonl') if discovery else []
                available=not discovery or lan_ready(lan_rows,beacon_seconds)
                if guest and os.environ.get('BL2_REFRESH_CONTENT')=='1':
                    available=available and content_enumerated(lan_rows)
                if campaign:
                    available=available and campaign_ready(snap,observations(game/'sdk_mods/dlc.jsonl'),
                        observations(game/'sdk_mods/startup.jsonl'),expected)
                if available and assess(s,snap,udp_seconds,target)['dedicated']:
                    announced=True
                    if campaign:emit(campaign_ready=True,missions=expected,dlc=36,compatibility=21,local=0)
                    emit(dedicated_map=target,server_no_local_player=True,lan_ready=discovery)
                if guest and announced:
                    from threading import Thread
                    from lan_peer import listen
                    broadcast=os.environ.get('BL2_PRIVATE_BROADCAST')=='1'
                    link=Thread(target=listen,args=(deadline,emit,discovery,broadcast),daemon=True)
                    link.start()
            if guest and t>(215 if campaign else 160) and link is None:break
            if link is not None and not link.is_alive():
                if ended is None:ended=now
                if now-ended>=15:break
            if prev!=state:
                emit(elapsed=t,steam=state[1],launcher=state[2],game=bl2,game_log=bool(logs),log_size=len(s),local_7777=state[-1])
                prev=state
            if steam.poll() is not None and 'steam' not in names and t>6:break
            if ever and not bl2 and now-last_game>4:break
            if t>110 and not ever and not state[2]:break
            time.sleep(.15 if staging and staged is None else .5)
        if staging:
            emit(reference_unchanged=bool(staged and staged.is_file() and
                 staged.read_bytes()==next(seed.glob('*/Save0001.sav')).read_bytes()))
        proton=summary(base)
        rows=observations(game/'sdk_mods/world.jsonl') if watch else []
        result=assess(s,rows,udp_seconds,target)
        if menu:
            from evidence import menu_observed
            result['menu_observed']=menu_observed(s,rows) and not peak_udp
        if discovery:
            result['lan_ready']=announced
        emit(ever_game=ever,observations=len(rows),udp_seconds=round(udp_seconds,1),
             beacon_seconds=round(beacon_seconds,1),
             longest_udp_seconds=round(peak_udp,1),engine_error='ShutdownAfterError' in s,
             dump_found=bool(logs and any(logs[0].parent.glob('*.dmp'))),
             fatal_seen='fatal error' in proton.lower(),
             steam_initialized='STEAMWORKS initialized 1' in s,
             proton_log=bool(proton),api_failure_seen='SteamAPI_Init() failed' in proton,
             server_command_seen='Command line: server '+target+'?' in s,**result)
    finally:
        if guest:
            Path('/run/bl2-peer/guest.sock').unlink(missing_ok=True)
        shutdown()
        try:steam.wait(timeout=25)
        except sp.TimeoutExpired:
            emit(clean_exit=False)
            raise SystemExit(4)
        else:emit(steam_exit=steam.returncode)
    if steam.returncode!=0:return 4
    if not ever:return 2
    if menu:return 0 if result['menu_observed'] else 7
    return exit_status(result,guest)
