"""One test guest only. No injected shots, changes to objectives or forced level."""
import math
import time
from pathlib import Path
import json

if 'iw_start_pair' not in globals():
    from init_watch import (iw_remote_pri,iw_func,iw_params,iw_route,iw_get,iw_scalar,
                            iw_start_state,iw_interlude)


def gp_xyz(v):
    # Snapshot by value. SDK vectors can reference mutable engine storage.
    try:
        p=tuple(float(getattr(v,c)) for c in 'XYZ')
        if all(map(math.isfinite,p)):return p
    except Exception:pass
    return None


def gp_gap(a,b):
    try:
        d=math.dist(a,b)
        if math.isfinite(d):return round(d,1)
    except (ValueError,TypeError,OverflowError):pass
    return None


def gp_dist(a,b):
    return gp_gap(gp_xyz(a),gp_xyz(b))


def gp_stations(world,pc):
    """Only sample the station counts seen by the server, never issue a travel request."""
    data=dict(using=iw_scalar(iw_get(pc,'bUsingFastTravelStation')),
              restricted=iw_scalar(iw_get(pc,'bTeleporterRestricted')),
              attempted=iw_scalar(iw_get(world.GRI,'bAnyPlayerAttemptedFastTravel')))
    try:
        names={str(n).casefold() for n in world.GRI.FastTravelLocations}
        data.update(entries=len(names),sanctuary='sanctuary' in names,interlude='interlude' in names,
                    bits=sum(int(x).bit_count() for x in world.GRI.FastTravelLocationsBitfield))
    except Exception:pass
    try:data['personal_count']=len(pc.ActivatedTeleportersList)
    except Exception:pass
    return data


def gp_guest(world,engine):
    travel=globals().get('GUEST_TRAVEL')
    air=(travel is not None and ((travel.phase=='armed' and travel.leg==2)
         or (travel.phase=='done' and travel.reconnect))
         and lt_package(world)=='sanctuaryair_p')
    if (not (air or iw_interlude(world))
            or str(world.Game.Class.Name)!='WillowCoopGameInfo'
            or world.Game.GameReplicationInfo!=world.GRI):
        return None
    pri=iw_remote_pri(world,engine)
    if pri is None:return None
    pc=pri.Owner
    if (pc is None or str(pc.Class.Name)!='WillowPlayerController' or pc.WorldInfo!=world
            or pc.bDeleteMe is not False or pc.PlayerReplicationInfo!=pri or pri.ExpLevel!=50):
        return None
    return pc


def gp_timer(world,pc,events):
    # Use the engine's own quick-start value only after a real client response.
    if (iw_start_state(world.Game)!=2 or iw_start_state(world.GRI)!=2 or pc.Pawn is not None
            or pc.PlayerReplicationInfo.bSaveGameLoaded is not False
            or pc.PlayerReplicationInfo.bIsSaving is not False
            or any(not events.get(k) for k in ('ClientPublishCachedSaveGameToPRI',
                        'ServerUpdatePRIWithSaveGame','ServerRequestMissionData','ClientValidateMissionData'))
            or events.get('ClientApplySaveGame') or events.get('ApplyPlayerSaveGameData')):
        return False
    game=world.Game
    fn=iw_func(game,'SetStartGameTimer')
    return (iw_route(fn)=='WillowGame.WillowGameInfo:SetStartGameTimer'
            and iw_get(fn,'FunctionFlags')==0x20002 and iw_params(fn)==['Value']
            and game.CharacterSelectQuickStartTimeInSeconds==5
            and 6<=game.StartGameTimer<=120 and game.StartGameTimer==world.GRI.StartGameTimer)


class PlayProbe:
    weapons=('BeginFire','FireAmmunition','SharedFireAmmunition','FiringModeDefinitionFire',
             'ProjectileDefinitionFire','InstantFireStartTrace','GetPhysicalFireStartLoc',
             'GetAdjustedAim','ProcessInstantHitBullet','ExecuteProjectileFiredConstructEvent')
    pawn_events=('WeaponFired','GetWeaponStartTraceLocation')
    routes={'WillowWeapon':weapons,'WillowPawn':pawn_events,'WillowLightProjectileManager':('AddProj',),
            'WillowProjectile':('HitWall','DoHitWall','HandleOnHitEvents','DetonateProjectile'),
            'WillowAIPawn':('TakeDamage',),'MissionTracker':('SetActiveMission','OnActiveMissionChanged',
                      'OnMissionObjectivesChanged','RemoteUpdateMissionObjective'),
            'WillowPlayerController':('ServerSetActiveMission','UpdateActiveMission','UpdateMissionObjective')}
    def __init__(self,path,watch,fix_origin=False,instant=False):
        self.path=Path(path)
        self.watch=watch
        self.registered=False
        self.timer=False
        self.tracking=False
        self.ended=False
        self.last=0
        self.counts={}
        self.lines=0
        self.during=False
        self.shots=0
        self.frames=[]
        self.previous={}
        self.pairing=False
        self.origin=None
        self.throws=None
        self.instant=instant
        if instant and not fix_origin:raise ValueError('Missing origin test')
        if fix_origin:
            if 'ThrowProbe' in globals():self.throws=ThrowProbe(self)
            else:
                from throw_probe import ThrowProbe as Throws
                self.throws=Throws(self)
            if 'ShotOrigin' in globals():self.origin=ShotOrigin(self)
            else:
                from shot_origin import ShotOrigin as Origin
                self.origin=Origin(self)
            # The firing experiment must not send a mission selection.
            self.tracking=True

    def log(self,**fields):
        if self.lines>=240:return
        self.lines+=1
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(dict(t=round(time.monotonic()-self.watch.start,3),**fields),
                                sort_keys=True,allow_nan=False)+'\n')

    def shot_hook(self,method,enter):
        # Aim and trace may precede ProjectileDefinitionFire in its caller.
        # Inherit only within the same firing call, never across trigger pulls.
        def capture(gun,_args,ret,_fn):
            if self.ended or not self.pairing:return
            try:
                if enter:
                    if len(self.frames)>=12:
                        self.frames.clear()
                        self.pairing=False
                        return
                    frame={}
                    self.frames.append((method,frame))
                else:
                    if not self.frames or self.frames[-1][0]!=method:
                        self.frames.clear()
                        return
                    _,frame=self.frames.pop()
                    if method!='ProjectileDefinitionFire':return
                world=gun.WorldInfo
                if (not iw_interlude(world) or int(world.NetMode)!=1 or world.Game.NumPlayers!=1 or world.Game.MaxPlayers!=1
                        or len(world.GRI.PRIArray)!=1):return
                pri=world.GRI.PRIArray[0]
                pawn=pri.Owner.Pawn
                if (pri.ExpLevel!=50 or str(pri.Owner.Class.Name)!='WillowPlayerController'
                        or pri.Owner.bDeleteMe or pawn is None or pawn.Controller!=pri.Owner
                        or pawn.Weapon!=gun):return
                key=(iw_route(gun),iw_route(pawn))
                if not all(key):return
                if enter:
                    if len(self.frames)>1 and self.frames[-2][0]!='ProjectileDefinitionFire':
                        outer=self.frames[-2][1]
                        if outer.get('key')==key and method!='FireAmmunition':
                            frame.update(outer)
                    frame['key']=key
                    if self.previous.get('key')!=key:self.previous={}
                elif frame.get('key')==key:
                    self.shots+=1
                    self.record_shot(frame,gun,pawn,ret)
            except Exception:
                pass
            finally:
                if self.shots>=12:
                    self.pairing=False
                    self.frames.clear()
                    self.previous={}
        return capture

    def record_shot(self,frame,gun,pawn,projectile):
        frame['pawn']=gp_xyz(pawn.Location)
        frame['muzzle']=gp_xyz(iw_get(gun,'CachedMuzzleLocation'))
        number=iw_get(gun,'CachedMuzzleLocationFrameNumber')
        if type(number) is int and number>=0:frame['number']=number
        pos=gp_xyz(iw_get(projectile,'Location'))
        row={'spawn_from_'+field:gp_gap(pos,frame.get(field))
             for field in ('pawn','trace','aim','physical','muzzle')}
        for field in ('trace','aim','physical','muzzle'):
            row[field+'_from_pawn']=gp_gap(frame.get(field),frame['pawn'])
        if self.previous.get('key')==frame['key']:
            for field in ('pawn','physical','muzzle'):
                row[field+'_movement']=gp_gap(frame.get(field),self.previous.get(field))
            if 'number' in frame and 'number' in self.previous:
                row['same_muzzle_frame']=number==self.previous['number']
        self.previous=frame
        self.log(shot_sample=True,projectile=projectile is not None,
                 muzzle_mesh=iw_get(gun,'CachedMuzzleLocationMesh') is not None,**row)

    def after(self,cls,method):
        def read_event(obj,args,ret,_fn):
            if self.ended or self.counts.get(method,0)>=300:return
            try:
                world=obj.WorldInfo
                if not iw_interlude(world) or int(world.NetMode)!=1 or world.Game.NumPlayers!=1 or len(world.GRI.PRIArray)!=1:return
                pc=world.GRI.PRIArray[0].Owner
                if pc is None or str(pc.Class.Name)!='WillowPlayerController' or pc.bDeleteMe:return
                pawn=pc.Pawn
                data={}
                if cls=='MissionTracker':
                    if obj!=world.GRI.MissionTracker:return
                    data['probe']=self.during
                elif cls=='WillowPlayerController':
                    if obj!=pc:return
                elif pawn is None or pawn.Controller!=pc:return
                elif cls=='WillowWeapon':
                    if obj!=pawn.Weapon and iw_get(obj,'Instigator')!=pawn:return
                    if self.frames and obj==pawn.Weapon:
                        frame=self.frames[-1][1]
                        field={'InstantFireStartTrace':'trace','GetAdjustedAim':'aim',
                               'GetPhysicalFireStartLoc':'physical'}.get(method)
                        if field and frame.get('key')==(iw_route(obj),iw_route(pawn)):
                            frame[field]=gp_xyz(iw_get(args,'StartFireLoc') if field=='aim' else ret)
                    if method in ('InstantFireStartTrace','GetPhysicalFireStartLoc'):
                        data['origin_from_pawn']=gp_dist(ret,pawn.Location)
                    elif method=='GetAdjustedAim':
                        data['origin_from_pawn']=gp_dist(iw_get(args,'StartFireLoc'),pawn.Location)
                    elif method=='ProcessInstantHitBullet':
                        impact=iw_get(args,'Impact')
                        hit=iw_get(impact,'HitActor')
                        data['actor']=hit is not None
                        data['impact_from_pawn']=gp_dist(iw_get(impact,'HitLocation'),pawn.Location)
                    elif method=='ProjectileDefinitionFire':
                        data['projectile']=ret is not None
                        data['spawn_from_pawn']=gp_dist(iw_get(ret,'Location'),pawn.Location)
                elif cls=='WillowPawn':
                    if obj!=pawn:return
                    if method=='GetWeaponStartTraceLocation':data['origin_from_pawn']=gp_dist(ret,pawn.Location)
                elif cls=='WillowLightProjectileManager':
                    if iw_get(obj,'PawnOwner')!=pawn and iw_get(args,'ProjectileInstigator')!=pawn:return
                    data['origin_from_pawn']=gp_dist(iw_get(args,'StartTrace'),pawn.Location)
                    data['length']=gp_dist(iw_get(args,'StartTrace'),iw_get(args,'EndTrace'))
                    data['index_nonnegative']=ret>=0 if type(ret) is int else None
                    if self.origin is not None and self.counts.get(method,0) in (0,1,2,3,4,5,11,23,47,99,199):
                        data['active_count']=iw_scalar(iw_get(obj,'ProjectileCount'))
                        data['result']=iw_scalar(ret)
                        shots=iw_get(obj,'MyProjs')
                        if shots is not None:
                            data['slots']=len(shots)
                            if len(shots)<=128:
                                data['enabled']=sum(bool(iw_get(v,'bEnabled')) for v in shots)
                                if type(ret) is int and 0<=ret<len(shots):
                                    data['slot_distance']=gp_dist(iw_get(shots[ret],'Location'),pawn.Location)
                elif cls=='WillowProjectile':
                    if iw_get(obj,'Instigator')!=pawn:return
                    data['impact_from_pawn']=gp_dist(obj.Location,pawn.Location)
                elif cls=='WillowAIPawn':
                    if iw_get(args,'InstigatedBy')!=pc:return
                    data['positive_damage']=(iw_get(args,'Damage',0)>0)
                count=self.counts.get(method,0)+1
                self.counts[method]=count
                if count<=6 or count in (12,24,48,100,200):
                    self.log(event=method,count=count,**data)
            except Exception:
                pass
        return read_event

    def register(self,*,complete=False):
        self.registered=True
        api=self.watch.sdk.hooks
        paths=[]
        for cls,methods in self.routes.items():
            for method in methods:
                if complete and method in ('ServerSetActiveMission','SetActiveMission'):continue
                try:
                    kind=(api.Type.POST_UNCONDITIONAL if self.origin is not None
                          and method in ('GetPhysicalFireStartLoc','FiringModeDefinitionFire') else api.Type.POST)
                    api.add_hook('WillowGame.'+cls+':'+method,kind,'bl2_play.observer',
                                 self.after(cls,method))
                    paths.append(method)
                except Exception:pass
        try:
            for name in ('FireAmmunition','SharedFireAmmunition','ProjectileDefinitionFire'):
                for kind,enter in ((api.Type.PRE,True),(api.Type.POST_UNCONDITIONAL,False)):
                    api.add_hook('WillowGame.WillowWeapon:'+name,kind,'bl2_play.shot.'+str(enter),
                                 self.shot_hook(name,enter))
            self.pairing=True
        except Exception:pass
        self.log(registered=paths,shot_pairing=self.pairing)
        if self.throws is not None:self.throws.register()
        if self.origin is not None:self.origin.register()

    def journal(self,world,pc,seed):
        tracker=world.GRI.MissionTracker
        if seed.seed.get('complete') is True:
            return dict(completed_campaign=True,selected=tracker.GetActiveMission() is not None,
                        selected_field=tracker.ActiveMission is not None,
                        **({'stations':gp_stations(world,pc)} if pc is not None else {}),
                        data_valid=iw_scalar(iw_get(tracker,'bDataValidated')))
        selected=seed.seed['active'].lower()
        reference=next(x for x in seed.seed['missions'] if x['name'].lower()==selected)
        mission=next((m for m in seed.locate(tracker) if iw_route(m).lower()==selected),None)
        if mission is None:return dict(found=False)
        status=int(tracker.GetMissionStatus(mission))
        current=tracker.GetActiveMission()
        if not self.tracking:
            self.tracking=True
            self.log(before_selected=current==mission,other_selected=current is not None and current!=mission)
            # Restore only the recorded tracked mission, never activate, start or advance it.
            if (current is None and status==reference['status']==1 and self.counts.get('ServerSetActiveMission',0)==0
                    and iw_params(iw_func(tracker,'SetActiveMission'))==['InMission','bFromActivation','WillowPC']):
                self.during=True
                try:
                    tracker.SetActiveMission(mission,False,pc)
                    self.log(tracking_request=True)
                finally:self.during=False
        obj=list(mission.ObjectiveDefs)[:64]
        active=sum(bool(tracker.IsMissionObjectiveActive(o)) for o in obj if o is not None)
        complete=sum(bool(tracker.IsMissionObjectiveComplete(o)) for o in obj if o is not None)
        return dict(found=True,status=status,selected=tracker.GetActiveMission()==mission,
                    selected_field=iw_get(tracker,'ActiveMission')==mission,
                    objectives=len(obj),active=active,complete=complete,
                    data_valid=iw_scalar(iw_get(tracker,'bDataValidated')))

    def poll(self,world,engine,seed):
        if self.ended:return
        if not self.registered:self.register(complete=seed.seed.get('complete') is True)
        if self.origin is not None and not self.origin.ready:self.origin.confirm()
        if not seed.verified or seed.recheck is not None:return
        pc=gp_guest(world,engine)
        if pc is None:return
        events=self.watch.guest_counts
        if not self.timer and gp_timer(world,pc,events):
            self.timer=True
            before=world.Game.StartGameTimer
            world.Game.SetStartGameTimer(world.Game.CharacterSelectQuickStartTimeInSeconds)
            self.log(timer_before=before,timer_after=world.Game.StartGameTimer,replicated=world.GRI.StartGameTimer)
        pri=pc.PlayerReplicationInfo
        if (iw_start_state(world.Game)!=4 or iw_start_state(world.GRI)!=4
                or not events.get('ApplyInventorySaveGameData') or pc.Pawn is None
                or pc.Pawn.Controller!=pc or pri.bSaveGameLoaded is not True
                or pc.GetExpLevelLoadedFromSavedGame()!=50 or pc.Pawn.GetExpLevel()!=50
                or world.TimeSeconds<self.last+4):return
        self.last=world.TimeSeconds
        try:journal=self.journal(world,pc,seed)
        except Exception as exc:journal=dict(error=type(exc).__name__)
        if self.origin is not None:
            self.origin.log(snapshot=True,counts=self.origin.count,total=self.origin.total,instant=self.origin.converted,
                            failures=self.origin.errors,depth=len(self.origin.stack))
        self.log(snapshot=True,level=pri.ExpLevel,weapon=pc.Pawn.Weapon is not None,
                 manager=iw_get(pc.Pawn,'LightProjMgr') is not None,
                 class_loading=iw_scalar(iw_get(pc,'bLoadingCharacterPackageForClassSwitch')),
                 journal=journal,counts=self.counts)
