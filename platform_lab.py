"""Start the existing private Steam client offline. Never copy or read its login data."""
from pathlib import Path
import tempfile, re, os, hashlib, json

def with_steam(base,apps,here,cmd,env,bind,need,mode,lan_ip=False):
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
    if mode in ('steam-map','steam-watch','steam-travel'):
        # A private copy is mounted over the read-only original for this namespace only.
        config=Path('WillowGame/Config/DefaultEngine.ini')
        data=(original/config).read_bytes()
        need(data.count(b'Map=MenuMap.umap')==2 and data.count(b';LocalOptions=?listen')==1,
             'Unexpected engine defaults')
        if mode!='steam-travel':
            data=data.replace(b'Map=MenuMap.umap',b'Map='+env['BL2_LAB_LEVEL'].encode('ascii')+b'.umap')
        data=data.replace(b';LocalOptions=?listen',b'LocalOptions=?dedicated=true?bIsLanMatch=true?MaxPlayers=1')
        if lan_ip:
            driver=b'NetworkDevice=OnlineSubsystemSteamworks.IpNetDriverSteamworks'
            fallback=b'NetworkDevice=IpDrv.TcpNetDriver'
            need(data.count(driver)==1 and b'Fallback'+fallback in (original/'Engine/Config/BaseEngine.ini').read_bytes(),
                 'No stock fallback IP driver')
            data=data.replace(driver,fallback)
            # Enable connection diagnostics, leaving DevNetTraffic suppressed.
            need(data.count(b'[Core.System]')==1,'Unknown logging configuration')
            data=data.replace(b'[Core.System]',b'[Core.System]\r\n-Suppress=DevNet')
        (runtime/'map.ini').write_bytes(data)
        bind(runtime/'map.ini',mount/config)
    if mode in ('steam-watch','steam-travel'):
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
        if mode=='steam-travel':
            source=sensor.read_text()
            if env.get('BL2_DISCOVERY')=='1':
                refresh=env.get('BL2_REFRESH_CONTENT')=='1'
                source=(here/'discovery.py').read_text()+'\n'+source.replace(
                    'LAN = None', f"LAN = LanSession(unrealsdk, TRAVEL_TARGET, DEST.with_name('lan.jsonl'), refresh={refresh})")
            sensor=runtime/'travel.py'
            sensor.write_text(source.replace('TRAVEL_TARGET = None', 'TRAVEL_TARGET = '+repr(env['BL2_LAB_LEVEL'])))
        bind(sensor,mount/'sdk_mods/__main__.py')
        settings=runtime/'options.py'
        settings.write_text((here/'options.py').read_text()+"\nif user_settings: user_settings['WINEDLLOVERRIDES']='ddraw=n,b'\n")
    bind(settings,folder/'common/Proton 10.0/user_settings.py')
    bind(here/'steam_session.py','/steam_session.py')
    env.update(XDG_DATA_HOME='/home/bl2/.local/share',XDG_CONFIG_HOME='/home/bl2/.config',
               XDG_CACHE_HOME='/home/bl2/.cache',XDG_SESSION_TYPE='x11',XDG_CURRENT_DESKTOP='Openbox',
               SHELL='/bin/bash',PROTON_USE_WINED3D='1',PROTON_LOG='1',PROTON_LOG_DIR='/tmp',LP_NUM_THREADS='1')
