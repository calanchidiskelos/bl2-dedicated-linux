"""One launch only. Only mounted in the disconnected test environment."""
import os,sys
user_settings={}
if (os.environ.get('SteamGameId')=='49520' or os.environ.get('SteamAppId')=='49520') and '-NoLauncher' in sys.argv:
    allowed=('Interlude_P','Glacial_P','SouthernShelf_P','Sanctuary_P')
    urls=[x+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1' for x in allowed]
    request=next((x for x in sys.argv if x in urls),None)
    if '-BL2LabMenu' in sys.argv and 'server' not in sys.argv and not request:
        if os.environ.get('BL2_LAB_AUDIO')=='1':
            user_settings.update(PULSE_SERVER='unix:/run/user/1000/pulse/native',PULSE_SINK='auto_null')
        index=next(i for i,v in enumerate(sys.argv) if v.replace('\\','/').lower().endswith('/launcher.exe'))
        sys.argv[index+1:]=['-NoLauncher','-log','-forcelogflush','-NoStartupMovies','-Windowed','-ResX=640','-ResY=360']
        user_settings['WINEDEBUG']='-all,err+all,+debugstr'
        user_settings['PROTON_USE_WINED3D']='1'
    if 'server' in sys.argv and request:
        if os.environ.get('BL2_LAB_AUDIO')=='1':
            user_settings.update(PULSE_SERVER='unix:/run/user/1000/pulse/native',PULSE_SINK='auto_null')
        # Steam prepends its game arguments to the private saved launch options.
        index=next(i for i,v in enumerate(sys.argv) if v.replace('\\','/').lower().endswith('/launcher.exe'))
        sys.argv[index+1:]=['-NoLauncher','server',request,'-log','-forcelogflush','-unattended','-NoStartupMovies','-Windowed','-ResX=640','-ResY=360']
        user_settings['WINEDEBUG']='-all,err+all,+debugstr'
        user_settings['PROTON_USE_WINED3D']='1'
