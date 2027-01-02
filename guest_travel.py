"""Two base-game terminals in a one-guest, private, complete campaign trial."""
import json
import os
import re
import time

if 'lt_package' not in globals():
    from discovery import flags,lan_campaign_readback
    from loader_trial import lt_air_layers,lt_package,lt_stations,lt_empty
    from play_probe import gp_timer
    from init_watch import (iw_get,iw_route,iw_func,iw_params,iw_call,iw_start_pair,
                            iw_remote_pri,iw_character,iw_scalar)

GT_MAPS=('Interlude_P','SanctuaryAir_P','Interlude_P')
GT_STATIONS=('sanctuary','interlude')
GT_REJOIN_WAIT=10
GT_FIRST_MAP_WAIT=40
GT_SOURCE_WAIT=6
GT_EXTRA_EXIT=('NotifyClosedSaveGameChannel','NotifyReceivedSaveGameChannel',
               'ClientDisconnect','ClientConnectionLost','ServerLeaveGame','ClientTravelFailed')


def gt_rpc_target(value):
    """UE3 declaration only. A server may also call a server RPC locally."""
    if type(value) is not int:return 'unknown'
    if not value & 0x40:return 'local'
    return {0x00200000:'server',0x01000000:'client'}.get(value & 0x01200000,'unknown')


GT_TRANSFER=('ServerItemSaveGameDataCompleted','ServerSetSaveGameData','ApplyPlayerSaveGameData',
             'ApplyInventorySaveGameData','ApplyWeaponSaveGameData')
GT_PUBLISHED=('ClientPublishCachedSaveGameToPRI','ServerUpdatePRIWithSaveGame','ClientApplySaveGame')
GT_PARTIAL=GT_TRANSFER+('ServerSetItemSaveGameData','ServerSetWeaponSaveGameData',
                        'ServerSetInventorySlotSaveGameData','ServerSkillSaveGameDataCompleted',
                        'ApplyMissionSaveGameData','FinishSaveGameLoad','NotifyReceivedSaveGameChannel',
                        'CheckSentFullSaveGame','DoReceivedSaveGameValuesMatchExpected',
                        'AttemptReplicateSaveGame','SaveGame','SavePlayerSaveGameData')
GT_GUARDS={
    'ServerTeleportPlayerToStation':('StationDefinition',),
    'InitiateTravel':('InstigatingPlayer','StationDefinitionName','Behavior','EventInterface','StationDefinition'),
    'TravelToFastTravelStation':('StationDefinitionName',),
    'TravelToStation':('DestTravelStation','bForceLevelLoad'),
    'TravelToRealDestinationLevel':(),
    'DoTravelTheWorld':(),
}


def gt_ready(data):
    # A player may be unarmed while using the terminal. The test character
    # always has a shield and an inventory. Check the weapon again on arrival.
    return (bool(data) and all(data.get(k) is True for k in ('owner','possessed','loaded',
            'inventory_manager','inventory_head','shield_capacity_positive'))
            and data.get('saving') is False and data.get('mode')==2
            and all(data.get(k)==50 for k in ('pri_level','save_level','level')))


def gt_station(sdk,gri,key):
    if key not in GT_STATIONS or key not in {str(n).casefold() for n in gri.FastTravelLocations}:
        return None
    values=[x for x in sdk.find_all('WillowGame.FastTravelStationDefinition')
            if str(x.Name).casefold()==key and str(x.Class.Name)=='FastTravelStationDefinition']
    if len(values)!=1:return None
    obj=values[0]
    # BL2 also uses a nested group within the base package. The leaf is
    # unique across all loaded definitions and is registered in this GRI.
    path=iw_route(obj).casefold()
    if (path=='gd_fasttravelstations.'+key+'.'+key and obj.bSendOnly is False
            and gri.IsStationInList(obj) is True):
        return obj


def gt_match(method,obj,args,pc,station):
    if station is None:return False
    if method=='ServerTeleportPlayerToStation':
        return obj==pc and iw_get(args,'StationDefinition')==station
    if method!='InitiateTravel' or obj!=pc.WorldInfo.Game or iw_get(args,'InstigatingPlayer')!=pc:
        return False
    definition=iw_get(args,'StationDefinition')
    name=str(iw_get(args,'StationDefinitionName')).casefold()
    if definition is not None and definition!=station:return False
    if name in ('none',''):return definition==station
    return name in (str(station.Name).casefold(),iw_route(station).casefold())


def gt_layers(world,package):
    """Only the six gameplay layers of the destination. Leave physics alone."""
    if package=='sanctuaryair_p':return lt_air_layers(world)
    if package!='interlude_p' or len(world.StreamingLevels)!=7:
        raise ValueError('Unexpected return world')
    names={'interlude_'+n for n in ('audio','combat','dynamic','skybox','light','fx')}
    layers=[]
    for level in world.StreamingLevels:
        if level is None:continue
        key=str(level.PackageName).casefold()
        if key not in names:continue
        if level.bIsRequestingUnloadAndRemoval is not False:
            raise ValueError('Unloading return layer')
        names.remove(key)
        layers.append(level)
    if names:raise ValueError('Incomplete return world')
    return layers


class GuestTravel:
    """Hold only simple values across each world boundary."""
    def __init__(self,path,loader,*,protect=True,reconnect=False,cleanup=False,keep_lan=False,
                 round_trip=False,lan_ip=False,source_cleanup=False,purge_window=False,native_rejoin=False,
                 recover_dust=False):
        if not loader.complete or not loader.stations or len(loader.stations)!=73:
            raise ValueError('Travel requires a completed world')
        self.path=path
        self.loader=loader
        self.reconnect=reconnect
        if cleanup and not reconnect:raise ValueError('Cleanup requires a separate connection')
        self.cleanup=cleanup
        if keep_lan and not (loader.route and reconnect):raise ValueError('Only for the empty reconnect trial')
        self.keep_lan=keep_lan
        if round_trip and not (reconnect and cleanup and (not loader.route or keep_lan)):
            raise ValueError('Round trip requires cleanup and an active LAN session')
        self.round_trip=round_trip
        if lan_ip and not round_trip:raise ValueError('IP driver comparison requires a round trip')
        self.lan_ip=lan_ip
        if source_cleanup and (not round_trip or lan_ip):
            raise ValueError('Departure cleanup requires the standard round-trip driver')
        self.source_cleanup=source_cleanup
        if purge_window and (not round_trip or lan_ip or source_cleanup):
            raise ValueError('Purge window requires a standard round trip')
        self.purge_window=purge_window
        if native_rejoin and (not round_trip or loader.route or lan_ip or source_cleanup or purge_window):
            raise ValueError('Native rejoin requires the standard one-guest round trip')
        self.native_rejoin=native_rejoin
        if type(recover_dust) is not bool or (recover_dust and native_rejoin is not True):
            raise ValueError('Dust recovery requires a native one-guest rejoin')
        self.recover_dust=recover_dust
        # The private VPS relay supports a single new search per failed leg.
        # Keep the older, final-map-only recovery unchanged by default.
        self.lab_resume=recover_dust and os.environ.get('BL2_LAB_RESUME')=='1'
        self.selection_recovery=self.lab_resume and os.environ.get('BL2_SELECTION_RECOVERY')=='1'
        self.delay_reopen=self.selection_recovery and os.environ.get('BL2_DELAY_REOPEN')=='1'
        self.early_return=self.delay_reopen and os.environ.get('BL2_EARLY_RETURN')=='1'
        self.reload_legs=set()
        self.reloading=False
        self.manual_legs=set()
        self.recovery=None
        self.recovery_used=False
        self.saw_pawn=False
        self.purge_requested_at=None
        self.source_at=None
        self.ready_since=None
        self.shortened=False
        self.eligible_since=None
        self.return_ready=False
        self.cleanup_requested=False
        self.protect=protect and not reconnect
        self.seed=loader.seed
        self.sdk=self.seed.sdk
        self.phase='new'
        self.leg=1
        self.departed=False
        self.started_legs=0
        self.busy=False
        self.events=0
        self.last_state=None
        self.observed=set()
        self.last_health=-100
        self.stable=False

    def emit(self,event,**row):
        if self.events>=(700 if self.round_trip else 400):return
        self.events+=1
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(dict(wall=round(time.monotonic(),3),leg=self.leg,
                        event=event,**row),sort_keys=True)+'\n')

    def stop(self,reason):
        if self.phase=='failed':return
        self.phase='failed'
        self.emit('failed',reason=reason)

    def bind(self,world,engine):
        api=self.sdk.hooks
        paths={}
        for name in (*GT_GUARDS,'CheckMapChangeConditions','PostSeamlessTravel','HandleSeamlessTravelPlayer',
                     'ProcessClientTravel','ProcessServerTravel','ClientTravel'):
            on_pc=name in ('ServerTeleportPlayerToStation','ClientTravel')
            owner=self.sdk.find_class('WillowGame.WillowPlayerController').ClassDefaultObject if on_pc else world.Game
            fn=iw_func(owner,name)
            route=iw_route(fn)
            params=iw_params(fn)
            if not route or not route.endswith(':'+name):
                if name in GT_GUARDS:raise ValueError('Missing guard')
                continue
            if name in GT_GUARDS and params!=list(GT_GUARDS[name]):raise ValueError('Unexpected guard')
            schema=[(str(p.Name),str(p.Class.Name),iw_route(iw_get(p,'PropertyClass')))
                    for p in fn._properties() if int(p.PropertyFlags)&128]
            self.emit('binding',path=route,schema=schema)
            identity='bl2_guest_travel.'+name
            api.add_hook(route,api.Type.PRE,identity,self.callback(name))
            if api.has_hook(route,api.Type.PRE,identity) is not True:raise RuntimeError('Registration failed')
            paths[name]=route
        self.observe_transition(world,api)
        if not lt_empty(world,engine,self.seed,'interlude_p'):return self.stop('not_empty')
        for key in GT_STATIONS:
            obj=gt_station(self.sdk,world.GRI,key)
            self.emit('station',key=key,ok=obj is not None,definition=iw_route(obj))
            if obj is None:return self.stop('station')
        if self.lan_ip and not self.network_counts(world,'initial'):return self.stop('driver_mismatch')
        if self.purge_window and iw_get(engine,'TimeBetweenPurgingPendingKillObjects')!=180:
            return self.stop('purge_interval')
        self.phase='dry' if self.loader.route else 'waiting'
        self.emit('registered',guards=sum(k in paths for k in GT_GUARDS),
                  seamless=iw_scalar(iw_get(world.Game,'bUseSeamlessTravel')),
                  world='interlude_p',empty=self.loader.route,protected=self.protect,reconnect=self.reconnect,
                  round_trip=self.round_trip,lan_ip=self.lan_ip,source_cleanup=self.source_cleanup,
                  purge_window=self.purge_window,native_rejoin=self.native_rejoin and not self.lab_resume,
                  recover_dust=self.recover_dust,
                  **({'early_return':True} if self.early_return else {}),
                  **({'lab_resume':True,'selection_recovery':self.selection_recovery} if self.lab_resume else {}))

    def observe_transition(self,world,api):
        # Record phase and dispatch only. Never read a URL, actor list, save
        # payload, network address, identifier or player-supplied string.
        pc=self.sdk.find_class('WillowGame.WillowPlayerController').ClassDefaultObject
        if self.reconnect:
            for scope,owner,names in (('game',world.Game,('EndGame','RestartGame','ReturnToMainMenu',
                          'NotifyLogout','Logout','Kick','KickPlayer','EndOnlineGame','GameEnding')),
                          ('controller',pc,('ClientWasKicked','ClientReturnToMainMenu','ServerDisconnect',
                          'ClientEndOnlineGame','ClientGameEnded','ClientCleanupOnlineSubsystem',
                          'ServerQuitToMainMenu','PawnLeavingGame','Destroyed')+GT_EXTRA_EXIT)):
                for name in names:
                    self.observe_exit(api,scope,owner,name)
        for owner,names in ((world.Game,('GetSeamlessTravelActorList','HandleSeamlessTravelPlayer',
                            'PostSeamlessTravel','ProcessClientTravel','ProcessServerTravel',
                            'SetSeamlessTravelViewTarget','GenericPlayerInitialization','RestartPlayer')),
                            (pc,('GetSeamlessTravelActorList','ServerNotifyLoadedWorld','NotifyLoadedWorld',
                            'ClientTravel','PawnLeavingGame','SeamlessTravelFrom','SeamlessTravelTo','UnPossess',
                            'NotifyLoadedVisibleLevels','ClientSetHUD','ClientRestart','ServerUpdateLevelVisibility'))):
            for name in names:
                try:
                    path=iw_route(iw_func(owner,name))
                    if not path or not path.endswith(':'+name):continue
                    for phase,kind in [('before',api.Type.PRE),('after',api.Type.POST_UNCONDITIONAL)]:
                        api.add_hook(path,kind,'bl2_transition.'+phase+'.'+path,self.phase_hook(path,phase))
                except Exception:continue

    def observe_exit(self,api,scope,owner,name):
        # Optional observations must never stop travel. Only static engine
        # declarations can enter the log, never a dynamic instance path.
        info=dict(scope=scope,method=name,phase='pre',path=None,flags=None,
                  declared_rpc='unknown',has_hook=False,status='lookup_failed')
        try:
            fn=iw_func(owner,name)
            path=iw_route(fn)
            if fn is not None and re.fullmatch(
                    r'(?:Engine|WillowGame|GearboxFramework)\.(?:Willow|Gearbox)?'
                    r'(?:Actor|Controller|PlayerController|GameInfo|CoopGameInfo):'+re.escape(name),path):
                bits=iw_get(fn,'FunctionFlags')
                if type(bits) is not int or not -(1<<31)<=bits<1<<32:bits=None
                identity='bl2_transition.exit.'+path
                info.update(path=path,flags=bits,declared_rpc=gt_rpc_target(bits),status='add_failed')
                api.add_hook(path,api.Type.PRE,identity,self.exit_hook(name,info))
                info.update(status='check_failed',has_hook=None)
                ok=api.has_hook(path,api.Type.PRE,identity) is True
                info.update(has_hook=ok,status='verified' if ok else 'unconfirmed')
            else:
                info['status']='unavailable' if not path else 'unexpected_path'
        except Exception:pass
        try:self.emit('closure_binding',**info)
        except Exception:pass

    def exit_hook(self,name,info):
        def watch(obj,args,ret,func):
            # Observe only. In particular do not inspect RPC or return values.
            try:
                stamp=time.monotonic()
                w=obj.WorldInfo
                package=lt_package(w)
                if package not in ('interlude_p','sanctuaryair_p'):return
                admission=iw_get(iw_get(self.seed,'watch'),'admission')
                if type(admission) is not int or not 0<=admission<=5:admission=None
                original=self.departed and package==GT_MAPS[self.leg].lower() and name not in GT_EXTRA_EXIT
                if not original:
                    key=('closure',admission,self.leg,package,name)
                    if key in self.observed:return
                    self.observed.add(key)
                self.emit('leaving' if original else 'closure_call',world=package,
                          hook_wall=round(stamp,6),admission=admission,seconds=round(w.TimeSeconds,3),
                          returning=iw_scalar(iw_get(obj,'bReturningToMenu')),**info)
            except Exception:pass
        return watch

    def phase_hook(self,path,phase):
        def mark(obj,args,ret,func):
            if not self.departed and not self.loader.route:return
            try:
                pkg=iw_route(obj.WorldInfo).partition('.')[0].lower()
                if pkg not in ('exampleentry','loader','sanctuaryair_p','interlude_p'):pkg='other'
                entry=iw_scalar(iw_get(args,'bToEntry'))
                key=(self.leg,phase,pkg,path,entry)
                if key in self.observed:return
                self.observed.add(key)
                self.emit('handoff',world=pkg,path=path,phase=phase,entry=entry,
                    absolute=iw_scalar(iw_get(args,'bAbsolute')),travel_type=iw_scalar(iw_get(args,'TravelType')))
            except Exception:pass
        return mark

    def change_map(self,world,destination):
        if destination not in GT_MAPS:raise ValueError('Unlisted map')
        if self.reconnect:
            if (self.leg not in (1,2) or (self.leg==2 and not (self.round_trip and self.return_ready))
                    or destination!=GT_MAPS[self.leg] or lt_package(world)!=GT_MAPS[self.leg-1].lower()
                    or world.Game.bUseSeamlessTravel is not True):
                return self.stop('invalid_restart')
            world.Game.bUseSeamlessTravel=False
            if world.Game.bUseSeamlessTravel is not False:return self.stop('restart_unavailable')
        world.ServerTravel(destination+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)

    def callback(self,name):
        def before(obj,args,ret,func):
            if name in GT_GUARDS:
                # A guard must still suppress the unsafe call on parse, log or SDK failure.
                try:
                    if not self.loader.route:
                        if self.protect:self.emit('blocked',method=name,phase='protected')
                        else:self.request(name,obj,args)
                except Exception as exc:
                    try:self.stop(type(exc).__name__)
                    except Exception:pass
                return self.sdk.hooks.Block
            try:
                world=obj.WorldInfo
                key=(self.leg,lt_package(world),name)
                if key not in self.observed:
                    self.observed.add(key)
                    self.emit('seen',method=name,world=key[1],seamless=iw_scalar(iw_get(args,'bSeamless')))
            except Exception:pass
        return before

    def poll(self,world,engine,event):
        if self.busy or self.phase=='failed':return
        if self.reloading and event.endswith((':PreLogin',':PostLogin',':Logout')):
            return self.stop('login_during_reload')
        if self.recovery is not None:
            self.recovery_event(world,engine,event)
            if self.phase=='failed':return
        if not event.endswith(':Timer'):return
        self.busy=True
        try:
            if self.phase=='dry':
                if self.keep_lan and self.loader.phase=='mapped' and self.seed.verified:
                    if not lt_empty(world,engine,self.seed,'interlude_p'):return self.stop('lan_not_empty')
                    LAN.observe(world,engine)
                return
            if self.phase=='done':
                if self.reconnect and not self.stable:self.health(world,engine)
                return
            if self.phase=='new':
                if (lt_package(world)=='interlude_p' and self.loader.phase in ('mapped','retained')
                        and not self.loader.failed):self.bind(world,engine)
            elif not self.protect and self.loader.phase=='retained' and not self.loader.failed:
                self.tick(world,engine)
        finally:self.busy=False

    def lan_verified(self,world,stage):
        # Inspect the game's original session, without recreating it on arrival.
        recovery=(self.recover_dust and (self.recovery=='empty' or self.reloading) and (self.leg==2 or self.lab_resume)
                  and stage=='recovery' and lt_package(world)==GT_MAPS[self.leg].lower())
        if not (((self.keep_lan and self.loader.route) or recovery)
                and self.reconnect and world.Game.NumPlayers==0):return False
        info=iw_get(world.Game,'GameInterface') or world.Game.OnlineSub.GameInterface
        if info is None:return False
        key=str(world.Game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName)
        settings=info.GetGameSettings(key if key in ('Game','GameSession') else 'Game')
        ok=(settings is not None and str(settings.Class.Name)=='WillowOnlineGameSettings'
            and flags(settings)==dict(bIsLanMatch=1,bIsDedicated=1,bShouldAdvertise=1,bAllowJoinInProgress=1,
                      NumPublicConnections=1,NumPrivateConnections=0,NumOpenPublicConnections=1)
            and int(info.LanAnnouncePort)==14001 and int(info.LanBeaconState)==1
            and lan_campaign_readback(settings,LAN.campaign_level)['verified'] is True)
        if not recovery:
            self.emit('lan_check',world=lt_package(world),stage=stage,verified=ok,seconds=round(world.TimeSeconds,3))
        return ok

    def health(self,world,engine):
        package=GT_MAPS[self.leg].lower()
        if lt_package(world)!=package:return
        now=time.monotonic()
        if now-self.last_health<2:return
        self.last_health=now
        seconds=round(world.TimeSeconds,3)
        game=world.Game
        info=iw_get(game,'GameInterface') or iw_get(iw_get(game,'OnlineSub'),'GameInterface')
        settings=None
        if info is not None:
            try:
                key=str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName)
                if key not in ('Game','GameSession'):key='Game'
                settings=info.GetGameSettings(key)
            except Exception:pass
        row=dict(world=package,seconds=seconds,local=len(engine.GamePlayers),players=game.NumPlayers)
        self.emit('monitor',**row,lan=iw_scalar(iw_get(settings,'bIsLanMatch')),
                  purge_age=iw_scalar(iw_get(engine,'TimeSinceLastPendingKillPurge')),
                  session=settings is not None,ended=iw_scalar(iw_get(world,'bGameEnded')),
                  waiting=iw_scalar(iw_get(game,'bWaitingToStartMatch')),**iw_start_pair(world))
        if self.purge_window and self.leg==2:
            if (self.purge_requested_at is None or iw_get(engine,'TimeBetweenPurgingPendingKillObjects')!=180):
                return self.stop('purge_interval')
            # Keep sampling past one full configured period on the return.
            if min(now-self.purge_requested_at[0],world.TimeSeconds-self.purge_requested_at[1])<190:return
        if self.loader.route:
            if seconds<80:return
            if (not self.world_ok(world,engine) or not lt_empty(world,engine,self.seed,package)
                    or iw_start_pair(world)!=dict(game_state=2,gri_state=2) or not self.verify(world)
                    or not self.layers_live(world,package)):
                return self.stop('empty_session_lost')
            if self.keep_lan and not self.lan_verified(world,'retained'):return self.stop('lan_lost')
            self.stable=True
            self.emit('empty_stable',**row,stations=73,missions=287,verified=True)
            return self.enable_return(world,package)
        if now-self.settled_at<76 or seconds-self.settled_seconds<76 or game.NumPlayers!=1:return
        pc=self.guest(world,engine)
        if pc is None or pc.Pawn.Weapon is None or not self.verify(world) or not self.layers_live(world,package):return
        self.stable=True
        if self.lab_resume:self.recovery=None
        self.emit('stable',**row,stations=73,missions=287,verified=True,level=50,equipped=True)
        self.enable_return(world,package)

    def layers_live(self,world,package):
        layers=gt_layers(world,package)
        return all(x.bIsVisible is True and (not self.round_trip or
                   (x.bShouldBeVisible is True and x.LoadedLevel is not None)) for x in layers)

    def enable_return(self,world,package):
        # A second trip is permitted only after the first stability window.
        if not self.round_trip or self.leg!=1:return
        if (self.phase!='done' or not self.stable or self.return_ready or not self.cleanup_requested
                or package!='sanctuaryair_p' or gt_station(self.sdk,world.GRI,'interlude') is None):
            return self.stop('unsafe_return')
        self.return_ready=True
        self.leg=2
        self.stable=False
        if self.loader.route:
            if not self.lan_verified(world,'departure'):return self.stop('lan_not_ready')
            self.depart(world,package)
        else:
            self.phase='armed'
            self.emit('armed',world=package)

    def world_ok(self,world,engine):
        gri=world.GRI
        if (world.NetMode!=1 or len(engine.GamePlayers) or world.Game.MaxPlayers!=1
                or world.Game.NumPlayers not in (0,1) or not gri or len(gri.PRIArray)>1
                or str(world.Game.Class.Name)!='WillowCoopGameInfo' or world.Game.GameReplicationInfo!=gri
                or gri.OverpowerLevelModifier!=0 or world.bStartup or not world.bBegunPlay
                or world.CommittedPersistentLevel is not None or len(world.PreparingLevelNames)
                or world.IsPreparingMapChange() or iw_call(world,'IsInSeamlessTravel') is not False
                or world.Game.bUseSeamlessTravel is not True):return False
        tracker=gri.MissionTracker
        dlc=engine.DLCManager
        return (tracker is not None and tracker.WorldInfo==world and not tracker.bDeleteMe
                and len(tracker.MissionList)==287 and len(dlc.InstalledContent)==36
                and not len(dlc.RejectedContent) and not dlc.bDlcEnumOutstanding
                and len(engine.DLCEnumerator.NamedDLCCompatibilityBundles)==21
                and dlc.HasCompatibilityData() and not dlc.NeedsCompatibilityPack())

    def guest(self,world,engine):
        if (not self.world_ok(world,engine) or not self.seed.verified
                or not world.GRI.MissionTracker.bDataValidated or int(world.GRI.GetCurrPlaythrough())!=2
                or iw_start_pair(world)!=dict(game_state=4,gri_state=4)
                or not gt_ready(iw_character(world,engine))):return None
        pri=iw_remote_pri(world,engine)
        pc=pri.Owner
        if str(pc.Pawn.Class.Name)!='WillowPlayerPawn':return None
        if not getattr(self,'checked_fields',False):
            unavailable=object()
            missing=[name for obj,fields in (
                (pc,('bReturningToMenu','bTeleporterRestricted','bUsingVehicleSpawnStation','TradeManager')),
                (pri,('InjuredState','InjuredDeadState')),(pc.Pawn,('InjuredState','GetHealth')),
                (world.GRI,('ActiveDuels','PotentialDuels')))
                for name in fields if iw_get(obj,name,unavailable) is unavailable]
            if missing:
                self.emit('missing',fields=missing)
                return self.stop('player_schema')
            self.checked_fields=True
        pending=[name for name,active in (
            ('leaving',pc.bReturningToMenu),('injured',pri.InjuredState or pri.InjuredDeadState
                         or pc.Pawn.InjuredState or not pc.Pawn.GetHealth()>0),
            ('restricted',pc.bTeleporterRestricted),('vehicle',pc.bUsingVehicleSpawnStation),
            ('trading',pc.TradeManager is not None),('duel',any(world.GRI.ActiveDuels) or any(world.GRI.PotentialDuels)),
            ('other',any(iw_get(world.Game,k,0) for k in ('NumTravellingPlayers','NumPendingPlayers','NumSpectators','NumBots')))
            ) if active]
        if pending:
            if pending!=getattr(self,'pending',None):self.emit('unavailable',checks=pending)
            self.pending=pending
            return None
        return pc

    def request(self,name,obj,args):
        if self.phase not in ('armed','waiting') or self.busy or name not in (
                'ServerTeleportPlayerToStation','InitiateTravel'):
            self.emit('blocked',method=name,phase=self.phase)
            return
        world=obj.WorldInfo
        package=lt_package(world)
        if package!=GT_MAPS[self.leg-1].lower():return
        key=GT_STATIONS[self.leg-1]
        station=gt_station(self.sdk,world.GRI,key)
        pri=world.GRI.PRIArray
        pc=pri[0].Owner if len(pri)==1 else None
        matched=pc is not None and gt_match(name,obj,args,pc,station)
        self.emit('request',method=name,matched=matched,phase=self.phase,world=package,
                  owner=pc is not None and (obj==pc or iw_get(args,'InstigatingPlayer')==pc),
                  definition=station is not None and iw_get(args,'StationDefinition')==station)
        if self.phase!='armed' or not matched:return
        engine=self.sdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
        if self.guest(world,engine)!=pc:
            self.emit('blocked',method=name,phase='busy_player')
            return
        self.phase='queued'
        self.since=time.monotonic()
        self.emit('queued',world=package,station=key)

    def verify(self,world):
        self.seed.stage='travel_check'
        self.seed.snapshot(world.GRI,world.GRI.MissionTracker)
        return self.seed.verified and lt_stations(world.GRI,self.loader.stations,
                    lambda **kw:None,False,self.sdk,True)

    def tick(self,world,engine):
        package=lt_package(world)
        if self.recovery=='empty':
            return self.recovery_empty(world,engine)
        if self.phase=='preparing_departure':
            return self.finish_preparation(world,engine,package)
        if self.phase in ('travelling','settling','reopening','rejoining'):
            limit=44 if self.reconnect and self.phase!='rejoining' else (265 if self.native_rejoin else 130)
            if self.recovery_used and self.phase=='rejoining':limit=300 if self.lab_resume else 265
            if time.monotonic()-self.since>limit:
                return self.stop('arrival_timeout')
            if self.reloading:
                # The outgoing and incoming package names are identical. Do
                # not touch the previous map while ServerTravel is pending.
                if package!=GT_MAPS[self.leg].lower() or len(engine.GamePlayers) or world.Game.NumPlayers:
                    return self.stop('reload_world')
                delta=self.recovery_counts()
                if self.seed.watch.admission!=self.reload_admission or delta is None or any(delta.values()):
                    return self.stop('reload_activity')
                if not self.fresh:
                    if not 0<=world.TimeSeconds<self.old_time:return
                    if not self.world_ok(world,engine):return
                    if not lt_empty(world,engine,self.seed,package) or iw_start_pair(world)!=dict(game_state=0,gri_state=0):
                        return self.stop('reload_not_fresh')
                    self.fresh=True
                    self.emit('selection_fresh',world=package,seconds=round(world.TimeSeconds,3),**iw_start_pair(world))
            if package==GT_MAPS[self.leg].lower():self.arrive(world,engine,package)
            return
        if package!=GT_MAPS[self.leg-1].lower() or self.phase=='armed':return
        if self.phase=='waiting' and not world.Game.NumPlayers:
            self.ready_since=None
            return
        pc=self.guest(world,engine)
        if pc is None:
            self.ready_since=None
            self.describe(world,engine)
            if self.phase=='queued' and time.monotonic()-self.since>8:self.stop('unsafe_player')
            return
        if self.phase=='waiting':
            if self.round_trip:
                # Let the first spawn settle. Never queue a terminal request
                # made during this window, even if the player later qualifies.
                if pc.Pawn.Weapon is None:
                    self.ready_since=None
                    return
                now=time.monotonic()
                if self.ready_since is None:
                    self.ready_since=(now,world.TimeSeconds)
                    self.emit('first_equipped',world=package,seconds=round(world.TimeSeconds,3))
                    return
                elapsed=now-self.ready_since[0]
                simulated=world.TimeSeconds-self.ready_since[1]
                if min(elapsed,simulated)<GT_FIRST_MAP_WAIT:return
                self.emit('first_wait',world=package,waited=round(elapsed,3),simulated=round(simulated,3))
            if not self.verify(world):return self.stop('initial_campaign')
            self.phase='armed'
            self.emit('armed',world=package)
        elif self.phase=='queued':
            if (time.monotonic()-self.since>8 or not self.verify(world)
                    or gt_station(self.sdk,world.GRI,GT_STATIONS[self.leg-1]) is None):
                return self.stop('departure_check')
            self.depart(world,package)

    def cleanup_available(self,world,engine=None):
        fn=iw_func(world,'ForceGarbageCollection')
        fields=[(str(p.Name),str(p.Class.Name)) for p in fn._properties() if int(p.PropertyFlags)&128] if fn else []
        if engine is not None:
            self.emit('cleanup_schema',path=iw_route(fn),fields=fields,
                      interval=iw_scalar(iw_get(engine,'TimeBetweenPurgingPendingKillObjects')))
        return (iw_route(fn)=='Engine.WorldInfo:ForceGarbageCollection'
                and fields==[('bFullPurge','BoolProperty')])

    def finish_preparation(self,world,engine,package):
        # Never retain a controller, station or other engine object through a collection.
        if (not self.source_cleanup or self.source_at is None or self.source_at[0]!=self.leg
                or package!=GT_MAPS[self.leg-1].lower() or len(engine.GamePlayers)
                or world.Game.NumPlayers!=int(not self.loader.route)):
            return self.stop('source_changed')
        elapsed=time.monotonic()-self.source_at[1]
        simulated=world.TimeSeconds-self.source_at[2]
        if min(elapsed,simulated)<0 or max(elapsed,simulated)>12:return self.stop('source_timeout')
        if min(elapsed,simulated)<GT_SOURCE_WAIT:return
        if self.loader.route:
            if not lt_empty(world,engine,self.seed,package):return self.stop('source_not_empty')
        elif self.guest(world,engine) is None:return self.stop('source_guest')
        if (not self.verify(world) or gt_station(self.sdk,world.GRI,GT_STATIONS[self.leg-1]) is None
                or world.Game.bUseSeamlessTravel is not True):
            return self.stop('source_check')
        self.emit('source_checked',world=package,seconds=round(world.TimeSeconds,3),verified=True,
                  waited=round(elapsed,3),simulated=round(simulated,3),players=world.Game.NumPlayers,local=0)
        self.source_at=None
        self.commit_departure(world,package)

    def depart(self,world,package):
        if self.protect:return self.stop('protected')
        if self.round_trip and (self.leg not in (1,2) or self.leg!=self.started_legs+1
                or package!=GT_MAPS[self.leg-1].lower()
                or (self.leg==2 and not self.return_ready)):
            return self.stop('invalid_leg')
        if self.source_cleanup:
            if (self.source_at is not None or world.Game.NumPlayers!=int(not self.loader.route)
                    or self.phase!=('queued' if not self.loader.route else 'dry' if self.leg==1 else 'done')
                    or not self.cleanup_available(world)):
                return self.stop('source_precondition')
            self.phase='preparing_departure'
            self.source_at=(self.leg,time.monotonic(),world.TimeSeconds)
            world.ForceGarbageCollection(True)
            self.emit('source_cleanup',world=package,seconds=round(world.TimeSeconds,3),
                      players=world.Game.NumPlayers,local=0)
            return
        self.commit_departure(world,package)

    def commit_departure(self,world,package):
        probe=globals().get('PLAY_PROBE')
        if probe is not None:
            if probe.ended or probe.frames or probe.origin.stack:return self.stop('active_probe')
            probe.ended=True
            if self.round_trip:
                probe.previous={}
                if probe.throws is not None:
                    probe.throws.frames.clear()
                    probe.throws.radii.clear()
                    probe.throws.window_left=probe.throws.window_end=0
        if globals().get('MISSION_TRACK') is not None:MISSION_TRACK.ended=True
        if globals().get('LAN') is not None:LAN.requested=None
        self.departed=True
        self.started_legs+=1
        self.purge_requested_at=None
        self.since=time.monotonic()
        self.phase='travelling'
        self.cleanup_requested=False
        self.shortened=False
        self.eligible_since=None
        self.prior_counts={}
        self.pending=None
        self.last_health=-100
        self.stable=False
        self.checked_fields=False
        self.layers_requested=False
        self.first=None
        self.last_state=None
        destination=GT_MAPS[self.leg]
        self.emit('departure',world=package,destination=destination)
        self.change_map(world,destination)

    def network_counts(self,world,stage):
        # Never retain an object from either map or log an address / player name.
        if not self.round_trip:return True
        counts={}
        for name in ('Engine.NetDriver','Engine.NetConnection','Engine.ActorChannel',
                     'IpDrv.TcpNetDriver','IpDrv.TcpipConnection',
                     'OnlineSubsystemSteamworks.IpNetDriverSteamworks',
                     'OnlineSubsystemSteamworks.IpNetConnectionSteamworks'):
            try:
                count=0
                for obj in self.sdk.find_all(name):
                    if not str(obj.Name).startswith('Default__'):count+=1
                    if count>=4096:break
                counts[name]=count
            except Exception:
                counts[name]=None
        self.emit('network_counts',stage=stage,world=lt_package(world),
                  seconds=round(world.TimeSeconds,3),counts=counts)
        return not self.lan_ip or (counts['IpDrv.TcpNetDriver']==1 and
                                   counts['OnlineSubsystemSteamworks.IpNetDriverSteamworks']==0)

    def prepare_empty(self,world,engine):
        package=GT_MAPS[self.leg].lower()
        if (not self.reconnect or not self.cleanup or self.cleanup_requested
                or self.phase!='reopening' or not lt_empty(world,engine,self.seed,package)
                or iw_start_pair(world)!=dict(game_state=2,gri_state=2)):
            return self.stop('unsafe_cleanup')
        if not self.cleanup_available(world,engine):
            return self.stop('cleanup_signature')
        if self.purge_window and iw_get(engine,'TimeBetweenPurgingPendingKillObjects')!=180:
            return self.stop('purge_interval')
        self.network_counts(world,'before_first')
        self.cleanup_requested=True
        world.ForceGarbageCollection(True)
        if self.purge_window:self.purge_requested_at=(time.monotonic(),world.TimeSeconds)
        self.emit('selection_cleanup' if self.reloading else 'cleanup_requested',world=package,seconds=round(world.TimeSeconds,3),
                  players=0,local=0,purge_age=iw_scalar(iw_get(engine,'TimeSinceLastPendingKillPurge')))

    def reopen(self,world,engine,package):
        if package!=GT_MAPS[self.leg].lower() or not lt_empty(world,engine,self.seed,package):
            return self.stop('not_empty')
        if self.phase=='reopening':
            # Keep the LAN closed for 12 additional seconds on automatic legs only.
            bound=16 if self.delay_reopen and not self.reloading else 4
            elapsed=time.monotonic()-self.restored
            if elapsed<bound:return
            if iw_start_pair(world)!=dict(game_state=2,gri_state=2) or not self.verify(world):
                return self.stop('selection_lost')
            if self.cleanup and not self.cleanup_requested:return self.stop('cleanup_missing')
            if not self.network_counts(world,'before_reopen'):return self.stop('driver_mismatch')
            if self.reloading:return self.check_reloaded(world,engine,package)
            if self.keep_lan and not self.lan_verified(world,'reopen'):return self.stop('lan_on_arrival')
            self.phase='rejoining'
            self.prior_counts=dict(self.seed.watch.guest_counts)
            if self.recover_dust and (self.leg==2 or self.lab_resume):
                if self.lab_resume:
                    self.saw_pawn=self.recovery_used=False
                if (self.recovery_used or self.recovery is not None or self.leg in self.manual_legs
                        or self.return_ready!=(self.leg==2) or self.started_legs!=self.leg
                        or self.seed.watch.admission!=self.leg+len(self.manual_legs)):
                    return self.stop('recovery_order')
                self.recovery='automatic_wait'
                self.recovery_clock=world.TimeSeconds
            self.emit('reopen',world=package,players=0,local=0,verified=True,stations=73,missions=287,
                      selection_wait=round(elapsed,3),
                      purge_age=iw_scalar(iw_get(engine,'TimeSinceLastPendingKillPurge')))
            if self.loader.route:self.phase='done'
            return
        fn=iw_func(world.Game,'UpdateStartGameState')
        if (iw_route(fn)!='WillowGame.WillowGameInfo:UpdateStartGameState'
                or iw_params(fn)!=[] or iw_get(fn,'FunctionFlags')!=0x20002):
            return self.stop('signature')
        for before in (0,1):
            if (iw_start_pair(world)!=dict(game_state=before,gri_state=before)
                    or not lt_empty(world,engine,self.seed,package)):
                return self.stop('initial_state')
            world.Game.UpdateStartGameState()
        self.phase='reopening'
        self.restored=time.monotonic()
        self.emit('selection_reset' if self.reloading else 'selection',**iw_start_pair(world))
        if self.cleanup:self.prepare_empty(world,engine)

    def recovery_counts(self):
        counts=self.seed.watch.guest_counts
        keys=GT_PUBLISHED+GT_PARTIAL
        if any(type(counts.get(k,0)) is not int or counts.get(k,0)<self.prior_counts.get(k,0)
               for k in keys):return None
        return {k:counts.get(k,0)-self.prior_counts.get(k,0) for k in keys}

    def recovery_event(self,world,engine,event):
        # sensor.py observes the outer PostLogin and both sides of Logout
        # even when ordinary timer samples are throttled. Keep no actor handles.
        monitoring=self.lab_resume and self.phase=='done' and not self.stable
        if (not self.recover_dust or (self.leg!=2 and not self.lab_resume)
                or (self.phase!='rejoining' and not monitoring)
                or lt_package(world)!=GT_MAPS[self.leg].lower() or not world.TimeSeconds>=self.recovery_clock
                or event.endswith(':InitGame') or world.NetMode!=1 or len(engine.GamePlayers)
                or world.Game.MaxPlayers!=1 or world.Game.NumPlayers not in (0,1)):
            return self.stop('recovery_world')
        self.recovery_clock=world.TimeSeconds
        expected=self.leg+1+len(self.manual_legs)
        stage='manual' if self.recovery_used else 'automatic'
        watch=self.seed.watch
        if event=='begin/Engine.GameInfo:PreLogin':
            delta=self.recovery_counts()
            if (self.recovery!=stage+'_wait' or watch.admission!=expected or world.Game.NumPlayers
                    or delta is None or any(delta.values())):
                return self.stop('recovery_prelogin')
            self.recovery=stage+'_login'
            return
        if event=='WillowGame.WillowCoopGameInfo:PostLogin':
            if (self.recovery!=stage+'_login' or watch.admission!=expected
                    or iw_remote_pri(world,engine) is None):
                return self.stop('recovery_postlogin')
            self.recovery=stage
            return
        if event=='begin/WillowGame.WillowCoopGameInfo:Logout':
            if (self.recovery!='automatic' or self.recovery_used or self.stable
                    or watch.admission!=expected or (not monitoring and time.monotonic()-self.since>265)
                    or (not self.lab_resume and (self.first is not None or self.saw_pawn))):
                return self.stop('recovery_unexpected_logout')
            pri=iw_remote_pri(world,engine)
            delta=self.recovery_counts()
            if (pri is None or pri.ExpLevel!=50
                    or pri.bIsSaving is not False or not pri.Owner or pri.Owner.WorldInfo!=world
                    or pri.Owner.PlayerReplicationInfo!=pri
                    or pri.Owner.bReturningToMenu is not False
                    or delta is None or not all(delta[k]>0 for k in GT_PUBLISHED)
                    or (not self.lab_resume and (pri.bSaveGameLoaded is not False
                        or pri.Owner.Pawn is not None or any(delta[k] for k in GT_PARTIAL)))):
                return self.stop('recovery_ineligible')
            self.recovery='logout'
            return
        if event=='WillowGame.WillowCoopGameInfo:Logout':
            if self.recovery!='logout' or watch.admission!=expected or world.Game.NumPlayers:
                return self.stop('recovery_logout')
            if self.lab_resume:
                # Discard both partial and settled observations. Snapshot the
                # counters after Logout; late save calls invalidate the retry.
                self.prior_counts=dict(watch.guest_counts)
                self.phase='rejoining'
                self.saw_pawn=False
                self.first=self.settled_at=self.settled_seconds=None
                self.last_health=-100
            self.recovery='empty'
            self.logout_at=time.monotonic()
            self.empty_at=None
            self.recovery_reason=None
            return
        if self.recovery=='automatic':
            pri=iw_remote_pri(world,engine)
            if event.endswith(':RestartPlayer') or (pri and pri.Owner and pri.Owner.Pawn is not None):
                self.saw_pawn=True

    def recovery_wait(self,world,reason):
        if reason!='second_readback':self.empty_at=None
        if self.recovery_reason!=reason:
            self.recovery_reason=reason
            self.emit('recovery_wait',world=GT_MAPS[self.leg].lower(),seconds=round(world.TimeSeconds,3),reason=reason)

    def recovery_empty(self,world,engine):
        # A player record and pending-kill controllers can outlive Logout.
        # Wait for normal engine cleanup, without issuing any game commands.
        now=time.monotonic()
        delta=self.recovery_counts()
        package=GT_MAPS[self.leg].lower()
        if (now-self.logout_at>80 or world.Game.NumPlayers
                or self.seed.watch.admission!=self.leg+1+len(self.manual_legs)
                or self.recovery_used or self.first is not None or self.saw_pawn
                or delta is None or any(delta[k] for k in GT_PARTIAL)
                or (self.lab_resume and any(delta.values()))):
            return self.stop('recovery_not_empty')
        if not self.world_ok(world,engine):return self.recovery_wait(world,'world')
        if not lt_empty(world,engine,self.seed,package):
            return self.recovery_wait(world,'empty_objects')
        if (iw_start_pair(world)!=dict(game_state=4,gri_state=4)
                or iw_get(world,'bGameEnded') is True or iw_get(world.Game,'bWaitingToStartMatch') is True):
            return self.recovery_wait(world,'start_state')
        if (not self.seed.verified or world.GRI.MissionTracker.bDataValidated is not True
                or int(world.GRI.GetCurrPlaythrough())!=2):
            return self.recovery_wait(world,'journal')
        if not self.layers_live(world,package):return self.recovery_wait(world,'layers')
        if not self.lan_verified(world,'recovery'):return self.recovery_wait(world,'lan')
        if self.empty_at is None:
            self.empty_at=(now,world.TimeSeconds)
            return self.recovery_wait(world,'second_readback')
        if min(now-self.empty_at[0],world.TimeSeconds-self.empty_at[1])<2:return
        if not self.verify(world):return self.stop('recovery_campaign')
        if self.selection_recovery:
            return self.reload_selection(world,package)
        self.allow_search(world,package)

    def reload_selection(self,world,package):
        # A completed match admits a blank pawn at 4/4. Use the same
        # ordinary map load as travel, strictly once per empty destination.
        if (self.leg in self.reload_legs or self.leg in self.manual_legs
                or not self.round_trip or self.protect or self.leg!=self.started_legs
                or not self.cleanup_requested or not self.reconnect or self.recovery!='empty'
                or self.return_ready!=(self.leg==2) or self.stable
                or package!=GT_MAPS[self.leg].lower() or world.TimeSeconds<=0):
            return self.stop('invalid_reload')
        self.reload_legs.add(self.leg)
        self.reloading=True
        self.reload_admission=self.seed.watch.admission
        self.old_time=world.TimeSeconds
        self.fresh=self.layers_requested=self.cleanup_requested=False
        self.last_state=self.eligible_since=self.pending=self.empty_at=None
        self.recovery=None
        self.phase='travelling'
        self.since=time.monotonic()
        self.shortened=self.checked_fields=False
        self.emit('selection_reload',world=package,seconds=round(world.TimeSeconds,3),players=0,local=0)
        world.Game.bUseSeamlessTravel=False
        if world.Game.bUseSeamlessTravel is not False:return self.stop('reload_unavailable')
        world.ServerTravel(GT_MAPS[self.leg]+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1',False,False)

    def check_reloaded(self,world,engine,package):
        if (not self.fresh or self.leg not in self.reload_legs or not self.cleanup_requested
                or not self.layers_live(world,package) or world.GRI.MissionTracker.bDataValidated is not True
                or int(world.GRI.GetCurrPlaythrough())!=2 or iw_get(world,'bGameEnded') is True):
            return self.stop('reload_unverified')
        if not self.lan_verified(world,'recovery'):
            self.empty_at=None
            return self.recovery_wait(world,'reload_lan')
        now=time.monotonic()
        if self.empty_at is None:
            self.empty_at=(now,world.TimeSeconds)
            self.emit('selection_restored',world=package,verified=True,**iw_start_pair(world))
            return
        if min(now-self.empty_at[0],world.TimeSeconds-self.empty_at[1])<2:return
        self.reloading=False
        self.phase='rejoining'
        self.recovery_clock=world.TimeSeconds
        self.allow_search(world,package)

    def allow_search(self,world,package):
        state=iw_start_pair(world)
        value=2 if self.selection_recovery else 4
        if state!=dict(game_state=value,gri_state=value):return self.stop('search_state')
        self.manual_legs.add(self.leg)
        self.recovery_used=True
        self.recovery='manual_wait'
        self.prior_counts=dict(self.seed.watch.guest_counts)
        self.eligible_since=self.first=self.last_state=self.pending=None
        self.shortened=self.checked_fields=False
        self.since=time.monotonic()
        self.emit('manual_ready' if self.lab_resume else 'recovery_ready',
                  world=package,seconds=round(world.TimeSeconds,3),
                  verified=True,local=0,players=0,missions=287,stations=73,level=50,
                  **state,lan=True,open_slots=1,
                  **({'selection_verified':True} if self.selection_recovery else {}),
                  **({'admission':self.seed.watch.admission+1} if self.lab_resume else {}))

    def describe(self,world,engine):
        state=dict(world=lt_package(world),players=world.Game.NumPlayers,local=len(engine.GamePlayers),
                   pending=iw_scalar(iw_get(world.Game,'NumTravellingPlayers')),
                   travelling=iw_call(world,'IsInSeamlessTravel'),
                   validated=iw_scalar(iw_get(iw_get(world.GRI,'MissionTracker'),'bDataValidated')),
                   visible=sum(iw_get(x,'bIsVisible') is True for x in world.StreamingLevels),
                   **iw_start_pair(world))
        if world.GRI is not None:
            state['character']=iw_character(world,engine)
            state['identities']=len(world.GRI.PRIArray)
        if state!=self.last_state:
            self.last_state=state
            self.emit('state',**state)

    def selection(self,world,package,pri,counts):
        # Keep the engine countdown running. Only shorten it once, after
        # observing the remote selection and rechecking it on the new map.
        if self.shortened:return
        if (pri is None or pri.ExpLevel!=50 or not pri.Owner or pri.Owner.WorldInfo!=world
                or not gp_timer(world,pri.Owner,counts)):
            self.eligible_since=None
            return
        if self.round_trip:
            now=time.monotonic()
            # The VPS trial retains the longer observer window even though
            # both automatic admissions use the verified stock quick start.
            if self.native_rejoin and not self.lab_resume:
                if self.eligible_since is None:
                    self.eligible_since=(now,world.TimeSeconds)
                    self.emit('native_countdown',world=package,seconds=round(world.TimeSeconds,3),
                              timer=iw_scalar(iw_get(world.Game,'StartGameTimer')))
                return
            if self.eligible_since is None:
                self.eligible_since=(now,world.TimeSeconds)
                self.emit('selection_ready',world=package,seconds=round(world.TimeSeconds,3))
                return
            elapsed=now-self.eligible_since[0]
            simulated=world.TimeSeconds-self.eligible_since[1]
            # The return experiment moves only the second automatic admission
            # forward. Keep an independent second check on both clocks.
            early=(self.early_return and self.leg==2 and package=='interlude_p'
                   and self.recovery=='automatic' and not self.recovery_used
                   and not self.reloading and 2 not in self.manual_legs)
            if min(elapsed,simulated)<(1 if early else GT_REJOIN_WAIT):return
        self.shortened=True
        world.Game.SetStartGameTimer(world.Game.CharacterSelectQuickStartTimeInSeconds)
        if self.round_trip:
            self.emit('quick_start',world=package,seconds=round(world.TimeSeconds,3),
                      waited=round(elapsed,3),simulated=round(simulated,3),
                      **({'minimum':1} if early else {}),
                      timer=iw_scalar(iw_get(world.Game,'StartGameTimer')))

    def arrive(self,world,engine,package):
        self.describe(world,engine)
        if not self.world_ok(world,engine):return
        gri=world.GRI
        tracker=gri.MissionTracker
        requested=[x for x in world.StreamingLevels if iw_get(x,'bShouldBeVisible') is True]
        if package=='sanctuaryair_p' or self.round_trip:
            if not len(world.StreamingLevels):return
            layers=gt_layers(world,package)
            if not requested and not self.layers_requested:
                if self.recovery is not None:return self.stop('recovery_layers')
                if any(x.bIsVisible is not False for x in layers):return self.stop('unexpected_visibility')
                self.layers_requested=True
                for layer in layers:
                    layer.bShouldBeLoaded=True
                    layer.bShouldBeVisible=True
                self.emit('layers',count=len(layers))
                return
            if any(x.bShouldBeVisible is not True for x in layers):return
        if len(requested)!=6 or any(x.LoadedLevel is None or x.bIsVisible is not True for x in requested):return
        if self.phase=='travelling':
            mode=int(gri.GetCurrPlaythrough())
            self.emit('reload_arrival' if self.reloading else 'arrival',world=package,mode=mode,inherited=bool(tracker.bDataValidated))
            if self.reconnect and not lt_empty(world,engine,self.seed,package):return self.stop('early_join')
            if tracker.bDataValidated is False:
                if mode not in (0,2) or tracker.GetActiveMission() is not None:return self.stop('foreign_journal')
                self.seed.apply(gri,tracker,inherited_mode=mode==2)
            else:
                self.seed.stage='travel_inherited'
                self.seed.snapshot(gri,tracker)
            if not self.seed.verified:return self.stop('arrival_journal')
            if not lt_stations(gri,self.loader.stations,lambda **kw:None,True,self.sdk,True):
                return self.stop('arrival_stations')
            self.phase='settling'
            self.emit('reload_campaign' if self.reloading else 'restored',world=package)
            if self.reconnect:self.reopen(world,engine,package)
            return
        if self.phase=='reopening':return self.reopen(world,engine,package)
        if self.phase=='rejoining':
            if self.recovery is not None and self.recovery not in ('manual','automatic'):return
            pri=iw_remote_pri(world,engine)
            counts={k:v-self.prior_counts.get(k,0) for k,v in self.seed.watch.guest_counts.items()}
            if self.selection_recovery or not (self.lab_resume and self.recovery_used):
                self.selection(world,package,pri,counts)
            if pri is None:return
            required=GT_TRANSFER if self.round_trip else GT_TRANSFER[2:]
            if self.recovery_used:
                required+=GT_PUBLISHED
                if self.seed.watch.admission!=self.leg+1+len(self.manual_legs) or self.recovery_counts() is None:
                    return self.stop('recovery_counts')
            if not all(counts.get(k,0)>0 for k in required):return
        if self.first is not None and time.monotonic()-self.first<4:return
        pc=self.guest(world,engine)
        if pc is None or pc.Pawn.Weapon is None:return
        if not self.verify(world):return self.stop('changed_campaign')
        self.emit('confirmed',verified=True,world=package,seconds=round(world.TimeSeconds,3),
                  level=pc.Pawn.GetExpLevel(),equipped=True,players=world.Game.NumPlayers,
                  local=len(engine.GamePlayers),stations=len(gri.FastTravelLocations),missions=len(tracker.MissionList))
        if self.first is None:
            self.first=time.monotonic()
            return
        probe=globals().get('PLAY_PROBE')
        if probe is not None:
            probe.last=-100
            probe.ended=False
        if not self.lab_resume:self.recovery=None
        if self.leg==2 or self.reconnect:self.phase='done'
        else:
            self.leg+=1
            self.phase='armed'
        self.emit('settled',world=package,phase=self.phase)
        self.settled_at=time.monotonic()
        self.settled_seconds=world.TimeSeconds
