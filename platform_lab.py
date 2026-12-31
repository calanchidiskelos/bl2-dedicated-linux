"""Start the existing private Steam client offline. Never copy or read its login data."""
from pathlib import Path
import tempfile, re, os, hashlib, json

def travel_purge_config(data,base):
    """Only override the known engine default in the disposable map config."""
    header=b'[Engine.Engine]'
    key=b'TimeBetweenPurgingPendingKillObjects'
    if (data.splitlines().count(header)!=1 or data.count(header)!=1 or key.lower() in data.lower()
            or base.lower().count(key.lower())!=1 or key+b'=60' not in base.splitlines()):
        raise ValueError('Unrecognized purge setting')
    return data.replace(header,header+b'\r\n'+key+b'=180')

def with_steam(base,apps,here,cmd,env,bind,need,mode,lan_ip=False,reference=None):
    os.umask(0o077)
    home=base/'home'
    need(home.resolve()==home and apps.resolve()==apps,'Private installation is not local')
    group=Path((base/'session/cgroup').read_text().strip())
    need(group.name=='bl2-client.scope' and not group.exists() and not Path('/tmp/.X11-unix/X192').exists(),'Close the private game first')
    # Never re-use a running client's command pipe, even if its scope changed.
    pid_file=home/'.steam/steam.pid'
    if pid_file.exists():
        pid=pid_file.read_text().strip()
        need(not (pid.isdigit() and Path('/proc',pid).exists()),'Steam PID is active')
    cfg,=(apps.parent/'userdata').glob('*/7/remote/sharedconfig.vdf')
    need(re.search(r'"49520"\s*\{[^}]*?"cloudenabled"\s*"0"',cfg.read_text(),re.I),'Cloud must already be off')
    need(int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])>=6400*1024,'Insufficient headroom')
    for f in ('ssl/certs','ssl/openssl.cnf','ca-certificates','dbus-1','pulse','gtk-3.0','default/locale','mime.types','xdg/xdg-ubuntu','xdg/user-dirs.defaults','xdg/user-dirs.conf'):
        p=Path('/etc',f)
        if p.exists():bind(p.resolve(),p)
    bind(base/'os/usr/games','/usr/games')
    bind(base/'os','/opt/bl2')
    bind(base/'os/etc/xdg/openbox','/etc/xdg/openbox')
    runtime=Path(tempfile.mkdtemp(prefix='trial-',dir=here))
    print('Local trial folder:',runtime.name,flush=True)
    (runtime/'prefix').mkdir()
    normal=env.get('BL2_LISTEN_GUEST')=='1'
    if reference is not None:
        need((mode=='steam-travel' and env.get('BL2_INIT_COMPATIBILITY')=='1') or
             (normal and mode=='steam-menu' and env.get('BL2_MENU_VIEW')=='1'),'Isolated trace required')
        source=reference.absolute()
        complete=env.get('BL2_COMPLETED_WORLD')=='1'
        if complete:
            need(env.get('BL2_VIA_LOADER')=='1' and env.get('BL2_JOIN_FLOW')=='selection'
                 and env.get('BL2_WORLD_SEED')=='1' and not normal and not env.get('BL2_RESUME_TRIAL'),
                 'Only project a completed reference into the dedicated test')
        need((source.name=='Save0001.sav' if not complete else bool(re.fullmatch('Save[0-9A-Fa-f]{4}[.]sav',source.name)))
             and source.resolve()==source and source.is_file()
             and 24<source.stat().st_size<=262168,'Invalid reference')
        data=source.read_bytes()
        need(hashlib.sha1(data[20:]).digest()==data[:20],'Damaged save')
        if env.get('BL2_WORLD_SEED')=='1':
            from read_wsg import decode_wsg
            from campaign import campaign, world_seed
            decoded=decode_wsg(data)
            if complete:
                from campaign import completed_seed, visited_stations
                projection=completed_seed(decoded)
                env['BL2_REFERENCE_LEVEL']=str(projection['level'])
                station_names=visited_stations(decoded)
                need(len(station_names)==73 and {'Interlude','Sanctuary'}<=set(station_names)
                     and campaign(decoded)['station']=='Sanctuary','Unexpected completed station list')
            else:projection=world_seed(decoded)
            if env.get('BL2_RESUME_TRIAL'):
                from journal_resume import restore_journals
                projection=restore_journals(here,env.pop('BL2_RESUME_TRIAL').split(','),projection)
            if env.get('BL2_LAB_LEVEL')=='Interlude_P' and not complete:
                need(campaign(decoded)['station']=='Interlude','Save does not point at Interlude')
        if env.get('BL2_CAMPAIGN_GUEST')=='1' or env.get('BL2_JOIN_FLOW'):
            need(env.get('BL2_WORLD_SEED')=='1','Missing campaign')
            env['BL2_MISSION_COUNT']=str(len(projection['missions']))
        else:
            old=apps/'compatdata/49520/pfx/drive_c/users/steamuser/Documents/My games/Borderlands 2/WillowGame/SaveData'
            ids=[d.name for d in old.iterdir() if d.is_dir() and not d.is_symlink() and re.fullmatch('[0-9]{17}',d.name)]
            need(len(ids)==1,'Expected one previous private profile')
            copy=runtime/'seed'/ids[0]/source.name
            copy.parent.mkdir(parents=True,mode=0o700)
            with copy.open('xb') as f:f.write(data)
            bind(runtime/'seed','/run/bl2-seed')
    if mode=='steam-menu' and env.get('BL2_MENU_VIEW')=='1':
        (runtime/'view').mkdir(mode=0o700)
        cmd+=['--bind',str(runtime/'view'),'/run/bl2-view']
        bind(base/'ctrl/usr/bin/xdotool','/opt/menu/xdotool')
        bind(base/'ctrl/usr/lib/x86_64-linux-gnu/libxdo.so.3','/opt/menu/lib/libxdo.so.3')
        bind(here/'menu_view.py','/menu_view.py')
    # The private Steam cache and settings remain writable. Mask the game's
    # previous prefix, SDK, monitor and cached application data.
    folder=Path('/home/bl2/.steam/debian-installation/steamapps')
    original=apps/'common/Borderlands 2'
    mount=folder/'common/Borderlands 2'
    cmd+=['--bind',str(home),'/home/bl2','--tmpfs','/home/bl2/private-monitor',
          '--bind',str(runtime/'prefix'),str(folder/'compatdata/49520'),
          '--tmpfs',str(mount)]
    for data in (apps.parent/'userdata').glob('*/49520'):
        need(data.resolve()==data and data.is_dir(), 'Invalid app data directory')
        cmd+=['--tmpfs',str(Path('/home/bl2')/data.relative_to(home))]
    for name in ['DLC','Engine','Gearbox','WillowGame','Documents','changelist.txt','installscript.vdf','Binaries/Redist']:
        source=original/name
        need(source.resolve()==source,'Unexpected game path')
        bind(source,mount/name)
    for file in sorted((original/'Binaries/Win32').iterdir()):
        if file.name.lower() not in ('ddraw.dll','plugins'):
            bind(file,mount/'Binaries/Win32'/file.name)
    cmd+=['--tmpfs',str(folder/'common/Proton 10.0/__pycache__')]
    settings=here/'options.py'
    if normal and env.get('BL2_COMPARE_INIT')=='1':
        from private_audio import audio_settings
        config=Path('WillowGame/Config/DefaultEngine.ini')
        (runtime/'map.ini').write_bytes(audio_settings((original/config).read_bytes()))
        bind(runtime/'map.ini',mount/config)
    if mode in ('steam-map','steam-watch','steam-travel'):
        # A private copy is mounted over the read-only original for this namespace only.
        config=Path('WillowGame/Config/DefaultEngine.ini')
        data=(original/config).read_bytes()
        need(data.count(b'Map=MenuMap.umap')==2 and data.count(b';LocalOptions=?listen')==1,
             'Unexpected engine defaults')
        if mode!='steam-travel':
            data=data.replace(b'Map=MenuMap.umap',b'Map='+env['BL2_LAB_LEVEL'].encode('ascii')+b'.umap')
        data=data.replace(b';LocalOptions=?listen',b'LocalOptions=?dedicated=true?bIsLanMatch=true?MaxPlayers=1')
        if env.get('BL2_LOADER_TRANSITION')=='1':
            need(env.get('BL2_GUEST_TRAVEL')=='1' and data.count(b'TransitionMap=ExampleEntry.umap')==1,
                 'Unknown transition configuration')
            data=data.replace(b'TransitionMap=ExampleEntry.umap',b'TransitionMap=Loader.umap')
        if env.get('BL2_TRAVEL_PURGE_WINDOW')=='1':
            need(env.get('BL2_ROUND_TRIP')=='1' and not lan_ip and 'BL2_SOURCE_CLEANUP' not in env,
                 'Invalid purge trial')
            data=travel_purge_config(data,(original/'Engine/Config/BaseEngine.ini').read_bytes())
        if lan_ip:
            driver=b'NetworkDevice=OnlineSubsystemSteamworks.IpNetDriverSteamworks'
            fallback=b'NetworkDevice=IpDrv.TcpNetDriver'
            need(data.count(driver)==1 and b'Fallback'+fallback in (original/'Engine/Config/BaseEngine.ini').read_bytes(),
                 'No stock fallback IP driver')
            data=data.replace(driver,fallback)
            # Enable connection diagnostics, leaving DevNetTraffic suppressed.
            need(data.count(b'[Core.System]')==1,'Unknown logging configuration')
            data=data.replace(b'[Core.System]',b'[Core.System]\r\n-Suppress=DevNet')
        if env.get('BL2_LAB_AUDIO')=='1':
            from private_audio import audio_settings
            data=audio_settings(data)
        (runtime/'map.ini').write_bytes(data)
        bind(runtime/'map.ini',mount/config)
    if mode in ('steam-watch','steam-travel','steam-menu'):
        plugins=runtime/'Plugins'
        observer=runtime/'observer'
        plugins.mkdir()
        observer.mkdir()
        win=Path('Binaries/Win32')
        cmd+=['--bind',str(plugins),str(mount/win/'Plugins'),
              '--bind',str(observer),str(mount/'sdk_mods')]
        files=['ddraw.dll']+['Plugins/'+name for name in (
            'python3.dll','python314.dll','python314.zip','python314._pth',
            'DLLs/libffi-8.dll','DLLs/_ctypes.pyd','unrealsdk.dll','pyunrealsdk.dll','unrealsdk.toml')]
        manifest=json.loads((base/'sdk/inventory.json').read_text())
        for name in files:
            src=original/win/name
            need(src.resolve()==src and hashlib.sha256(src.read_bytes()).hexdigest()==manifest[str(src.relative_to(base))],
                 'Unexpected SDK file')
            bind(src,mount/win/name)
        sensor=here/'sensor.py'
        if mode in ('steam-travel','steam-menu'):
            source=sensor.read_text()
            if env.get('BL2_DLC_TRACE')=='1':
                before=env.get('BL2_BEFORE_TRAVEL')=='1'
                compatibility=env.get('BL2_INIT_COMPATIBILITY')=='1'
                source=(here/'dlc_trace.py').read_text()+'\n'+source.replace(
                    'TRACE = None', f"TRACE = DlcTrace(DEST.with_name('dlc.jsonl'), hooks, before={before}, compatibility={compatibility})")
                guest_trace=normal or env.get('BL2_CAMPAIGN_GUEST')=='1' or bool(env.get('BL2_JOIN_FLOW'))
                source=(here/'init_watch.py').read_text()+'\n'+source.replace(
                    'INIT_WATCH = None', f"INIT_WATCH = InitWatch(DEST.with_name('startup.jsonl'), unrealsdk, guest={guest_trace}, listen={normal})")
                if env.get('BL2_WORLD_SEED')=='1':
                    source=(here/'world_seed.py').read_text()+'\n'+source.replace(
                        'WORLD_SEED = None', 'WORLD_SEED = WorldSeed(unrealsdk, INIT_WATCH, '+repr(projection)+','+repr(env['BL2_LAB_LEVEL'])+')')
                    if env.get('BL2_JOIN_FLOW'):
                        source=source.replace('JOIN_FLOW = None',(here/'join_flow.py').read_text()+
                            "\nJOIN_FLOW = JoinFlow(DEST.with_name('join.jsonl'), INIT_WATCH, "+repr(env['BL2_JOIN_FLOW'])+")")
                        if env.get('BL2_MISSION_TRACK')=='1':
                            source=source.replace('MISSION_TRACK = None',(here/'mission_track.py').read_text()+
                                "\nMISSION_TRACK = MissionTrack(DEST.with_name('mission.jsonl'), INIT_WATCH, WORLD_SEED)")
                            if env.get('BL2_EARLY_JOURNAL')=='1':
                                source=source.replace('MAP_START = None',(here/'garage_probe.py').read_text()+'\n'+
                                    (here/'map_start.py').read_text()+
                                    "\nMAP_START = MapStart(DEST.with_name('map_start.jsonl'), MISSION_TRACK)")
                                if env.get('BL2_CAMPAIGN_GUEST')=='1':
                                    source=source.replace('AI_WATCH = None',(here/'ai_watch.py').read_text()+
                                        "\nAI_WATCH = AIWatch(DEST.with_name('ai.jsonl'), MISSION_TRACK)")
                                    source=source.replace('DIALOG_WATCH = None',(here/'dialog_watch.py').read_text()+
                                        "\nDIALOG_WATCH = DialogWatch(DEST.with_name('dialog.jsonl'), MISSION_TRACK)")
                        if env.get('BL2_PLAY_PROBE')=='1':
                            probe=(here/'play_probe.py').read_text()
                            extra=''
                            if env.get('BL2_SHOT_ORIGIN')=='1':
                                probe=(here/'shot_origin.py').read_text()+'\n'+probe+'\n'+(here/'throw_probe.py').read_text()
                                extra=', fix_origin=True, instant='+repr(env.get('BL2_INSTANT_BULLETS')=='1')
                            source=source.replace('PLAY_PROBE = None',probe+
                                f"\nPLAY_PROBE = PlayProbe(DEST.with_name('play.jsonl'), INIT_WATCH{extra})"+
                                ('\nPLAY_PROBE.tracking=True' if env.get('BL2_MISSION_TRACK')=='1' else ''))
            if normal:
                source=source.replace('JOIN_FLOW = None',(here/'join_flow.py').read_text()+
                    "\nJOIN_FLOW = JoinFlow(DEST.with_name('join.jsonl'), INIT_WATCH, 'observe')")
                source=(here/'normal_lan.py').read_text()+'\n'+source.replace(
                    'LAN = None', "LAN = NormalLan(unrealsdk, DEST.with_name('lan.jsonl'))")
            elif env.get('BL2_DISCOVERY')=='1':
                refresh=env.get('BL2_REFRESH_CONTENT')=='1'
                level=projection['level'] if env.get('BL2_COMPLETED_WORLD')=='1' else None
                # The two-step trial ends in a new Interlude_P world.
                source=(here/'discovery.py').read_text()+'\n'+source.replace(
                    'LAN = None', f"LAN = LanSession(unrealsdk, TRAVEL_TARGET, DEST.with_name('lan.jsonl'), refresh={refresh}, campaign_level={level!r})")
            if env.get('BL2_COMPARE_INIT')=='1':
                parts=['dialog_watch','ai_watch','compare_dialog','compare_ai','compare_garage','compare_init']
                code='\n'.join((here/(part+'.py')).read_text() for part in parts if
                      not (part=='dialog_watch' and 'class DialogWatch:' in source or
                           part=='ai_watch' and 'class AIWatch:' in source))
                source=source.replace('WORLD_COMPARE = None',code+
                    "\nWORLD_COMPARE = InitCompare(DEST.with_name('compare.jsonl'), INIT_WATCH)")
            if env.get('BL2_VIA_LOADER')=='1':
                stations=station_names if complete else None
                first=env.get('BL2_FIRST_LAYER')=='1'
                defer=env.get('BL2_DEFER_SCENES')=='1'
                route=env.get('BL2_ROUTE_CHECK')=='1'
                refresh_dynamic=env.get('BL2_REFRESH_DYNAMIC')=='1'
                garage=env.get('BL2_GARAGE_EVENT')=='1'
                check=env.get('BL2_GARAGE_CHECK')=='1'
                need(not check or garage,'Missing garage experiment')
                if env.get('BL2_STATION_CHECK')=='1':
                    from campaign import visited_stations
                    need(not env.get('BL2_CAMPAIGN_GUEST') and not normal,'Empty station check only')
                    stations=visited_stations(decoded)
                source=source.replace('LOADER_TRIAL = None',(here/'loader_trial.py').read_text()+
                    f"\nLOADER_TRIAL = LoaderTrial(DEST.with_name('loader.jsonl'), WORLD_SEED, {stations!r}, "
                    f"first_layer={first!r}, defer={defer!r}, route={route!r}, refresh_dynamic={refresh_dynamic!r}, "
                    f"garage={garage!r}, check={check!r})")
                if env.get('BL2_GUEST_TRAVEL')=='1':
                    need(complete and not normal and route!=(env.get('BL2_CAMPAIGN_GUEST')=='1'),'Wrong travel mode')
                    reconnect=env.get('BL2_RECONNECT')=='1'
                    cleanup=env.get('BL2_EMPTY_CLEANUP')=='1'
                    keep_lan=env.get('BL2_EMPTY_LAN_CHECK')=='1'
                    round_trip=env.get('BL2_ROUND_TRIP')=='1'
                    source_cleanup=env.get('BL2_SOURCE_CLEANUP')=='1'
                    purge_window=env.get('BL2_TRAVEL_PURGE_WINDOW')=='1'
                    native_rejoin=env.get('BL2_NATIVE_REJOIN')=='1'
                    recover_dust=env.get('BL2_RECOVER_DUST')=='1'
                    source=source.replace('GUEST_TRAVEL = None',(here/'guest_travel.py').read_text()+
                        f"\nGUEST_TRAVEL = GuestTravel(DEST.with_name('guest_travel.jsonl'), LOADER_TRIAL, "
                        f"reconnect={reconnect!r},cleanup={cleanup!r},keep_lan={keep_lan!r},round_trip={round_trip!r},"
                        f"lan_ip={bool(lan_ip and round_trip)!r},source_cleanup={source_cleanup!r},"
                        f"purge_window={purge_window!r},native_rejoin={native_rejoin!r},recover_dust={recover_dust!r})")
            sensor=runtime/'travel.py'
            if mode=='steam-travel':
                source=source.replace('TRAVEL_TARGET = None', 'TRAVEL_TARGET = '+repr(env['BL2_LAB_LEVEL']))
            compile(source,'sensor.py','exec')
            sensor.write_text(source)
        bind(sensor,mount/'sdk_mods/__main__.py')
        settings=runtime/'options.py'
        options=(here/'options.py').read_text()
        if normal:
            options=options.replace("'-ResX=640','-ResY=360'","'-ResX=384','-ResY=216'",1)
        settings.write_text(options+"\nif user_settings: user_settings['WINEDLLOVERRIDES']='ddraw=n,b'\n")
    bind(settings,folder/'common/Proton 10.0/user_settings.py')
    bind(here/'steam_session.py','/steam_session.py')
    env.update(XDG_DATA_HOME='/home/bl2/.local/share',XDG_CONFIG_HOME='/home/bl2/.config',
               XDG_CACHE_HOME='/home/bl2/.cache',XDG_SESSION_TYPE='x11',XDG_CURRENT_DESKTOP='Openbox',
               SHELL='/bin/bash',PROTON_USE_WINED3D='1',PROTON_LOG='1',PROTON_LOG_DIR='/tmp',LP_NUM_THREADS='2' if normal else '1')
