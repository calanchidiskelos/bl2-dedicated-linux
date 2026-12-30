"""Interlude experiment, evaluated on the BL2 game thread with init_watch.py.

Only UpdateStartGameState is callable by this experiment. Never apply a save,
change a character or send a synthetic client or server payload.
"""
import json
from pathlib import Path
import time

# The SDK sensor runs as one module. Import the same functions in local tests.
if 'iw_start_pair' not in globals():
    from init_watch import iw_start_pair, iw_route, iw_get, iw_func, iw_params, iw_scalar, iw_call


def jf_empty(world,engine,seed,sdk):
    if (not seed.verified or not seed.accepted or seed.recheck is not None
            or seed.stage!='retained' or seed.target!='interlude_p'
            or iw_route(world).split('.')[0].lower()!='interlude_p'
            or int(world.NetMode)!=1 or len(engine.GamePlayers)
            or len(world.PreparingLevelNames) or not len(world.StreamingLevels)
            or str(world.Game.Class.Name)!='WillowCoopGameInfo'
            or world.Game.NumPlayers!=0 or world.Game.MaxPlayers!=1
            or world.Game.GameReplicationInfo!=world.GRI or len(world.GRI.PRIArray)
            or world.GRI.MissionTracker is None or int(world.GRI.GetCurrPlaythrough())!=2
            or len(engine.DLCManager.InstalledContent)!=36 or len(engine.DLCManager.RejectedContent)):
        return False
    return all(not any(not str(obj.Name).startswith('Default__') for obj in sdk.find_all(cls))
               for cls in ('WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'))


def jf_matches(world,value):
    return iw_start_pair(world)==dict(game_state=value,gri_state=value)


class JoinFlow:
    controller='WillowGame.WillowPlayerController'
    routes={
        'WillowGame.WillowCoopGameInfo':('PostLogin','Logout'),
        'WillowGame.WillowGameInfo':('UpdateStartGameState','PlayerAdded','PlayerRemoved',
            'ClientsShouldSeeLobby','PlayerOpenedCharacterSelect','PlayerSelectedCharacter',
            'BeginStartGame','PlayerReceivedPawn','EndStartGame','RestartPlayer'),
        controller:('GenericPlayerInitialization','ClientGenericPlayerInitialization',
            'ServerInitClientFlags','ClientNotifyPostInitialize','ServerPlayerOpenedCharacterSelect',
            'ServerPlayerSelectedCharacter','ServerPlayerSelectClass','CreateSaveGameReplicationChannel',
            'ClientPublishCachedSaveGameToPRI','ServerUpdatePRIWithSaveGame','UpdatePRIWithSaveGame',
            'ClientApplySaveGame','ShouldEnterLobbySpectatorMode','SpawningProcessComplete',
            'ShouldLoadSaveGameOnSpawn','LoadCachedSaveGame','ServerSetSaveGameData',
            'ApplyPlayerSaveGameData','ApplyWeaponSaveGameData','ApplyInventorySaveGameData',
            'ServerRequestMissionData','ClientValidateMissionData','ClientNotifyNewGameStarted'),
    }
    def __init__(self,path,watch,mode):
        if mode not in ('observe','selection'):raise ValueError('Bad experiment')
        self.path=Path(path)
        self.watch=watch
        self.mode=mode
        self.listen=getattr(watch,'listen',False)
        if self.listen and mode!='observe':raise ValueError('Normal LAN is observation only')
        self.attempted=False
        self.done=False
        self.recheck=None
        self.seq=0
        self.closed=False
        self.stack=[]
        self.hooks_ok=True
        self.registered=False
        self.counts={}

    def log(self,**row):
        if self.seq>=360:return
        self.seq+=1
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(dict(seq=self.seq,t=round(time.monotonic()-self.watch.start,4),
                                     **row),sort_keys=True)+'\n')

    def hook(self,name,phase):
        def event(obj,_args,ret,_fn):
            try:
                world=obj.WorldInfo
                level=iw_route(world).split('.')[0].lower()
                if self.listen:
                    if level=='loader':
                        level=iw_route(world.CommittedPersistentLevel).split('.')[0].lower()
                    if (level!='interlude_p' or int(world.NetMode)!=2
                            or self.watch.listen_role(obj)!='guest'):return
                elif level!='interlude_p' or int(world.NetMode)!=1:return
                if phase=='pre':
                    if name in ('PostLogin','Logout'):self.closed=True
                    if len(self.stack)<24:self.stack.append(name)
                    else:self.stack.clear()
                elif self.stack and self.stack[-1]==name:
                    self.stack.pop()
                else:self.stack.clear()
                key=(name,phase)
                self.counts[key]=self.counts.get(key,0)+1
                if self.counts[key]>5:return
                data=iw_start_pair(world)
                data['players']=int(world.Game.NumPlayers)
                if self.listen:
                    state=str(iw_call(obj,'GetStateName'))
                    data['guest_state']=state if state in ('PlayerWaiting','PlayerLobby') else None
                if str(obj.Class.Name)=='WillowPlayerController':
                    pri=iw_get(obj,'PlayerReplicationInfo')
                    data.update(pri_level=iw_scalar(iw_get(pri,'ExpLevel')),
                                loaded=iw_scalar(iw_get(pri,'bSaveGameLoaded')),
                                pawn=iw_get(obj,'Pawn') is not None)
                if phase=='post' and type(ret) is bool:data['result']=ret
                stack=self.stack[:-1] if phase=='pre' else self.stack
                self.log(join_event=name,phase=phase,nested=stack[-4:],**data)
            except Exception:
                pass
        return event

    def register(self):
        self.registered=True
        api=self.watch.sdk.hooks
        paths={name:cls+':'+name for cls,methods in self.routes.items() for name in methods}
        if self.listen:
            paths={k:self.controller+':'+k for k in ('ClientPublishCachedSaveGameToPRI',
                   'ServerUpdatePRIWithSaveGame','ShouldEnterLobbySpectatorMode',
                   'FinishSaveGameLoad','OnLoadLastSaveGame')}
        # A state-local function may be exposed under a nested path. Resolve
        # through reflection and log availability separately from dispatch.
        for sep in (':','.'):
            try:
                fn=self.watch.sdk.find_object('Function',self.controller+':PlayerWaiting'+sep+'WaitForGRI')
                path=iw_route(fn)
                if path in (self.controller+':PlayerWaiting.WaitForGRI',self.controller+':PlayerWaiting:WaitForGRI'):
                    paths['WaitForGRI']=path
                    break
            except Exception:pass
        failures=[]
        for name,path in paths.items():
            try:
                for phase,kind in [('pre',api.Type.PRE),('post',api.Type.POST_UNCONDITIONAL)]:
                    api.add_hook(path,kind,'bl2_join_flow.'+phase,self.hook(name,phase))
            except Exception:failures.append(name)
        self.hooks_ok=not failures and 'WaitForGRI' in paths
        self.log(join_status='hooks',failures=failures,waiting='WaitForGRI' in paths,count=len(paths))

    def stop(self,reason,world):
        self.done=True
        self.log(join_status='stopped',reason=reason,**iw_start_pair(world))

    def poll(self,world,engine,seed):
        if self.done:return
        if not self.registered:
            self.register()
        if self.listen:return
        if self.closed or seed is None or not seed.verified or seed.recheck is not None:return
        if self.attempted and (self.recheck is None or world.TimeSeconds<self.recheck):return
        try:
            if not self.hooks_ok or not jf_empty(world,engine,seed,self.watch.sdk):
                return self.stop('preconditions',world)
            if not self.attempted:
                self.attempted=True
                self.log(join_status='baseline',**iw_start_pair(world))
                if self.mode=='observe':
                    self.done=True
                    return
                fn=iw_func(world.Game,'UpdateStartGameState')
                if (not jf_matches(world,0) or iw_route(fn)!='WillowGame.WillowGameInfo:UpdateStartGameState'
                        or iw_params(fn)!=[] or iw_get(fn,'FunctionFlags')!=0x20002):
                    return self.stop('state_or_signature',world)
                # Exactly None -> IntroMovie -> CharacterSelect. A further
                # transition would begin the match before client selection.
                for step in (1,2):
                    if self.closed or not jf_matches(world,step-1) or not jf_empty(world,engine,seed,self.watch.sdk):
                        return self.stop('changed',world)
                    world.Game.UpdateStartGameState()
                    self.log(join_status='advance',**iw_start_pair(world))
                    if not jf_matches(world,step):
                        return self.stop('transition',world)
                self.recheck=world.TimeSeconds+4
                return
            if not jf_matches(world,2):return self.stop('state_changed',world)
            self.done=True
            self.log(join_status='ready',local=len(engine.GamePlayers),players=int(world.Game.NumPlayers),
                     **iw_start_pair(world))
        except Exception as exc:
            self.done=True
            self.log(join_status='stopped',reason=type(exc).__name__)
