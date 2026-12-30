"""Small, read-only SDK observer for DLC startup and empty-world campaign fields."""
import json
import re
import time
from pathlib import Path


def iw_get(obj,key,default=None):
    try:
        return getattr(obj,key)
    except Exception:
        return default


def iw_route(obj):
    try:
        return str(obj._path_name())
    except Exception:
        return ''


def iw_names(obj):
    try:
        return [s for s in dir(obj) if not s.startswith('_') and s.isidentifier() and len(s)<80]
    except Exception:
        return []


def iw_params(fn):
    try:
        return [str(p.Name) for p in fn._properties() if int(p.PropertyFlags)&128][:15]
    except Exception:
        return None


def iw_func(obj,name):
    value=iw_get(obj,name)
    if not callable(value):
        return None
    for attr in ('_func','func'):
        f=iw_get(value,attr)
        if f is not None and iw_route(f):
            return f
    return value


def iw_scalar(value):
    if type(value) is bool or (type(value) in (float,int) and -1<=value<=1000):
        return value
    return None


def iw_arg(prop,depth=0):
    desc=[str(prop.Name),str(prop.Class.Name),int(prop.PropertyFlags)&0x7ff]
    if depth<2:
        inner=iw_get(prop,'Inner')
        struct=iw_get(prop,'Struct')
        if inner is not None:desc.append(iw_arg(inner,depth+1))
        if struct is not None:
            desc.append(iw_route(struct))
            desc.append([iw_arg(p,depth+1) for p in struct._properties()][:32])
    return desc


def iw_call(obj,method):
    try:
        return getattr(obj,method)()
    except Exception:
        return None

class InitWatch:
    # Server-visible events only. An absent callback alone does not establish
    # that the remote client skipped a step. Never inspect save/RPC parameters.
    guest_events={
        'WillowGame.WillowPlayerController': frozenset((
            'AttemptReplicateSaveGame','CreateSaveGameReplicationChannel',
            'NotifyReceivedSaveGameChannel','ClientApplySaveGame','ServerSetSaveGameData',
            'ServerUpdatePRIWithSaveGame','ServerSetItemSaveGameData',
            'ServerSetWeaponSaveGameData','ServerItemSaveGameDataCompleted',
            'ApplyPlayerSaveGameData','ApplyInventorySaveGameData','ApplyWeaponSaveGameData',
            'ServerRequestMissionData','ClientReceiveMissionData','ClientValidateMissionData')),
        'WillowGame.MissionTracker': frozenset(('SendMissionData','RemoteUpdateMissionData')),
    }
    dlc=re.compile(r'dlc|compatibility|downloadable|installcontent|title(screen|menu)|press(start|anykey)|postfrontend|frontend(start|loaded)|^start$|^onstart$|^inputkey$',re.I)
    campaign=re.compile(r'playthrough|gamestage|difficult|experiencelevel|overpowerlevel|^level(cap|number)|^current(level|mission)|^numplayers|^mission(level|progress)|savegame(manager|loader)|^missiontracker|^regiongamestage|^load(save|game)',re.I)
    excluded=re.compile(r'license|marketplace|password|token|key(?!$)|privilege|entitlement|ownership|auth|purchase|account|^WPS_|^PROPERTY_',re.I)

    def __init__(self,path,sdk,guest=False):
        self.path=Path(path)
        self.guest=guest
        self.guest_counts={}
        self.sdk=sdk
        self.start=time.monotonic()
        self.routes=set()
        self.visited=set()
        self.fields={}
        self.prev=None
        self.n=0
        self.counters={}
        self.next_scan=-1
        self.checked=set()
        self.log(begin=True)

    def guest_observer(self,name):
        def after(_obj,_args,_ret,_func):
            try:
                n=self.guest_counts.get(name,0)+1
                self.guest_counts[name]=n
                if n==1:self.log(guest_event=name)
            except Exception:
                pass
        return after

    def watch_guest(self,cls,name,path):
        if not self.guest or name not in self.guest_events.get(cls,()):return
        api=self.sdk.hooks
        try:
            api.add_hook(path,api.Type.POST,'bl2_dlc_startup.guest',self.guest_observer(name))
            self.log(guest_registered=name)
        except Exception as exc:
            self.log(guest_unavailable=name,kind=type(exc).__name__)

    def log(self,**kw):
        if self.n>=500:
            return
        self.n+=1
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(dict(t=round(time.monotonic()-self.start,4),**kw),sort_keys=True)+'\n')

    def bits(self):
        engine=self.sdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
        manager=engine.DLCManager
        return dict(allow=bool(manager.bCanInstallCompatibilityContent),
                    pending=bool(manager.bDlcEnumOutstanding),local=len(engine.GamePlayers))

    def event(self,path,phase):
        def watch(obj,args,ret,func):
            try:
                status=self.bits()
                code=(path,phase,status['allow'],status['pending'])
                n=self.counters.get(code,0)
                self.counters[code]=n+1
                if n<2 or path.endswith((':FindDLC',':CanInstallCompatibilityContent',':RefreshDLC')):
                    self.log(call=path,phase=phase,**status)
            except Exception:
                pass
        return watch

    def watch(self,path):
        if path in self.routes or len(self.routes)>=160:
            return
        self.routes.add(path)
        api=self.sdk.hooks
        for phase,kind in [('pre',api.Type.PRE),('post',api.Type.POST)]:
            try:api.add_hook(path,kind,'bl2_dlc_startup.'+phase,self.event(path,phase))
            except Exception as exc:self.log(unavailable=path,kind=type(exc).__name__)

    def inspect(self,obj,cls):
        if cls in self.visited or obj is None:
            return
        self.visited.add(cls)
        names=iw_names(obj)
        methods={}
        properties=[]
        for name in names:
            if self.excluded.search(name) or not (self.dlc.search(name) or self.campaign.search(name)
                    or (self.guest and name in self.guest_events.get(cls,()))
                    or re.search('savegame|savedgame|missiondata|regionstage|globalinstance|missiontracker|worlddata|savefile|loadplayer',name,re.I)
                    or cls.endswith(('SaveGameManager','MissionTracker')) and re.search('Load|Mission|Sav|Init|Region',name)):
                continue
            fn=iw_func(obj,name)
            if fn is None:
                if self.campaign.search(name):
                    properties.append(name)
                continue
            path=iw_route(fn)
            if not re.fullmatch(r'(?:Engine|WillowGame|GearboxFramework)\.\w+:\w+',path):
                path=cls+':'+name
            methods[name]=iw_params(fn)
            self.watch_guest(cls,name,path)
            if name in ('InitializeWorldMissionState','SetCurrentPlaythrough','SetPlaythroughOverride',
                        'GetAllMissions','SetActiveMission','RefreshDLC','GetCachedPlayerSaveGame'):
                try:self.log(signature=path,args=[iw_arg(p) for p in fn._properties() if int(p.PropertyFlags)&128])
                except Exception as exc:self.log(signature_error=path,kind=type(exc).__name__)
            if self.dlc.search(name) and not re.search(r'^(Get|Is|FindMatching|Has|Check)|Notification|Offer|Balance',name,re.I):
                self.watch(path)
        self.fields[cls]=properties
        self.log(cls=cls,methods=methods,fields=properties)
        if cls=='WillowGame.WillowDownloadableContentManager':
            for key in ('CanInstallCompatibilityContent','RefreshDLC'):
                val=iw_get(obj,key)
                fn=iw_func(obj,key)
                self.log(method=key,kind=type(val).__name__,wrapper=[k for k in dir(val) if 'func' in k.lower()],
                         route=iw_route(fn),params=iw_params(fn))

    def poll(self,world,engine):
        now=time.monotonic()
        if now<self.next_scan:
            return
        self.next_scan=now+0.3
        targets=[('WillowGame.WillowDownloadableContentManager',engine.DLCManager),
                 ('Engine.DownloadableContentEnumerator',engine.DLCEnumerator),
                 ('WillowGame.WillowGameEngine',engine),
                 ('WillowGame.WillowCoopGameInfo',world.Game),
                 ('WillowGame.WillowGameReplicationInfo',iw_get(world,'GRI')),
                 ('Engine.WorldInfo',world)]
        for cls in ('WillowGame.FrontendGFxMovie','WillowGame.WillowPlayerController',
                    'WillowGame.WillowSaveGameManager','WillowGame.WillowMissionTracker',
                    'WillowGame.WillowGlobalInstance','WillowGame.WillowGameInstance',
                    'WillowGame.WillowPlayerSaveGame','WillowGame.WillowGameInfo',
                    'WillowGame.MissionTracker','WillowGame.WillowPersistentData',
                    'WillowGame.WillowSaveGame','WillowGame.WillowGameViewportClient'):
            if cls not in self.visited:
                try:
                    self.inspect(self.sdk.find_class(cls).ClassDefaultObject,cls)
                except Exception:
                    self.visited.add(cls)
        values={}
        for cls,obj in targets:
            if obj is None:
                continue
            self.inspect(obj,cls)
            props={}
            for name in self.fields.get(cls,()):
                v=iw_scalar(iw_get(obj,name))
                if v is not None:props[name]=v
            if props:values[cls]=props
        pkg=iw_route(world).split('.')[0].lower()
        gri=iw_get(world,'GRI')
        tracker=iw_get(gri,'MissionTracker')
        if tracker is not None and pkg in ('menumap','glacial_p') and pkg not in self.checked and world.TimeSeconds>1.5:
            self.checked.add(pkg)
            names=[k for k in iw_names(tracker) if re.search('mission|objective',k,re.I)
                   and not callable(iw_get(tracker,k))]
            self.log(stage=pkg,tracker_fields=names)
            for kind in ('WillowGame.WillowSaveGameManager','WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'):
                try:
                    hits=[a for a in self.sdk.find_all(kind) if not str(a.Name).startswith('Default__')]
                    self.log(stage=pkg,objects=kind,count=len(hits))
                except Exception as exc:self.log(stage=pkg,objects=kind,error=type(exc).__name__)
            for fn in ('SetCurrentPlaythrough','SetPlaythroughOverride','InitializeWorldMissionState',
                       'ApplyMissionSaveGameData','ApplyGameStageData','BeginLoadGame','EndLoadGame'):
                try:
                    for target in (gri,tracker):
                        route=iw_route(iw_func(target,fn))
                        if route:self.watch(route)
                except Exception:pass
        live=None
        if tracker is not None and pkg=='glacial_p' and world.TimeSeconds>2 and not len(engine.GamePlayers):
            live=dict(active_mission=iw_call(tracker,'GetActiveMission') is not None,
                      playback=iw_scalar(iw_call(gri,'GetCurrPlaythrough')),
                      has_compatibility=iw_scalar(iw_call(engine.DLCManager,'HasCompatibilityData')),
                      needs_pack=iw_scalar(iw_call(engine.DLCManager,'NeedsCompatibilityPack')))
            for field in ('MissionData','MissionList','Missions','ActiveMissions','MissionStates','MissionStatusData','WorldMissionData'):
                try:live[field]=len(getattr(tracker,field))
                except Exception:pass
        row=dict(world=pkg if pkg in ('menumap','glacial_p') else 'other',
                 live=live,
                 tracker=iw_get(iw_get(world,'GRI'),'MissionTracker') is not None,
                 net=int(world.NetMode),players=int(world.Game.NumPlayers),
                 campaign=values,**self.bits())
        if row!=self.prev:
            self.prev=row
            self.log(**row)
