"""Use the engine's own aim origin inside the current guest shot only."""
from pathlib import Path
from copy import copy
import json
import time
import math

if 'iw_start_pair' not in globals():
    from init_watch import iw_get, iw_route, iw_start_state
    from play_probe import gp_guest, gp_xyz, gp_gap


class ShotOrigin:
    scopes=('ProjectileDefinitionFire','FiringModeDefinitionFire')

    def __init__(self,probe):
        self.probe=probe
        self.sdk=probe.watch.sdk
        self.path=probe.path.with_name('origin.jsonl')
        self.stack=[]
        self.ready=False
        self.busy=False
        self.lines=0
        self.count={'light':0,'projectile':0}
        self.total=0
        self.errors=0
        self.skipped=0
        self.converted=0
        self.instant_busy=False
        self.instant=self.probe.instant
        self.bindings=[]

    def log(self,**row):
        if self.lines>=100:return
        self.lines+=1
        try:
            row['t']=round(time.monotonic()-self.probe.watch.start,4)
            with self.path.open('a',encoding='utf-8') as fp:
                fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')
        except Exception:pass

    def error(self,where,exc):
        self.errors+=1
        if self.errors<=3:self.log(failure=where,kind=type(exc).__name__)

    def register(self):
        api=self.sdk.hooks
        try:
            def bind(method,kind,fn):
                path='WillowGame.WillowWeapon:'+method
                ident='bl2_shot.'+str(len(self.bindings))
                result=api.add_hook(path,kind,ident,fn)
                self.bindings.append((path,kind,ident,result))
            for name in self.scopes:
                bind(name,api.Type.PRE,self.boundary(name,True))
                bind(name,api.Type.POST_UNCONDITIONAL,self.boundary(name,False))
            bind('InstantFireStartTrace',api.Type.POST,self.trace)
            bind('GetAdjustedAim',api.Type.POST,self.aim)
            bind('GetPhysicalFireStartLoc',api.Type.PRE,self.physical)
        except Exception as exc:
            self.log(origin_ready=False,kind=type(exc).__name__,registered=len(self.bindings))
            return
        self.confirm()

    def confirm(self):
        if self.ready or len(self.bindings)!=7:return
        api=self.sdk.hooks
        checked=[]
        for path,kind,ident,result in self.bindings:
            try:seen=api.has_hook(path,kind,ident)
            except Exception:seen=None
            checked.append(seen is True or (seen is None and result is True))
        if all(checked):
            self.ready=True
            self.log(origin_ready=True,verified=len(checked),queued=sum(x[3] is False for x in self.bindings),
                     instant=self.instant,
                     can_sample=callable(getattr(api,'prevent_hooking_direct_calls',None)))
        elif not self.lines:
            self.log(origin_pending=True,checked=checked)

    def owner(self,gun):
        world=gun.WorldInfo
        if (int(world.NetMode)!=1 or world.Game.NumPlayers!=1 or world.Game.MaxPlayers!=1
                or iw_start_state(world.Game)!=4 or iw_start_state(world.GRI)!=4
                or not self.probe.watch.guest_counts.get('ApplyInventorySaveGameData')):return
        engine=self.sdk.find_object('WillowGame.WillowGameEngine','Transient.WillowGameEngine_0')
        pc=gp_guest(world,engine)
        if pc is None or pc.PlayerReplicationInfo.bSaveGameLoaded is not True:return
        pawn=pc.Pawn
        if (pawn is None or pawn.Controller!=pc or pawn.Weapon!=gun or pawn.WorldInfo!=world
                or pawn.bDeleteMe or gun.bDeleteMe or str(pawn.Class.Name)!='WillowPlayerPawn'
                or iw_get(pc,'bReturningToMenu') or iw_get(pc,'bIsInHolding')):return
        key=(iw_route(world),iw_route(pawn),iw_route(gun))
        if all(key):return key,gp_xyz(pawn.Location)

    def instant_bullet(self,frame,args,func):
        # EWillowWeaponFireType on build 9218157: Bullet=0, Beam=1, Rocket=2,
        # HitScan=3. Scope the change to this synchronous game-thread call.
        if not self.instant or self.instant_busy or len(self.stack)!=1:return
        mode=iw_get(args,'FiringModeDefinition')
        api=self.sdk.hooks
        guard=getattr(api,'prevent_hooking_direct_calls',None)
        if mode is None or not callable(func) or not callable(guard):return
        if str(mode.Class.Name)!='FiringModeDefinition':return
        original=mode.FireType
        if int(original)!=0:return
        invoked=False
        self.instant_busy=True
        try:
            mode.FireType=getattr(type(original),'EWWFT_HitScan',3)
            if int(mode.FireType)==3:
                with guard():
                    # Fire once only. No manual damage or substituted hit actor.
                    invoked=True
                    func(mode)
                self.converted+=1
                frame['instant']=True
        except Exception as exc:
            self.instant=False
            self.error('instant',exc)
        finally:
            try:
                mode.FireType=original
                frame['restored']=int(mode.FireType)==0
                if not frame['restored']:raise ValueError('restore')
            except Exception as exc:
                self.instant=False
                self.error('restore',exc)
            finally:self.instant_busy=False
        if invoked:return api.Block

    def boundary(self,method,opening):
        def capture(gun,_args,ret,_fn):
            if not self.ready or self.probe.ended:return
            try:
                if opening:
                    # Preserve a frame even for an unrelated nested shot.
                    if len(self.stack)>=12:
                        self.ready=False
                        self.stack.clear()
                        self.log(origin_disabled='depth')
                        return
                    frame=dict(method=method,used=0)
                    self.stack.append(frame)
                    check=self.owner(gun)
                    if check is not None:
                        frame['key'],frame['pawn']=check
                        if method==self.scopes[1]:return self.instant_bullet(frame,_args,_fn)
                    elif self.skipped<3 and int(gun.WorldInfo.NetMode)==1 and gun.WorldInfo.Game.NumPlayers==1:
                        self.skipped+=1
                        self.log(skip='ownership_or_load',state=iw_start_state(gun.WorldInfo.Game),
                                 loaded=bool(self.probe.watch.guest_counts.get('ApplyInventorySaveGameData')))
                    return
                if not self.stack or self.stack[-1]['method']!=method:
                    self.stack.clear()
                    return
                frame=self.stack.pop()
                if 'key' not in frame or frame['key'][2]!=iw_route(gun):return
                kind='projectile' if method==self.scopes[0] else 'light'
                self.count[kind]+=1
                n=self.count[kind]
                if n>16 and n not in (24,48,96,192):return
                spawn=gp_xyz(iw_get(ret,'Location')) if kind=='projectile' else None
                self.log(shot=kind,number=n,used=frame['used'],total=self.total,
                         instant=frame.get('instant',False),restored=frame.get('restored'),
                         trace_distance=gp_gap(frame.get('trace'),frame.get('pawn')),
                         aim_trace_gap=gp_gap(frame.get('aim'),frame.get('trace')),
                         native_distance=gp_gap(frame.get('native'),frame.get('pawn')),
                         native_trace_gap=gp_gap(frame.get('native'),frame.get('trace')),
                         spawn_distance=gp_gap(spawn,frame.get('pawn')),
                         spawn_trace_gap=gp_gap(spawn,frame.get('trace')),
                         muzzle_distance=gp_gap(gp_xyz(iw_get(gun,'CachedMuzzleLocation')),frame.get('pawn')))
            except Exception as exc:self.error('boundary',exc)
        return capture

    def current(self,gun):
        if not self.stack or self.probe.ended or not self.ready or self.busy:return
        frame=self.stack[-1]
        if 'key' in frame and frame['key'][2]==iw_route(gun):return frame

    def trace(self,gun,_args,ret,_fn):
        frame=self.current(gun)
        if frame is not None:
            frame['trace']=gp_xyz(ret)
            frame.pop('aim',None)
            frame.pop('point',None)
            try:
                # Only a Python-owned struct copy can outlive this callback.
                if frame['trace'] is not None:frame['point']=copy(ret)
            except Exception as exc:self.error('trace_copy',exc)

    def aim(self,gun,args,_ret,_fn):
        frame=self.current(gun)
        if frame is not None:frame['aim']=gp_xyz(iw_get(args,'StartFireLoc'))

    def physical(self,gun,args,_ret,func):
        # PRE is the only point at which the SDK can replace a return value.
        # Never change an actor, direction, ammo, collision or damage.
        try:
            frame=self.current(gun)
            if frame is None:return
            start=frame.get('trace')
            aim=frame.get('aim')
            if start is None or aim is None or math.dist(start,aim)>0.1:return
            owner=self.owner(gun)
            if owner is None or owner[0]!=frame['key'] or owner[1] is None:return
            if math.dist(start,owner[1])>160 or math.dist(owner[1],frame['pawn'])>2:return
            point=frame.get('point')
            if gp_xyz(point)!=start:return
            api=self.sdk.hooks
            signal=None
            # For a bounded sample, measure the original result for the very
            # same call. Otherwise let the native getter run with an override.
            guard=getattr(api,'prevent_hooking_direct_calls',None)
            kind='projectile' if frame['method']==self.scopes[0] else 'light'
            if (frame['used']==0 and self.count[kind]<16 and callable(guard)
                    and callable(func) and gp_xyz(iw_get(args,'AimDir')) is not None):
                self.busy=True
                try:
                    with guard():native=func(args.AimDir)
                    signal=api.Block
                    frame['native']=gp_xyz(native)
                except Exception as exc:self.error('sample',exc)
                finally:self.busy=False
            frame['used']+=1
            self.total+=1
            return signal,point
        except Exception as exc:self.error('origin',exc)
