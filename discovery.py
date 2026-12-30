"""Observe the local UE3 session and request a single genuine LAN match."""
import json
from pathlib import Path


def maybe(getter):
    try:
        return getter()
    except Exception:
        return None


def flags(settings):
    if settings is None:
        return {}
    return {key:maybe(lambda: int(getattr(settings, key))) for key in
            ('bIsLanMatch', 'bIsDedicated', 'bShouldAdvertise', 'bAllowJoinInProgress',
             'NumPublicConnections', 'NumPrivateConnections', 'NumOpenPublicConnections')}


def describe_content(obj):
    """Public SDK fields only. Keep collection sizes, never entries or identifiers."""
    if obj is None:
        return None
    fields = {}
    for name in dir(obj):
        key = name.lower()
        if (name.startswith(('_','WPS_','PROPERTY_')) or not name.isidentifier() or len(name)>80
                or not any(word in key for word in ('dlc','downloadable','compat','content','enumerat','patch'))
                or any(word in key for word in ('user','license','auth','account','token','key','password'))):
            continue
        value = maybe(lambda: getattr(obj,name))
        if callable(value):
            if key.startswith(('find','start','enumerate','refresh','scan','get','init','load','read','request','is','can')):
                fields[name] = {'method':True}
            continue
        if type(value) is bool:
            fields[name] = value
        elif type(value) is not str and value is not None and maybe(lambda:len(value)) is not None:
            fields[name] = {'count':len(value)}
        else:
            fields[name] = {'present':value is not None}
    return fields


def content_state(sdk, engine, game, current):
    result = {}
    for label, obj in [('engine',engine),('game',game),('session',current)]:
        result[label] = maybe(lambda:describe_content(obj))
    for cls in ('WillowDownloadableContentManager','DownloadableContentEnumerator'):
        live = maybe(lambda: [x for x in sdk.find_all(cls)
                              if not str(x.Name).startswith('Default__')])
        result[cls] = None if live is None else dict(count=len(live),
            fields=maybe(lambda:describe_content(live[0])) if live else None)
    return result


class LanSession:
    def __init__(self, sdk, target, logfile, refresh=False,via_loader=False):
        self.sdk = sdk
        self.via_loader=via_loader
        self.target = target
        self.logfile = Path(logfile)
        self.attempted = False
        self.last = -100
        self.requested = None
        self.content_samples = set()
        self.refresh = refresh

    def log(self, **row):
        with self.logfile.open('a', encoding='utf-8') as fp:
            fp.write(json.dumps(row, sort_keys=True)+'\n')

    def observe(self, world, engine):
        package=str(world._path_name()).split('.')[0].lower()
        if self.via_loader and (self.target.lower()!='interlude_p' or package!='loader'
                or maybe(lambda:str(world.CommittedPersistentLevel._path_name()).partition('.')[0].lower())!='interlude_p'):
            return
        if ((not self.via_loader and package!=self.target.lower())
                or int(world.NetMode)!=1 or len(engine.GamePlayers)!=0
                or world.Game.NumPlayers!=0 or world.Game.MaxPlayers!=1
                or len(world.PreparingLevelNames)!=0 or len(world.StreamingLevels)==0):
            return
        now = float(world.TimeSeconds)
        if now < 2 or now < self.last+3:
            return
        self.last = now
        game = world.Game
        interface = maybe(lambda:game.GameInterface)
        if interface is None:
            interface = maybe(lambda:game.OnlineSub.GameInterface)
        key = maybe(lambda:str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName))
        key = key if key in ('Game', 'GameSession') else 'Game'
        current = None
        status = 'unavailable'
        if interface is not None:
            try:
                current = interface.GetGameSettings(key)
                status = 'active' if current is not None else 'absent'
            except Exception as exc:
                status = type(exc).__name__
        phase = 'early' if now < 12 else 'late' if now >= 25 else None
        extra = {}
        if phase and phase not in self.content_samples:
            self.content_samples.add(phase)
            extra['content'] = maybe(lambda:content_state(self.sdk,engine,game,current))
        self.log(t=round(now,1),interface=maybe(lambda:str(interface.Class.Name)),
                 subsystem=maybe(lambda:str(game.OnlineSub.Class.Name)),
                 lan_port=maybe(lambda:int(interface.LanAnnouncePort)), session=key,
                 status=status, flags=flags(current),
                 state=maybe(lambda:int(interface.GetGameState(key))),
                 lan_state=maybe(lambda:int(interface.LanBeaconState)),
                 settings_type=maybe(lambda:str(current.Class.Name)),**extra)
        if self.refresh and not self.attempted and now<12 and status=='absent':
            self.refresh = False
            manager = maybe(lambda: engine.DLCManager)
            idle = maybe(lambda: str(manager.Class.Name)=='WillowDownloadableContentManager'
                         and not str(manager.Name).startswith('Default__')
                         and not manager.bDlcEnumOutstanding and not manager.bDlcOfferEnumOutstanding
                         and not len(manager.AllContent) and not len(manager.InstalledContent)
                         and not len(manager.RejectedContent))
            if idle:
                self.log(action='refresh_requested')
                try:
                    manager.RefreshDLC()
                    self.log(action='refresh_returned')
                except Exception as exc:
                    self.log(action='refresh_failed',kind=type(exc).__name__)
            else:
                self.log(action='refresh_skipped')
            return
        if self.attempted or now<12 or status!='absent':
            return
        if maybe(lambda: engine.DLCManager.bDlcEnumOutstanding):
            return
        self.attempted = True
        stage='construct'
        try:
            cls=self.sdk.find_class('WillowGame.WillowOnlineGameSettings')
            obj=self.sdk.construct_object(cls,interface)
            if str(obj.Class.Name)!='WillowOnlineGameSettings' or str(obj.Name).startswith('Default__'):
                raise ValueError('Not a new match')
            stage='settings'
            values=dict(bIsLanMatch=True,bIsDedicated=True,bShouldAdvertise=True,
                        bAllowJoinInProgress=True,NumPublicConnections=1,NumPrivateConnections=0)
            for k,v in values.items():
                setattr(obj,k,v)
            if any(getattr(obj,k)!=v for k,v in values.items()):
                raise ValueError('Unexpected settings')
            self.requested=obj
            self.log(action='request',flags=flags(obj))
            stage='create'
            ok=interface.CreateOnlineGame(0,key,obj)
            self.log(action='returned',accepted=bool(ok))
        except Exception as exc:
            self.log(action='failed',stage=stage,kind=type(exc).__name__)
