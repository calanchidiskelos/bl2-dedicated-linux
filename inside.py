"""Executed only in private bubblewrap mount, network, IPC and process namespaces."""
import json, os, resource, shutil, socket, subprocess as sp, sys, time
from pathlib import Path
sys.path.insert(0,'/')
import observe
os.umask(0o077)
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
def emit(**info):print(json.dumps(info,sort_keys=True),flush=True)
def need(value,msg):
    if not value:raise SystemExit(msg)
mode,outer=sys.argv[1:]
need(mode in observe.declarations(),'unknown experiment')
need(str(os.stat('/proc/self/ns/net').st_ino)!=outer,'shared network')
need([x[1] for x in socket.if_nameindex()]==['lo'],'non-local interface')
if os.environ.get('BL2_PRIVATE_BROADCAST')=='1':
    status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
    need(all(int(status[k],16)==0 for k in ('CapAmb','CapPrm','CapEff','CapBnd','CapInh'))
         and int(status['NoNewPrivs'])==1 and os.getuid()==1000,'Unexpected process privileges')
    need('255.255.255.255' in Path('/proc/net/fib_trie').read_text(),'Missing private broadcast')
    emit(private_broadcast=True,capabilities=0,network='lo')
need(socket.gethostname()=='localhost' and Path.home()==Path('/home/bl2'),'unisolated')
wd=Path('/game/Binaries/Win32')
need(list(Path('/home').iterdir())==[Path.home()], 'unexpected home directory')
need(not any(Path(p).exists() for p in ['/dev/dri','/dev/snd','/tmp/.X11-unix/X192','/game/sdk_mods',wd/'Plugins',wd/'ddraw.dll']), 'unexpected host resource')
steam=mode.startswith('steam-')
need(Path('/home/bl2/.steam').exists()==steam,'unexpected Steam configuration')
need(all('ro' in line.split()[5].split(',') for line in Path('/proc/self/mountinfo').read_text().splitlines() if line.split()[4].startswith('/game/')),'writable game files')
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as t:
    t.bind(('127.0.0.1',0))
    need(t.getsockname()[0]=='127.0.0.1','no loopback')
watch=mode in ('steam-watch','steam-travel','steam-menu')
need((os.environ.get('BL2_LAB_MENU')=='1')==(mode=='steam-menu'),'Unexpected menu flag')
if 'BL2_INSTANT_BULLETS' in os.environ:
    need(os.environ['BL2_INSTANT_BULLETS']=='1' and os.environ.get('BL2_SHOT_ORIGIN')=='1',
         'Instant bullets require the isolated origin test')
if 'BL2_SHOT_ORIGIN' in os.environ:
    need(os.environ['BL2_SHOT_ORIGIN']=='1' and os.environ.get('BL2_PLAY_PROBE')=='1',
         'Shot origin requires an isolated play probe')
if 'BL2_PLAY_PROBE' in os.environ:
    need(os.environ.get('BL2_JOIN_FLOW')=='selection' and os.environ.get('BL2_CAMPAIGN_GUEST')=='1',
         'Unexpected gameplay observation')
if 'BL2_MISSION_TRACK' in os.environ:
    need(os.environ.get('BL2_JOIN_FLOW')=='selection' and os.environ['BL2_MISSION_TRACK']=='1'
         and ('BL2_CAMPAIGN_GUEST' not in os.environ or os.environ.get('BL2_PLAY_PROBE')=='1'),
         'Mission tracking requires isolated selection')
if 'BL2_EARLY_JOURNAL' in os.environ:
    need(os.environ.get('BL2_MISSION_TRACK')=='1' and os.environ['BL2_EARLY_JOURNAL']=='1',
         'Early journal requires mission tracking')
if 'BL2_JOIN_FLOW' in os.environ:
    need(mode=='steam-travel' and os.environ.get('BL2_LAB_LEVEL')=='Interlude_P'
         and not Path('/run/bl2-seed').exists() and not Path('/run/bl2-view').exists()
         and all(os.environ.get(key)=='1' for key in ('BL2_PRIVATE_BROADCAST','BL2_DISCOVERY',
                 'BL2_DLC_TRACE','BL2_WORLD_SEED','BL2_BEFORE_TRAVEL','BL2_INIT_COMPATIBILITY'))
         and 'BL2_REFRESH_CONTENT' not in os.environ,'Invalid join observation')
if 'BL2_RECOVER_DUST' in os.environ:
    need(all(os.environ.get(k)=='1' for k in ('BL2_RECOVER_DUST','BL2_NATIVE_REJOIN','BL2_DISCOVERY',
         'BL2_PRIVATE_BROADCAST','BL2_GUEST_TRAVEL','BL2_CAMPAIGN_GUEST'))
         and Path('/run/bl2-peer').is_dir(),'Invalid Dust recovery')
if 'BL2_NATIVE_REJOIN' in os.environ:
    need(all(os.environ.get(k)=='1' for k in ('BL2_NATIVE_REJOIN','BL2_ROUND_TRIP','BL2_CAMPAIGN_GUEST'))
         and not any(k in os.environ for k in ('BL2_SOURCE_CLEANUP','BL2_TRAVEL_PURGE_WINDOW','BL2_ROUTE_CHECK')),
         'Invalid native rejoin')
if 'BL2_TRAVEL_PURGE_WINDOW' in os.environ:
    need(os.environ.get('BL2_ROUND_TRIP')=='1' and os.environ.get('BL2_TRAVEL_PURGE_WINDOW')=='1'
         and 'BL2_SOURCE_CLEANUP' not in os.environ,'Invalid purge trial')
if 'BL2_SOURCE_CLEANUP' in os.environ:
    need(os.environ.get('BL2_ROUND_TRIP')=='1' and os.environ.get('BL2_SOURCE_CLEANUP')=='1',
         'Departure cleanup requires round trip')
if 'BL2_ROUND_TRIP' in os.environ:
    need(all(os.environ.get(k)=='1' for k in ('BL2_ROUND_TRIP','BL2_RECONNECT','BL2_EMPTY_CLEANUP'))
         and ('BL2_ROUTE_CHECK' not in os.environ or os.environ.get('BL2_EMPTY_LAN_CHECK')=='1'),
         'Invalid round trip')
if 'BL2_EMPTY_LAN_CHECK' in os.environ:
    need(os.environ.get('BL2_RECONNECT')=='1' and os.environ.get('BL2_EMPTY_LAN_CHECK')=='1'
         and os.environ.get('BL2_ROUTE_CHECK')=='1' and not Path('/run/bl2-peer').exists(),
         'LAN retention is restricted to empty travel')
if 'BL2_EMPTY_CLEANUP' in os.environ:
    need(os.environ.get('BL2_RECONNECT')=='1' and os.environ.get('BL2_EMPTY_CLEANUP')=='1',
         'Cleanup requires the reconnect experiment')
if 'BL2_RECONNECT' in os.environ:
    need(os.environ.get('BL2_GUEST_TRAVEL')=='1' and os.environ.get('BL2_RECONNECT')=='1'
         and 'BL2_LOADER_TRANSITION' not in os.environ,'Invalid reconnect experiment')
if 'BL2_LOADER_TRANSITION' in os.environ:
    need(os.environ.get('BL2_GUEST_TRAVEL')=='1' and os.environ.get('BL2_LOADER_TRANSITION')=='1',
         'Missing terminal trial')
if 'BL2_GUEST_TRAVEL' in os.environ:
    need(mode=='steam-travel' and os.environ.get('BL2_LAB_LEVEL')=='Interlude_P'
         and all(os.environ.get(k)=='1' for k in ('BL2_GUEST_TRAVEL','BL2_COMPLETED_WORLD','BL2_VIA_LOADER',
                  'BL2_EARLY_JOURNAL','BL2_PRIVATE_BROADCAST','BL2_COMPARE_INIT'))
         and not any(k in os.environ for k in ('BL2_LISTEN_GUEST','BL2_LISTING_ONLY','BL2_DEFER_SCENES',
                 'BL2_FIRST_LAYER','BL2_GARAGE_EVENT','BL2_REFRESH_DYNAMIC'))
         and ((os.environ.get('BL2_ROUTE_CHECK')=='1') != (os.environ.get('BL2_CAMPAIGN_GUEST')=='1')),
         'Invalid terminal trial')
if os.environ.get('BL2_LISTING_ONLY')=='1':
    need(mode=='steam-travel' and Path('/run/bl2-peer').is_dir() and not Path('/run/bl2-seed').exists()
         and all(os.environ.get(k)=='1' for k in ('BL2_COMPLETED_WORLD','BL2_VIA_LOADER','BL2_DISCOVERY',
                  'BL2_PRIVATE_BROADCAST','BL2_DLC_TRACE','BL2_MISSION_TRACK'))
         and not any(k in os.environ for k in ('BL2_LISTEN_GUEST','BL2_CAMPAIGN_GUEST','BL2_ROUTE_CHECK',
                 'BL2_PLAY_PROBE','BL2_DEFER_SCENES','BL2_FIRST_LAYER')), 'Invalid LAN browser trial')
elif os.environ.get('BL2_LISTEN_GUEST')=='1':
    need(mode=='steam-menu' and os.environ.get('BL2_LAB_LEVEL')=='MenuMap'
         and all(Path('/run',dir_name).is_dir() for dir_name in ('bl2-peer','bl2-seed','bl2-view'))
         and all(os.environ.get(key)=='1' for key in ('BL2_PRIVATE_BROADCAST','BL2_DISCOVERY',
                 'BL2_DLC_TRACE','BL2_MENU_VIEW'))
         and not any(key in os.environ for key in ('BL2_CAMPAIGN_GUEST','BL2_WORLD_SEED',
                 'BL2_BEFORE_TRAVEL','BL2_INIT_COMPATIBILITY','BL2_REFRESH_CONTENT')),
         'Incomplete normal LAN isolation')
elif os.environ.get('BL2_CAMPAIGN_GUEST')=='1':
    need(mode=='steam-travel' and os.environ.get('BL2_LAB_LEVEL') in ('Glacial_P','Interlude_P')
         and Path('/run/bl2-peer').is_dir() and not Path('/run/bl2-seed').exists()
         and all(os.environ.get(key)=='1' for key in ('BL2_PRIVATE_BROADCAST','BL2_DISCOVERY',
                 'BL2_DLC_TRACE','BL2_WORLD_SEED','BL2_BEFORE_TRAVEL','BL2_INIT_COMPATIBILITY'))
         and 'BL2_REFRESH_CONTENT' not in os.environ,'Incomplete campaign isolation')
elif os.environ.get('BL2_DLC_TRACE')=='1':
    need(not Path('/run/bl2-peer').exists(),'No peer during standalone DLC diagnostics')
emit(isolated=True,network='lo',game='read only',gpu=False,steam_client=steam,
     gameplay_mods=any(os.environ.get(k)=='1' for k in ('BL2_SHOT_ORIGIN','BL2_MISSION_TRACK')),
     observer=watch,travel=mode=='steam-travel')
sp.run(['ldconfig','-X','-C','/run/ld.so.cache'],check=True)
if steam:
    from steam_session import run
    if 'BL2_LAB_AUDIO' in os.environ:
        need(os.environ['BL2_LAB_AUDIO']=='1' and (os.environ.get('BL2_EARLY_JOURNAL')=='1' or
             (os.environ.get('BL2_LISTEN_GUEST')=='1' and os.environ.get('BL2_COMPARE_INIT')=='1')),
             'Unexpected audio request')
        from private_audio import private_output
        with private_output(emit):
            sys.exit(run(emit,watch))
    sys.exit(run(emit,watch))
wine='/proton/bin/wine'
os.environ.update(LD_LIBRARY_PATH='/proton/lib/x86_64-linux-gnu:/proton/lib/i386-linux-gnu',
     WINEDLLPATH='/proton/lib/vkd3d:/proton/lib/wine', WINEPREFIX='/home/bl2/prefix',
     WINEDEBUG='-all,err+all',PATH='/proton/bin:'+os.environ['PATH'])
sp.run([wine,'--version'],check=True)
for component in ('bin/wine','bin/wine64','lib/wine/i386-unix/ntdll.so','lib/wine/x86_64-unix/ntdll.so'):
    r=sp.run(['ldd','/proton/'+component],capture_output=True,text=True)
    need(r.returncode==0 and 'not found' not in r.stdout,'Missing libraries for '+component+' '+r.stdout[:800])
Path('/tmp/.X11-unix').mkdir(mode=0o700)
x=sp.Popen(['Xvfb',os.environ['DISPLAY'],'-nolisten','tcp','-screen','0','800x600x24','-noreset','-extension','MIT-SHM'],stdout=sp.DEVNULL)
for _ in range(60):
    if Path('/tmp/.X11-unix/X71').is_socket():break
    time.sleep(.1)
need(x.poll() is None and Path('/tmp/.X11-unix/X71').is_socket(),'virtual display unavailable')
sp.run(['wine64','wineboot','-u'],timeout=48,check=True)
sp.run(['wineserver','-w'],timeout=20,check=True)
need(Path('/home/bl2/prefix/drive_c/windows/syswow64/kernel32.dll').exists(),'missing Win32')
emit(prefix='new',graphics='virtual',ready=True)
if mode!='check':
    sys.exit(observe.run(mode,wd,emit))
