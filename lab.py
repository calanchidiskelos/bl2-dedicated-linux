#!/usr/bin/env python3
"""Offline BL2 compatibility lab, known Steam build. Orchestrator on Ubuntu x86_64."""
import argparse, hashlib, os, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE_SHA = '1231b384aea791bc51286664627d03e27d6a77ffd4ec3bb5001186c136504c17'
WINDOWS = Path("Binaries/Win32")
def need(ok, what):
    if not ok:
        raise SystemExit(what)

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('installation', type=Path, help='Directory containing home, session and os of the private BL2 lab')
    from observe import declarations
    cli.add_argument('mode', choices=declarations())
    cli.add_argument('--guest',action='store_true',help='Allow one private, timed SSH client only after a dedicated map is confirmed')
    cli.add_argument('--campaign-guest',action='store_true',help='Admit one LAN client after the projected campaign and compatibility checks')
    cli.add_argument('--listen-guest',action='store_true',help='Normal LAN control from the isolated menu, one disposable host and one guest')
    cli.add_argument('--lan-ip',action='store_true',help='Trial using the shipping IP driver in the private LAN only')
    cli.add_argument('--discover',action='store_true',help='Observe session and request an isolated one-slot LAN announcement')
    cli.add_argument('--broadcast',action='store_true',help='Support limited broadcasts in a new loopback-only network inside the lab')
    cli.add_argument('--refresh-content',action='store_true',help='Request one ordinary DLC refresh on an empty offline server')
    cli.add_argument('--dlc-trace',action='store_true',help='Observe the active DLC manager on the game thread, offline only')
    cli.add_argument('--menu-view',action='store_true',help='Allow manual observation and dismissal of informational dialogs on private BL2 only')
    cli.add_argument('--refresh-before-travel',action='store_true',help='Offline dedicated comparison only. Refresh once in MenuMap, then wait before travel')
    cli.add_argument('--init-compatibility',action='store_true',help='Request compatibility bundles with RefreshDLC(True, False) on the offline server')
    cli.add_argument('--reference-save',type=Path,help='Absolute path to the host Save0001.sav. Guest campaign and join-flow use a projection only')
    cli.add_argument('--world-seed',action='store_true',help='Test a one-time application of the reference campaign in the empty offline world')
    cli.add_argument('--join-flow',choices=('observe','selection'),help='Observe Interlude or prepare character selection in an empty server')
    cli.add_argument('--mission-track',action='store_true',help='Restore the tracked mission from the validated Interlude journal')
    cli.add_argument('--early-journal',action='store_true',help='Try restoring the journal during Interlude startup, before ordinary map timers')
    cli.add_argument('--private-audio',action='store_true',help='Try an ephemeral virtual output in the private lab only')
    cli.add_argument('--compare-init',action='store_true',help='Collect comparable startup, AI and dialogue observations on Interlude')
    cli.add_argument('--via-loader',action='store_true',help='Dedicated Interlude via a private Loader world')
    cli.add_argument('--completed-world',action='store_true',help='Test a completed UVHM campaign on Interlude, including visited stations')
    cli.add_argument('--route-check',action='store_true',help='Empty completed world only. Try ServerTravel to SanctuaryAir and back')
    cli.add_argument('--guest-travel',action='store_true',help='Check the two fixed terminal destinations or observe blocked guest requests')
    cli.add_argument('--loader-transition',action='store_true',help='Use Loader as the isolated intermediate map for the terminal test')
    cli.add_argument('--terminal-reconnect',action='store_true',help='One non-seamless trip to Sanctuary with a fresh admission')
    cli.add_argument('--round-trip',action='store_true',help='Allow one return to The Dust after a stable stay in Sanctuary')
    cli.add_argument('--cleanup-before-rejoin',action='store_true',help='Request one stock garbage collection in the empty destination')
    cli.add_argument('--cleanup-before-departure',action='store_true',help='Round trip only. Request a stock collection on the source map and recheck before travelling')
    cli.add_argument('--travel-purge-window',action='store_true',help='Compare a 180s engine purge interval and observe the final map past that interval')
    cli.add_argument('--native-rejoin',action='store_true',help='Let the stock character timer finish on both readmissions of the campaign guest')
    cli.add_argument('--recover-dust',action='store_true',help='Allow one new LAN search after an interrupted, unequipped return to The Dust')
    cli.add_argument('--empty-lan-check',action='store_true',help='Verify one isolated game session through empty world replacement')
    cli.add_argument('--refresh-dynamic',action='store_true',help='Empty completed world only. Reattach the loaded Dynamic layer after the journal')
    cli.add_argument('--listing-only',action='store_true',help='Inspect the completed campaign from one LAN browser, without gameplay traffic')
    cli.add_argument('--garage-event',action='store_true',help='Empty completed world only. Request the unique Roland garage event once')
    cli.add_argument('--garage-check',action='store_true',help='Empty completed world only. Check the original map receiver before activation')
    cli.add_argument('--first-layer',action='store_true',help='Initialize the journal after the first visible sublevel')
    cli.add_argument('--defer-scenes',action='store_true',help='Defer Combat and Dynamic activation until the completed journal is restored')
    cli.add_argument('--station-check',action='store_true',help='Test visited stations in the disposable empty Loader trial')
    cli.add_argument('--resume-journal',action='append',default=[],
                     help='Apply a closed trial in order. Repeat for each subsequent partial journal.')
    cli.add_argument('--play-probe',action='store_true',help='Test character only. Shorten selection after client reply, request mission tracking once and observe firing')
    cli.add_argument('--shot-origin',action='store_true',help='Test server-side shot origin correction with the single dedicated probe guest')
    cli.add_argument('--instant-bullets',action='store_true',help='Try the stock hit scan pathway only for bullets fired by the verified guest')
    cli.add_argument('--map', dest='target', choices=['Interlude_P','Glacial_P','SouthernShelf_P','Sanctuary_P'], default='Interlude_P')
    opt = cli.parse_args()
    need(not (opt.garage_check and opt.garage_event),'Select one garage experiment')
    if opt.garage_check:opt.garage_event=True
    need(not opt.loader_transition or opt.guest_travel,'The transition experiment requires --guest-travel')
    need(not opt.cleanup_before_rejoin or opt.terminal_reconnect,'Cleanup requires --terminal-reconnect')
    need(not opt.cleanup_before_departure or (opt.round_trip and not opt.lan_ip),
         'Departure cleanup requires the standard round-trip driver')
    need(not opt.travel_purge_window or (opt.round_trip and not opt.lan_ip and not opt.cleanup_before_departure),
         'Purge window requires a standard round trip without source cleanup')
    need(not opt.native_rejoin or (opt.round_trip and opt.campaign_guest and not
         (opt.lan_ip or opt.cleanup_before_departure or opt.travel_purge_window)),
         'Native rejoin requires the standard one-guest round trip')
    need(not opt.recover_dust or (opt.native_rejoin and opt.broadcast and opt.discover and not opt.route_check),
         'Dust recovery requires native rejoin and private LAN discovery')
    need(not opt.round_trip or (opt.terminal_reconnect and opt.cleanup_before_rejoin
         and (not opt.route_check or opt.empty_lan_check)),
         'Round trip requires reconnect, cleanup and LAN retention on an empty route')
    need(not opt.empty_lan_check or (opt.route_check and opt.terminal_reconnect),
         'LAN retention requires an empty reconnect route')
    need(not opt.terminal_reconnect or (opt.guest_travel and not opt.loader_transition),
         'Use the standard startup and only the terminal test with automatic return')
    need(not opt.guest_travel or (opt.completed_world and (opt.route_check != opt.campaign_guest)
         and not (opt.first_layer or opt.defer_scenes or opt.listing_only or opt.garage_event or opt.refresh_dynamic
                  or opt.listen_guest or opt.guest)), 'Travel needs the empty route check or the single completed campaign guest')
    need(not opt.garage_event or (opt.completed_world and not (opt.route_check or opt.refresh_dynamic
         or opt.first_layer or opt.defer_scenes or opt.listing_only or opt.guest or opt.campaign_guest or opt.listen_guest)),
         'Garage event requires a standalone empty completed world')
    need(not opt.listing_only or (opt.completed_world and not (opt.route_check or opt.first_layer
         or opt.defer_scenes or opt.guest or opt.campaign_guest or opt.listen_guest)),
         'Listing only requires an empty completed world')
    need(not opt.refresh_dynamic or (opt.completed_world and not (opt.route_check or opt.first_layer
         or opt.defer_scenes or opt.guest or opt.campaign_guest or opt.listen_guest)),
         'Dynamic refresh needs an empty completed world')
    need(not opt.route_check or (opt.completed_world and not (opt.first_layer or opt.defer_scenes
         or opt.guest or opt.campaign_guest or opt.listen_guest)), 'Route check needs an empty completed world')
    need(not opt.defer_scenes or (opt.completed_world and not opt.first_layer and not opt.campaign_guest),
         'Deferred layers need an empty completed world')
    need(not opt.completed_world or (opt.via_loader and opt.join_flow=='selection'
         and not opt.station_check and not opt.resume_journal),
         'Completed world requires a private Loader test')
    need(not opt.first_layer or (opt.via_loader and opt.join_flow=='selection' and not opt.campaign_guest),
         'First layer requires an empty Loader run')
    need(not opt.station_check or (opt.via_loader and not (opt.campaign_guest or opt.guest or opt.listen_guest)),
         'Station check requires an empty Loader run')
    need(not opt.via_loader or (opt.compare_init and opt.early_journal and opt.mode=='steam-travel'
         and not opt.guest and (not opt.campaign_guest or
              (opt.play_probe and opt.shot_origin and opt.instant_bullets))),'Use the dedicated Loader comparison')
    need(not opt.resume_journal or (opt.mission_track and
         all(re.fullmatch(r'trial-[a-z0-9_]{8}',name) for name in opt.resume_journal)),
         'Use a closed mission trial name')
    need(not opt.early_journal or opt.mission_track,'Early journal requires mission tracking')
    need(not opt.compare_init or (opt.private_audio and (opt.listen_guest or opt.early_journal)
         and not opt.resume_journal),'Compare the original campaign with private audio')
    need(not opt.private_audio or opt.early_journal or (opt.listen_guest and opt.compare_init),
         'Private audio requires the isolated startup test')
    need(not opt.mission_track or (opt.join_flow=='selection' and
         (not opt.campaign_guest or opt.play_probe)),'Mission tracking requires selection and a probe for the guest')
    need(not opt.instant_bullets or opt.shot_origin,'Instant bullets require --shot-origin')
    need(not opt.shot_origin or opt.play_probe,'Shot origin requires --play-probe')
    need(not opt.play_probe or (opt.join_flow=='selection' and opt.campaign_guest),
         'Play probe requires a dedicated selection test with one campaign guest')
    if opt.join_flow:
        need(opt.mode=='steam-travel' and opt.target=='Interlude_P' and opt.world_seed
             and opt.reference_save and opt.discover and opt.broadcast and opt.dlc_trace
             and opt.refresh_before_travel and opt.init_compatibility
             and not any((opt.guest,opt.listen_guest,opt.lan_ip and not opt.round_trip,opt.refresh_content,opt.menu_view)),
             'Join flow requires the isolated Interlude campaign')
    steam = opt.mode.startswith('steam-')
    if opt.listen_guest:
        need(opt.mode=='steam-menu' and opt.menu_view and opt.reference_save and opt.discover
             and opt.broadcast and opt.dlc_trace and not any((opt.guest,opt.campaign_guest,
                 opt.world_seed,opt.refresh_content,opt.refresh_before_travel,opt.init_compatibility,opt.lan_ip)),
             'Normal LAN requires the private menu, original DLC startup and a disposable reference')
        opt.guest=True
    if opt.campaign_guest:
        need(opt.mode=='steam-travel' and opt.target in ('Glacial_P','Interlude_P') and opt.discover and opt.broadcast
             and opt.dlc_trace and opt.refresh_before_travel and opt.init_compatibility
             and opt.reference_save and opt.world_seed and (not opt.lan_ip or opt.round_trip) and not opt.refresh_content,
             'Campaign guest requires the complete private LAN trial')
        opt.guest=True
    need(not opt.guest or opt.mode=='steam-travel' or opt.listen_guest,'Invalid guest mode')
    need(not opt.lan_ip or opt.mode=='steam-travel','LAN IP requires steam-travel')
    need(not opt.discover or opt.mode=='steam-travel' or opt.listen_guest,'Invalid LAN mode')
    need(not opt.broadcast or opt.discover,'Private broadcast requires --discover')
    need(not opt.refresh_content or opt.discover,'Content diagnostic requires --discover')
    need(not opt.dlc_trace or (opt.mode in ('steam-menu','steam-travel') and (not opt.guest or opt.campaign_guest or opt.listen_guest)),
         'Use the explicit campaign mode to admit a guest during DLC checks')
    need(opt.mode!='steam-menu' or opt.target=='Interlude_P','Menu trial does not accept a travel target')
    need(not opt.menu_view or opt.mode=='steam-menu','Window observation is limited to the offline menu')
    need(not opt.refresh_before_travel or (opt.dlc_trace and opt.discover and not opt.refresh_content),
         'Use one refresh point and a dedicated trace')
    need(not opt.init_compatibility or opt.refresh_before_travel,'Compatibility test requires --refresh-before-travel')
    need(not opt.reference_save or opt.init_compatibility or opt.listen_guest,'Invalid reference mode')
    need(not opt.world_seed or (opt.reference_save and opt.target in ('Glacial_P','Interlude_P')),
         'World trial requires a supported map and reference save')
    base = opt.installation.resolve(strict=True)
    apps = base/'home/.steam/debian-installation/steamapps'
    game = apps/'common/Borderlands 2'
    proton = apps/'common/Proton 10.0/files'
    exe = game/WINDOWS/'Borderlands2.exe'
    need(os.geteuid()==1000 and not os.geteuid()==0, 'Expected unprivileged user 1000 in this lab')
    need(exe.resolve()==exe and hashlib.sha256(exe.read_bytes()).hexdigest()==EXE_SHA, 'Unexpected game executable')
    need(re.search(r'"buildid"\s+"9218157"',(apps/'appmanifest_49520.acf').read_text()),'Unexpected Steam build')
    need(steam or opt.target=='Interlude_P','Only Steam trials accept a custom map')
    need((game/'WillowGame/CookedPCConsole'/(opt.target+'.upk')).is_file(), 'Missing map')
    if opt.via_loader:need((game/'WillowGame/CookedPCConsole/Loader.upk').is_file(),'Missing Loader')
    if opt.route_check or opt.guest_travel:need((game/'WillowGame/CookedPCConsole/SanctuaryAir_P.upk').is_file(),'Missing SanctuaryAir')
    need((proton/'bin/wine').is_file() and (base/'os/usr/lib/i386-linux-gnu/ld-linux.so.2').is_file(), 'Missing Proton or i386 runtime')
    need(int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])>=4500*1024, 'Defer while VM memory is low')
    need((HERE/'inside.py').is_file(), 'Incomplete probe')
    cmd=['/usr/bin/bwrap','--unshare-all','--die-with-parent','--new-session','--clearenv','--hostname','localhost',
        '--proc','/proc','--dev','/dev','--tmpfs','/tmp','--tmpfs','/run','--tmpfs','/home','--dir','/home/bl2',
        '--perms','0700','--dir','/run/user/1000','--dir','/var/tmp','--dir','/etc','--dir','/usr/lib']
    def bind(src,dst=None):
        cmd.extend(['--ro-bind',str(src),str(dst or src)])
    def sym(src,dst):
        cmd.extend(['--symlink',str(src),str(dst)])
    for name in ['bin','sbin','lib','lib64']:
        sym('usr/'+name,'/'+name)
    for name in ('bin','sbin','libexec','lib64','share'):
        if Path('/usr',name).exists():bind('/usr/'+name)
    for sub in Path('/usr/lib').iterdir():
        if sub.name in ('i386-linux-gnu','ld-linux.so.2'):continue
        if sub.is_symlink():sym(os.readlink(sub),sub)
        elif sub.exists():bind(sub)
    bind(base/'os/usr/lib/i386-linux-gnu','/usr/lib/i386-linux-gnu')
    sym('i386-linux-gnu/ld-linux.so.2','/usr/lib/ld-linux.so.2')
    bind(base/'os/usr/lib/x86_64-linux-gnu','/opt/bl2/usr/lib/x86_64-linux-gnu')
    for f in ('os-release','nsswitch.conf','hosts','protocols','services','localtime','fonts','alternatives','X11','glvnd','ld.so.cache'):
        p=Path('/etc',f)
        if p.exists() and f!='ld.so.cache':bind(p.resolve(),p)
    for f in ('passwd','group','machine-id','ld.so.conf'):bind(base/'session'/f,'/etc/'+f)
    bind('/var/cache/fontconfig')
    if steam:bind('/sys')
    else:bind('/sys/devices/system/cpu')
    sym('/run/ld.so.cache','/etc/ld.so.cache')
    sym('/run','/var/run')
    bind(proton,'/proton')
    # /game is the read-only, stock view for Wine. Steam has a separate view below.
    for name in ('DLC','Engine','Gearbox','WillowGame','changelist.txt'):
        p=game/name
        need(p.resolve()==p,'Unexpected content link')
        bind(p,'/game/'+name)
    for file in sorted((game/WINDOWS).iterdir()):
        if file.name.lower() in ('ddraw.dll','plugins'):continue
        need(file.resolve()==file, 'Unexpected link in game binary folder')
        bind(file,Path('/game')/WINDOWS/file.name)
    bind(HERE/'inside.py','/inside.py')
    bind(HERE/'observe.py','/observe.py')
    bind(HERE/'evidence.py','/evidence.py')
    env=dict(PATH='/usr/bin:/usr/sbin:/bin:/sbin',HOME='/home/bl2',USER='bl2',LOGNAME='bl2',
        TMPDIR='/tmp',LANG='C.UTF-8',XDG_RUNTIME_DIR='/run/user/1000',DISPLAY=':71',
        LIBGL_ALWAYS_SOFTWARE='true',GALLIUM_DRIVER='llvmpipe',LP_NUM_THREADS='1')
    if steam:
        from platform_lab import with_steam
        menu=opt.mode=='steam-menu'
        env['BL2_LAB_LEVEL']='MenuMap' if menu else opt.target
        if menu:env['BL2_LAB_MENU']='1'
        if opt.menu_view:env['BL2_MENU_VIEW']='1'
        if opt.refresh_before_travel:env['BL2_BEFORE_TRAVEL']='1'
        if opt.init_compatibility:env['BL2_INIT_COMPATIBILITY']='1'
        if opt.world_seed:env['BL2_WORLD_SEED']='1'
        if opt.campaign_guest:env['BL2_CAMPAIGN_GUEST']='1'
        if opt.join_flow:env['BL2_JOIN_FLOW']=opt.join_flow
        if opt.mission_track:env['BL2_MISSION_TRACK']='1'
        if opt.early_journal:env['BL2_EARLY_JOURNAL']='1'
        if opt.compare_init:env['BL2_COMPARE_INIT']='1'
        if opt.via_loader:env['BL2_VIA_LOADER']='1'
        if opt.completed_world:env['BL2_COMPLETED_WORLD']='1'
        if opt.route_check:env['BL2_ROUTE_CHECK']='1'
        if opt.guest_travel or (opt.completed_world and opt.campaign_guest):
            env['BL2_GUEST_TRAVEL']='1'
            if opt.loader_transition:env['BL2_LOADER_TRANSITION']='1'
            if opt.terminal_reconnect:
                env['BL2_RECONNECT']='1'
                if opt.round_trip:env['BL2_ROUND_TRIP']='1'
                if opt.cleanup_before_departure:env['BL2_SOURCE_CLEANUP']='1'
                if opt.travel_purge_window:env['BL2_TRAVEL_PURGE_WINDOW']='1'
                if opt.native_rejoin:env['BL2_NATIVE_REJOIN']='1'
                if opt.recover_dust:env['BL2_RECOVER_DUST']='1'
                if opt.cleanup_before_rejoin:env['BL2_EMPTY_CLEANUP']='1'
                if opt.empty_lan_check:env['BL2_EMPTY_LAN_CHECK']='1'
                if opt.campaign_guest:bind(HERE/'reconnect_evidence.py','/reconnect_evidence.py')
            if opt.campaign_guest:bind(HERE/'guest_travel_evidence.py','/guest_travel_evidence.py')
        if opt.refresh_dynamic:env['BL2_REFRESH_DYNAMIC']='1'
        if opt.listing_only:env['BL2_LISTING_ONLY']='1'
        if opt.garage_event:env['BL2_GARAGE_EVENT']='1'
        if opt.garage_check:env['BL2_GARAGE_CHECK']='1'
        if opt.first_layer:env['BL2_FIRST_LAYER']='1'
        if opt.defer_scenes:env['BL2_DEFER_SCENES']='1'
        if opt.station_check:env['BL2_STATION_CHECK']='1'
        if opt.private_audio:
            env['BL2_LAB_AUDIO']='1'
            bind(HERE/'private_audio.py','/private_audio.py')
        if opt.resume_journal:env['BL2_RESUME_TRIAL']=','.join(opt.resume_journal)
        if opt.play_probe:env['BL2_PLAY_PROBE']='1'
        if opt.shot_origin:env['BL2_SHOT_ORIGIN']='1'
        if opt.instant_bullets:env['BL2_INSTANT_BULLETS']='1'
        if opt.listen_guest:
            env['BL2_LISTEN_GUEST']='1'
            bind(HERE/'normal_lan.py','/normal_lan.py')
        if menu or opt.dlc_trace:env['BL2_DLC_TRACE']='1'
        if opt.discover:env['BL2_DISCOVERY']='1'
        if opt.refresh_content:env['BL2_REFRESH_CONTENT']='1'
        if opt.broadcast:
            env['BL2_PRIVATE_BROADCAST']='1'
            bind(HERE/'broadcast.py','/broadcast.py')
        with_steam(base,apps,HERE,cmd,env,bind,need,opt.mode,opt.lan_ip,opt.reference_save)
        if opt.guest or opt.listing_only:
            peer=HERE/'peer-runtime'
            peer.mkdir(mode=0o700,exist_ok=True)
            need(peer.resolve()==peer and peer.stat().st_uid==os.getuid()
                 and peer.stat().st_mode & 0o777==0o700 and not any(peer.iterdir()),
                 'Private socket directory must be empty and user-only')
            cmd+=['--bind',str(peer),'/run/bl2-peer']
            bind(HERE/'lan_peer.py','/lan_peer.py')
    for k,v in env.items():cmd.extend(['--setenv',k,v])
    cmd.extend(['--chdir','/home/bl2'])
    outer=str(os.stat('/proc/self/ns/net').st_ino)
    if opt.broadcast:
        cmd.extend(['/usr/bin/python3','-I','-B','/broadcast.py',outer])
    else:
        if steam:cmd+=['/usr/bin/dbus-run-session','--']
        cmd.extend(['/usr/bin/python3','-I','-B','/inside.py',opt.mode,outer])
    print('Steam 49520 build 9218157, verified executable, mode',opt.mode,flush=True)
    # Bound the laboratory separately from the game's network timeouts.
    if opt.listen_guest:duration=2280
    elif opt.recover_dust:duration=1360
    elif opt.guest:duration=990 if opt.native_rejoin else 860
    elif opt.round_trip:duration=575 if opt.travel_purge_window else 450
    elif opt.listing_only:duration=420
    elif opt.menu_view or opt.terminal_reconnect:duration=330
    else:duration=250 if steam else 145
    run=['/usr/bin/systemd-run','--user','--scope','--unit=bl2-dedicated-lab',
         '--property=CPUQuota='+('200%' if steam else '100%'),'--property=CPUWeight=10','--property=IOWeight=10',
         '--property=MemoryMax='+('4096M' if steam else '2048M'),'--property=MemorySwapMax=0','--property=TasksMax=720',
         '/usr/bin/timeout','--kill-after=4s',f'{duration}s',*cmd]
    return subprocess.run(run,stdin=subprocess.DEVNULL).returncode
if __name__=='__main__':
    sys.path.insert(0,str(HERE))
    sys.exit(main())
