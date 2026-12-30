"""Interlude startup ordering experiment. No door or vehicle modifications."""
import json
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_route, iw_get, iw_scalar, iw_length, iw_interlude
    from garage_probe import garage_probe


class MapStart:
    def __init__(self,path,track):
        self.path=path
        self.track=track
        self.sdk=track.sdk
        self.seed=track.seed
        self.done=False
        self.seen=set()
        self.observers={}
        self.waited=False
        self.lines=0

    def log(self,**row):
        if self.lines>=60:return
        self.lines+=1
        row['t']=round(time.monotonic()-self.track.watch.start,4)
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')

    def register(self):
        api=self.sdk.hooks
        try:
            api.add_hook('WillowGame.MissionTracker:RegisterMissionObserver',
                         api.Type.POST,'bl2_map.watch',self.observer)
        except Exception as exc:self.log(unavailable=type(exc).__name__)

    def observer(self,obj,args,_ret,_func):
        if self.track.ended:return
        try:
            if not iw_interlude(obj.WorldInfo):return
            idx=self.track.index(args.InMission)
            if idx is None or idx<0:return
            # Loader may have accepted the same journal on a different tracker.
            accepted=self.seed.accepted and iw_get(obj,'bDataValidated') is True
            key=str(idx)+('_after' if accepted else '_before')
            self.observers[key]=self.observers.get(key,0)+1
        except Exception:pass

    def stop(self,why):
        self.done=True
        self.log(skipped=why)

    def early(self,obj,event):
        if self.done or self.track.ended or self.seed.attempted:return
        world=iw_get(obj,'WorldInfo')
        # Loader has a separate commit sequence. Never seed it from this callback.
        if (world is None or iw_route(world).split('.')[0].lower()!='interlude_p'
                or int(world.NetMode)!=1 or not world.Game or not world.GRI
                or world.Game.GameReplicationInfo!=world.GRI or world.Game.NumPlayers!=0
                or world.Game.MaxPlayers!=1 or len(world.GRI.PRIArray) or len(world.PreparingLevelNames)
                or not len(world.StreamingLevels) or not world.GRI.MissionTracker):return
        tracker=world.GRI.MissionTracker
        if (tracker.WorldInfo!=world or tracker.bDeleteMe or len(tracker.MissionList)!=287
                or str(world.Game.Class.Name)!='WillowCoopGameInfo'):return
        # An early WorldInfo callback can expose the full list before the
        # tracker accepts any journal data. Keep the ordinary timer fallback.
        if iw_get(tracker,'bDataValidated') is not True:
            if not self.waited:
                self.waited=True
                self.log(deferred=event,actor=str(obj.Class.Name)[:64],validated=False)
            return
        engine=self.sdk.find_object('WillowGame.WillowGameEngine','Transient.WillowGameEngine_0')
        if len(engine.GamePlayers) or len(engine.DLCManager.InstalledContent)!=36:return
        # Set the latch before reading more objects. Mission startup may create actors.
        self.done=True
        if any(m is None for m in self.seed.locate(tracker)):
            self.stop('unresolved')
            return
        self.log(start=event,seconds=round(world.TimeSeconds,3),observers=self.observers,
                 actor=str(obj.Class.Name)[:64],validated=iw_scalar(tracker.bDataValidated))
        self.seed.poll(world,engine,early=True)
        self.log(applied=self.seed.verified,observers=self.observers)

    def check(self,world,engine):
        if (self.track.ended or int(world.NetMode)!=1 or len(engine.GamePlayers)
                or not iw_interlude(world)):return
        phase='guest' if self.track.entered else 'empty'
        if phase in self.seen or world.Game.NumPlayers!=int(phase=='guest'):return
        self.seen.add(phase)
        tracker=world.GRI.MissionTracker
        levels=[]
        for item in world.StreamingLevels:
            if item is None:continue
            levels.append(dict(level=str(item.PackageName)[:48],loaded=item.LoadedLevel is not None,
                visible=iw_scalar(iw_get(item,'bIsVisible')),wanted=iw_scalar(iw_get(item,'bShouldBeVisible'))))
        self.log(phase=phase,levels=levels,observers=self.observers,
                 directors=iw_length(tracker,'MissionDirectors'),watchers=iw_length(tracker,'MissionObservers'))
        if phase=='empty':
            try:garage_probe(self.sdk,world,self.log)
            except Exception as exc:self.log(garage_error=type(exc).__name__)
        for cls in ('VehicleSpawnStationTerminal','FastTravelStation'):
            try:
                stations=[]
                for obj in self.sdk.find_all('WillowGame.'+cls):
                    if obj.WorldInfo!=world or obj.bDeleteMe:continue
                    stations.append({k:iw_scalar(iw_get(obj,k)) for k in
                         ('bHidden','bEnabled','bIsEnabled','bDisabled','bUsable','bIsUsable','bLocked')})
                self.log(phase=phase,kind=cls,stations=stations[:16])
            except Exception as exc:self.log(station_error=type(exc).__name__)
