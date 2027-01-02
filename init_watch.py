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


def iw_interlude(world):
    """Direct travel, or a confirmed dedicated Loader between transitions."""
    pkg=iw_route(world).partition('.')[0].lower()
    if pkg=='interlude_p':return True
    try:
        return (pkg=='loader' and world.NetMode==1 and not len(world.PreparingLevelNames)
                and len(world.StreamingLevels)>0 and
                iw_route(world.CommittedPersistentLevel).partition('.')[0].lower()=='interlude_p')
    except Exception:return False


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


def iw_start_state(obj):
    """Keep unknown values distinct from SGS_None."""
    state=iw_get(obj,'StartGameState')
    if isinstance(state,(str,bytes,bool,float)) or state is None:return None
    try:
        value=int(state)
        if 0<=value<=4:return value
    except (TypeError,ValueError,OverflowError):
        pass
    return None


def iw_start_pair(world):
    return dict(game_state=iw_start_state(world.Game),gri_state=iw_start_state(world.GRI))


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


def iw_present(obj,key):
    try:
        return getattr(obj,key) is not None
    except Exception:
        return None


def iw_length(obj,key):
    try:
        entries=getattr(obj,key)
        if isinstance(entries,(str,bytes)):return None
        n=len(entries)
        if 0<=n<=8192:return n
    except Exception:
        return None


def iw_listen_host(world,engine):
    """A local actor must belong to this world, even during map transitions."""
    try:
        if int(world.NetMode)!=2 or len(engine.GamePlayers)!=1:return None
        host=engine.GamePlayers[0].Actor
        if (host is not None and str(host.Class.Name)=='WillowPlayerController'
                and host.bDeleteMe is False and host.WorldInfo==world):
            return host
    except Exception:
        pass
    return None


def iw_remote_pri(world,engine,listen=False):
    if listen:
        # PRI order isn't stable. Both owners must point back to their own PRI.
        try:
            host=iw_listen_host(world,engine)
            if (host is None or world.Game.NumPlayers!=2 or len(world.PreparingLevelNames)
                    or len(world.GRI.PRIArray)!=2):
                return None
            found_host=False
            guest=None
            for pri in world.GRI.PRIArray:
                owner=pri.Owner
                if (owner is None or str(owner.Class.Name)!='WillowPlayerController'
                        or owner.bDeleteMe is not False or owner.WorldInfo!=world
                        or owner.PlayerReplicationInfo!=pri):
                    return None
                if owner==host:found_host=True
                else:guest=pri
            return guest if found_host else None
        except Exception:
            return None
    if (int(world.NetMode)!=1 or len(engine.GamePlayers)!=0 or world.Game.NumPlayers!=1
            or world.Game.MaxPlayers!=1 or len(world.PreparingLevelNames)
            or len(world.GRI.PRIArray)!=1):
        return None
    return world.GRI.PRIArray[0]


def iw_character(world,engine,listen=False):
    """Only sample the single remote owner. Missing data must not look like zero."""
    pri=iw_remote_pri(world,engine,listen)
    if pri is None:return None
    pc=iw_get(pri,'Owner')
    if (pc is None or str(pc.Class.Name)!='WillowPlayerController' or iw_get(pc,'bDeleteMe') is not False
            or iw_get(pc,'WorldInfo')!=world or iw_get(pc,'PlayerReplicationInfo')!=pri):
        return dict(owner=False)
    state=dict(owner=True,loaded=iw_scalar(iw_get(pri,'bSaveGameLoaded')),
               saving=iw_scalar(iw_get(pri,'bIsSaving')),
               waiting_id=iw_scalar(iw_get(pc,'bWaitingForSaveGameId')),
               waiting_character=iw_scalar(iw_get(pc,'bWaitingForAsyncCharacterLoad')),
               loading_class=iw_scalar(iw_get(pc,'bLoadingCharacterPackageForClassSwitch')),
               holding=iw_scalar(iw_get(pc,'bIsInHolding')),
               has_class=iw_present(pc,'CharacterClass'),last_save=iw_present(pc,'LastLoadedSaveGame'),
               pri_level=iw_scalar(iw_get(pri,'ExpLevel')),
               save_level=iw_scalar(iw_call(pc,'GetExpLevelLoadedFromSavedGame')),
               mode=iw_scalar(iw_call(pc,'GetCurrentPlaythrough')),
               mission_pages=iw_length(pc,'MissionPlaythroughs'),
               mission_data=iw_length(pc,'MissionPlaythroughData'))
    pawn=iw_get(pc,'Pawn')
    state['possessed']=bool(pawn is not None and iw_get(pawn,'Controller')==pc
                            and iw_get(pawn,'WorldInfo')==world and iw_get(pawn,'bDeleteMe') is False)
    if not state['possessed']:return state
    manager=iw_get(pawn,'InvManager')
    shield=iw_call(pawn,'GetMaxShieldStrength')
    state.update(level=iw_scalar(iw_call(pawn,'GetExpLevel')),
                 stage=iw_scalar(iw_call(pawn,'GetGameStage')),
                 inventory_stage=iw_scalar(iw_call(pawn,'GetGameStageForSpawnedInventory')),
                 weapon=iw_present(pawn,'Weapon'),inventory_manager=iw_present(pawn,'InvManager'),
                 shield_capacity_positive=shield>0 if type(shield) in (float,int) else None,
                 inventory_head=iw_present(manager,'InventoryChain'),
                 backpack=iw_length(manager,'Backpack'),equipped=iw_length(manager,'EquippedItems'),
                 weapons=iw_length(manager,'EquippedWeapons'))
    return state


class InitWatch:
    # Server-visible events only. An absent callback alone does not establish
    # that the remote client skipped a step. Never inspect save/RPC parameters.
    guest_events={
        'WillowGame.WillowPlayerController': frozenset((
            'CanSaveGame','SaveGame','SavePlayerSaveGameData',
            'CheckSentFullSaveGame','DoReceivedSaveGameValuesMatchExpected',
            'AttemptReplicateSaveGame','CreateSaveGameReplicationChannel',
            'NotifyReceivedSaveGameChannel','ClientApplySaveGame','ServerSetSaveGameData',
            'ServerUpdatePRIWithSaveGame','ServerSetItemSaveGameData',
            'ServerSetWeaponSaveGameData','ServerItemSaveGameDataCompleted',
            'ApplyPlayerSaveGameData','ApplyInventorySaveGameData','ApplyWeaponSaveGameData',
            'ServerSetInventorySlotSaveGameData','ServerSkillSaveGameDataCompleted',
            'NotifyClosedSaveGameChannel','FinishSaveGameLoad','ClientPublishCachedSaveGameToPRI',
            'ApplyMissionSaveGameData','RequestMissionData','ServerRequestMissionData',
            'ClientReceiveMissionData','ClientValidateMissionData')),
        'WillowGame.MissionTracker': frozenset(('SendMissionData','RemoteUpdateMissionData')),
    }
    # Time transfer callbacks already observed by this probe. No extra hooks,
    # RPC arguments, save contents or references to a previous world.
    transfer_events=guest_events['WillowGame.WillowPlayerController']-{
        'CanSaveGame','SaveGame','SavePlayerSaveGameData'}
    dlc=re.compile(r'dlc|compatibility|downloadable|installcontent|title(screen|menu)|press(start|anykey)|postfrontend|frontend(start|loaded)|^start$|^onstart$|^inputkey$',re.I)
    campaign=re.compile(r'playthrough|gamestage|difficult|experiencelevel|overpowerlevel|^level(cap|number)|^current(level|mission)|^numplayers|^mission(level|progress)|savegame(manager|loader)|^missiontracker|^regiongamestage|^load(save|game)',re.I)
    excluded=re.compile(r'license|marketplace|password|token|key(?!$)|privilege|entitlement|ownership|auth|purchase|account|^WPS_|^PROPERTY_',re.I)

    def __init__(self,path,sdk,guest=False,listen=False):
        if listen and not guest:raise ValueError('Listen sampling requires guest observation')
        self.path=Path(path)
        self.guest=guest
        self.listen=listen
        self.guest_counts={}
        self.guest_checks={}
        self.admission=0
        self.prelogin_at=None
        self.transfer_seen=set()
        self.host_counts={}
        self.unknown_counts={}
        self.host_checks={}
        self.unknown_checks={}
        self.character_last=None
        self.character_deadline=0
        self.character_samples=0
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

    def listen_role(self,obj):
        # Resolve the current actors anew. Never keep a controller across travel,
        # consult RPC parameters or assume that a non-local call is from the peer.
        try:
            if str(obj.Class.Name)!='WillowPlayerController':return 'unknown'
            engine=self.sdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
            world=obj.WorldInfo
            host=iw_listen_host(world,engine)
            if host is not None and host==obj:return 'host'
            pri=iw_remote_pri(world,engine,listen=True)
            if pri is not None and pri.Owner==obj:return 'guest'
        except Exception:
            pass
        return 'unknown'

    def listen_summary(self,world):
        if not self.listen:return {}
        level=iw_route(world).split('.')[0].lower()
        if level not in ('menumap','glacial_p','interlude_p','southernshelf_p','sanctuary_p'):
            level='other'
        return dict(listen_world=level,host_events=self.host_counts,host_checks=self.host_checks,
                    unknown_events=self.unknown_counts,unknown_checks=self.unknown_checks)

    def guest_observer(self,name):
        def after(_obj,_args,_ret,_func):
            try:
                role=self.listen_role(_obj) if self.listen else 'guest'
                if role=='host':counts,checks=self.host_counts,self.host_checks
                elif role=='unknown':counts,checks=self.unknown_counts,self.unknown_checks
                else:counts,checks=self.guest_counts,self.guest_checks
                n=counts.get(name,0)+1
                counts[name]=n
                first=n==1
                transfer=(self.prelogin_at is not None and name in self.transfer_events
                          and name not in self.transfer_seen)
                if first or transfer:
                    row={role+'_event':name} if first else {}
                    if transfer:
                        self.transfer_seen.add(name)
                        row.update(save_first=name,admission=self.admission,hook_wall=round(time.monotonic(),6),system_ns=time.time_ns(),
                                   since_prelogin=round(time.monotonic()-self.prelogin_at,4))
                    self.log(**row)
                # Count only actual Boolean returns. Never invoke the check ourselves.
                if name in ('CanSaveGame','DoReceivedSaveGameValuesMatchExpected'):
                    results=checks.setdefault(name,dict(yes=0,no=0,unknown=0))
                    key='yes' if _ret is True else 'no' if _ret is False else 'unknown'
                    results[key]+=1
            except Exception:
                pass
        return after

    def guest_boundary(self,phase,world,engine):
        # Bound counters to the connection, including any calls within Logout.
        if not self.guest or phase not in ('prelogin','after_logout'):return
        # A map change can reach the next PreLogin without a prior Logout.
        self.prelogin_at=None
        if self.listen:
            if iw_listen_host(world,engine) is None or world.Game.NumPlayers!=1:return
        elif int(world.NetMode)!=1 or len(engine.GamePlayers)!=0 or world.Game.MaxPlayers!=1:
            return
        elif phase=='prelogin' and world.Game.NumPlayers==0:
            self.admission+=1
            self.prelogin_at=time.monotonic()
            self.transfer_seen.clear()
        self.log(guest_boundary=phase,observed_events=self.guest_counts,
                 server_checks=self.guest_checks,players=int(world.Game.NumPlayers),
                 **iw_start_pair(world),**self.listen_summary(world))

    def before_logout(self,world,engine):
        # A timer can miss the end of the session. Read replicated fields only
        # while the player is still present, without calling into the controller.
        if not self.guest:return
        pri=iw_remote_pri(world,engine,self.listen)
        if pri is None:return
        self.log(before_logout=dict(loaded=iw_scalar(iw_get(pri,'bSaveGameLoaded')),
                                    saving=iw_scalar(iw_get(pri,'bIsSaving')),
                                    pri_level=iw_scalar(iw_get(pri,'ExpLevel'))),
                 observed_events=self.guest_counts,server_checks=self.guest_checks,
                 **self.listen_summary(world))

    def character_tick(self,world,engine):
        if (not self.guest or self.character_samples>=70
                or world.Game.NumPlayers!=(2 if self.listen else 1)):return
        now=time.monotonic()
        if now<self.character_deadline:return
        self.character_deadline=now+(2 if self.character_samples<15 else 15)
        self.character_samples+=1
        try:
            row=iw_character(world,engine,self.listen)
            if row is not None:
                summary=self.listen_summary(world)
                status=(row,dict(self.guest_counts),summary.get('listen_world'))
                if self.character_last!=status or self.character_samples in (5,10,15,17,21,25):
                    self.log(character=row,observed_events=status[1],**summary)
                    self.character_last=status
        except Exception as exc:
            self.log(character_error=type(exc).__name__)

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
                    or name in ('StartGameState','UpdateStartGameState','ClientsShouldSeeLobby',
                                'ClientPublishCachedSaveGameToPRI','PlayerOpenedCharacterSelect',
                                'PlayerSelectedCharacter','PlayerReceivedPawn','BeginStartGame','EndStartGame')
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
            if name in ('UpdateStartGameState','ClientPublishCachedSaveGameToPRI','ClientsShouldSeeLobby'):
                self.log(start_method=path,params=iw_params(fn),
                         flags=iw_get(fn,'FunctionFlags') if type(iw_get(fn,'FunctionFlags')) is int else None)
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
        committed=pkg=='loader' and iw_interlude(world)
        gri=iw_get(world,'GRI')
        tracker=iw_get(gri,'MissionTracker')
        if tracker is not None and pkg in ('menumap','glacial_p','interlude_p') and pkg not in self.checked and world.TimeSeconds>1.5:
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
        if tracker is not None and (committed or pkg in ('glacial_p','interlude_p')) and world.TimeSeconds>2 and not len(engine.GamePlayers):
            live=dict(active_mission=iw_call(tracker,'GetActiveMission') is not None,
                      playback=iw_scalar(iw_call(gri,'GetCurrPlaythrough')),
                      has_compatibility=iw_scalar(iw_call(engine.DLCManager,'HasCompatibilityData')),
                      needs_pack=iw_scalar(iw_call(engine.DLCManager,'NeedsCompatibilityPack')))
            for field in ('MissionData','MissionList','Missions','ActiveMissions','MissionStates','MissionStatusData','WorldMissionData'):
                try:live[field]=len(getattr(tracker,field))
                except Exception:pass
        row=dict(world=pkg if pkg in ('menumap','glacial_p','interlude_p','loader') else 'other',
                 level='interlude_p' if committed else None,
                 live=live,
                 tracker=iw_get(iw_get(world,'GRI'),'MissionTracker') is not None,
                 net=int(world.NetMode),players=int(world.Game.NumPlayers),
                 campaign=values,**iw_start_pair(world),**self.bits())
        if row!=self.prev:
            self.prev=row
            self.log(**row)
