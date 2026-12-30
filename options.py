"""One launch only. Only mounted in the disconnected test environment."""
import os,sys
user_settings={}
if (os.environ.get('SteamGameId')=='49520' or os.environ.get('SteamAppId')=='49520') and '-NoLauncher' in sys.argv:
    if 'server' in sys.argv and 'Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1' in sys.argv:
        # Steam prepends its game arguments to the private saved launch options.
        index=next(i for i,v in enumerate(sys.argv) if v.replace('\\','/').lower().endswith('/launcher.exe'))
        sys.argv[index+1:]=['-NoLauncher','server','Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1','-log','-forcelogflush','-unattended','-NoStartupMovies','-Windowed','-ResX=640','-ResY=360']
        user_settings['WINEDEBUG']='-all,err+all,+debugstr'
        user_settings['PROTON_USE_WINED3D']='1'
