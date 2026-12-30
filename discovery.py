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


class LanSession:
    def __init__(self, sdk, target, logfile):
        self.sdk = sdk
        self.target = target
        self.logfile = Path(logfile)
        self.attempted = False
        self.last = -100
        self.requested = None

    def log(self, **row):
        with self.logfile.open('a', encoding='utf-8') as fp:
            fp.write(json.dumps(row, sort_keys=True)+'\n')

    def observe(self, world, engine):
        if (str(world._path_name()).split('.')[0].lower() != self.target.lower()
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
        self.log(t=round(now,1),interface=maybe(lambda:str(interface.Class.Name)),
                 subsystem=maybe(lambda:str(game.OnlineSub.Class.Name)),
                 lan_port=maybe(lambda:int(interface.LanAnnouncePort)), session=key,
                 status=status, flags=flags(current),
                 state=maybe(lambda:int(interface.GetGameState(key))),
                 lan_state=maybe(lambda:int(interface.LanBeaconState)),
                 settings_type=maybe(lambda:str(current.Class.Name)))
        if self.attempted or now<12 or status!='absent':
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
