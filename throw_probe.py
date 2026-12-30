"""Passive distances and damage samples for one loaded remote test character."""
import json
import math
import time

if 'gp_guest' not in globals():
    from play_probe import gp_guest, gp_dist, iw_get, iw_start_state
    from init_watch import iw_call


def throw_amount(value):
    if type(value) in (float,int) and math.isfinite(value) and 0<=value<1e15:
        return round(value,3)


def throw_pools(target):
    return tuple(throw_amount(iw_call(target,method)) for method in ('GetHealth','GetShieldStrength'))


class ThrowProbe:
    routes={'WillowPlayerController':('ServerThrowGrenade','ThrowGrenade','CanThrowGrenade',
                                      'GrenadeThrowComplete'),
            'WillowGrenadeMod':('OnGrenadeSpawned','OnGrenadeExploded','OnGrenadeDamagedEnemy'),
            'WillowPawn':('TakeRadiusDamage','TakeDamage'),'WillowAIPawn':('TakeDamage',)}

    def __init__(self,probe):
        self.probe=probe
        self.sdk=probe.watch.sdk
        self.path=probe.path.with_name('throws.jsonl')
        self.counts={}
        self.frames=[]
        self.radii=[]
        self.radius_count=0
        self.window_left=0
        self.window_end=0
        self.lines=0

    def log(self,**row):
        if self.lines>=180:return
        self.lines+=1
        row['t']=round(time.monotonic()-self.probe.watch.start,4)
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')

    def register(self):
        api=self.sdk.hooks
        registered=[]
        for cls,methods in self.routes.items():
            for name in methods:
                path='WillowGame.'+cls+':'+name
                try:
                    if name in ('TakeDamage','TakeRadiusDamage'):
                        end=self.end_radius if name=='TakeRadiusDamage' else self.end
                        api.add_hook(path,api.Type.POST_UNCONDITIONAL,'bl2_throw.end',end)
                        api.add_hook(path,api.Type.PRE,'bl2_throw.begin',self.observe(cls,name))
                    else:
                        api.add_hook(path,api.Type.POST,'bl2_throw.observe',self.observe(cls,name))
                    registered.append(cls+'.'+name)
                except Exception:pass
        try:self.log(registered=registered)
        except Exception:pass

    def guest(self,world):
        if (iw_start_state(world.Game)!=4 or iw_start_state(world.GRI)!=4
                or not self.probe.watch.guest_counts.get('ApplyInventorySaveGameData')):return
        engine=self.sdk.find_object('WillowGame.WillowGameEngine','Transient.WillowGameEngine_0')
        pc=gp_guest(world,engine)
        if (pc is not None and pc.PlayerReplicationInfo.bSaveGameLoaded is True and pc.Pawn is not None
                and pc.Pawn.Controller==pc and pc.Pawn.WorldInfo==world and not pc.Pawn.bDeleteMe):
            return pc

    def observe(self,cls,name):
        def capture(obj,args,ret,_fn):
            if self.probe.ended:return
            try:
                radius=name=='TakeRadiusDamage'
                if radius or name=='TakeDamage':
                    # The game's area hit can call TakeDamage on the same actor.
                    # Keep the outer area measurement independent of bullet samples.
                    frames=self.radii if radius else self.frames
                    if len(frames)>=12:frames.clear()
                    frames.append(None)
                    key=obj._get_address()
                    if not key:return
                    # A nested call on the same actor invalidates the outer delta.
                    for i,entry in enumerate(frames):
                        if entry and entry[0]==key:frames[i]=None
                window=radius and self.window_left>0 and time.monotonic()<=self.window_end
                bucket='radius_window' if window else name
                n=self.counts.get(bucket,0)
                if n>=(32 if window else 16):return
                pc=self.guest(obj.WorldInfo)
                if pc is None:return
                origin=pc.Pawn.Location
                row=dict(event=name,number=n+1)
                if cls=='WillowPlayerController':
                    if pc!=obj:return
                    if name=='CanThrowGrenade':row['allowed']=ret if type(ret) is bool else None
                elif cls=='WillowGrenadeMod':
                    if iw_call(pc,'GetCurrentGrenadeMod')!=obj:return
                    if name=='OnGrenadeDamagedEnemy':
                        row.update(health_damage=throw_amount(args.HealthDamage),
                                   shield_damage=throw_amount(args.ShieldDamage))
                        if self.radii and self.radii[-1] is not None:
                            # Call nesting is evidence. Time proximity alone is not.
                            scope=self.radii[-1][2]
                            row['inside_radius']=scope['number']
                            scope['grenade_callbacks']+=1
                    else:
                        actor=args.SpawnedProjectile if name=='OnGrenadeSpawned' else args.Grenade
                        row['distance_from_pawn']=gp_dist(origin,iw_get(actor,'Location'))
                        if name=='OnGrenadeSpawned':
                            self.window_left=6
                            self.window_end=time.monotonic()+8
                else:
                    if args.InstigatedBy!=pc:return
                    row['self_hit']=obj==pc.Pawn
                    if radius:
                        self.radius_count+=1
                        if window:self.window_left-=1
                        row.update(number=self.radius_count,after_throw=window,grenade_callbacks=0,
                                   target_from_blast=gp_dist(iw_get(obj,'Location'),args.HurtOrigin))
                        row.update(radius=throw_amount(args.DamageRadius),base=throw_amount(args.BaseDamage),
                                   origin_from_pawn=gp_dist(origin,args.HurtOrigin))
                        self.radii[-1]=(key,throw_pools(obj),row)
                    else:
                        row.update(requested=throw_amount(args.Damage),
                                   hit_from_pawn=gp_dist(origin,iw_get(args,'HitLocation')))
                        self.frames[-1]=(key,throw_pools(obj),row)
                self.counts[bucket]=n+1
                if name not in ('TakeDamage','TakeRadiusDamage'):self.log(**row)
            except Exception:pass
        return capture

    def end(self,obj,_args,_ret,_fn):
        self.finish(self.frames,obj)

    def end_radius(self,obj,_args,_ret,_fn):
        self.finish(self.radii,obj)

    def finish(self,frames,obj):
        if self.probe.ended or not frames:return
        frame=frames.pop()
        if frame is None:return
        try:
            key,before,row=frame
            if key!=obj._get_address() or self.guest(obj.WorldInfo) is None:return
            after=(None,None) if obj.bDeleteMe else throw_pools(obj)
            for field,a,b in zip(('health_loss','shield_loss'),before,after):
                row[field]=round(a-b,3) if None not in (a,b) else None
            self.log(**row)
        except Exception:pass
