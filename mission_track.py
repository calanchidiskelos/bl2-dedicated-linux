"""Dedicated lab. Select an existing objective set, never grant mission progress."""
import json
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_route, iw_get, iw_func, iw_params, iw_names
    from join_flow import jf_matches, jf_empty
    from play_probe import gp_guest


class MissionTrack:
    def __init__(self,path,watch,seed):
        self.path=path
        self.watch=watch
        self.seed=seed
        self.sdk=watch.sdk
        self.ended=False
        self.attempted=False
        self.ready=False
        self.lines=0
        self.previous=None
        self.entered=False
        self.requests=0
        self.last=0
        self.bound=False
        self.ids={r['name'].lower():i for i,r in enumerate(seed.seed['missions'])}
        self.complete=seed.seed.get('complete') is True
        if self.complete:
            if (seed.seed['active'] is not None or len(self.ids)!=287 or len(seed.seed['missions'])!=287
                    or any(row['status']!=4 for row in seed.seed['missions'])):
                raise ValueError('Inconsistent completed journal')
            self.saved=None
        else:self.saved=self.ids[seed.seed['active'].lower()]

    def log(self,**row):
        if self.lines>=180:return
        self.lines+=1
        row['t']=round(time.monotonic()-self.watch.start,4)
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')

    def fail(self,exc):
        if not self.ended:
            self.ended=True
            self.log(error=type(exc).__name__)

    def inspect(self,tracker):
        for cls in ('MissionTracker','WillowPlayerController','WillowPlayerReplicationInfo','WillowGameReplicationInfo'):
            obj=self.sdk.find_class('WillowGame.'+cls).ClassDefaultObject
            fields=[]
            methods={}
            for name in iw_names(obj):
                if not any(w in name.lower() for w in ('mission','objective','replicatedevent','netupdate','netdirty')):continue
                fn=iw_func(obj,name)
                if fn is None:fields.append(name)
                elif any(w in name.lower() for w in ('activemission','objectiveschanged','missionobjective','replicatedevent','netupdate','missiondata','missiontrack','client')):
                    methods[name]=[iw_params(fn),iw_get(fn,'FunctionFlags')]
            self.log(schema=cls,fields=fields,methods=methods)
            if cls=='WillowPlayerController':
                for name in ('ClientReceiveMissionActiveObjectiveSet','ClientUpdateUIMissionList',
                             'ClientReceiveMissionData','ClientReceiveMissionObjective'):
                    fn=iw_func(obj,name)
                    if fn is None:continue
                    info=[]
                    for p in fn._properties():
                        if int(p.PropertyFlags)&128:
                            info.append(dict(name=str(p.Name),kind=str(p.Class.Name),
                                             target=iw_route(iw_get(p,'PropertyClass')),
                                             structure=iw_route(iw_get(p,'Struct'))))
                    self.log(notification=name,parameters=info)
        try:
            self.log(properties=[[str(p.Name),str(p.Class.Name),int(p.PropertyFlags)] for p in tracker.Class._properties()
                       if str(p.Name) in ('ActiveMission','MissionList','bDataValidated','ObjectiveUpdates','MissionSetData')])
        except Exception as exc:self.log(meta_error=type(exc).__name__)

    def index(self,mission):
        if mission is None:return None
        return self.ids.get(iw_route(mission).lower(),-1)

    def read(self,tracker):
        return dict(field=self.index(tracker.ActiveMission),getter=self.index(tracker.GetActiveMission()))

    def observe(self,tracker,phase):
        """Only report counters and set indices for missions in progress in this save."""
        state=self.read(tracker)
        if self.complete:
            if state!=self.previous or phase!='poll':
                self.log(phase=phase,complete=True,state=state,missions=[],changes=[])
                self.previous=state
            return
        missions=[]
        for item in tracker.MissionList:
            m=item.MissionDef
            idx=self.index(m)
            if idx is None or idx<0 or self.seed.seed['missions'][idx]['status']!=1:continue
            group=item.ActiveObjectiveSet
            groups=list(m.ObjectiveSetDefs)
            counters=list(item.ObjectivesProgress)
            if len(counters)>255:continue
            missions.append(dict(idx=idx,status=int(tracker.GetMissionStatus(m)),
                group=groups.index(group) if group in groups else None,progress=counters,
                active=[i for i,o in enumerate(m.ObjectiveDefs) if o is not None
                        and tracker.IsMissionObjectiveActive(o)]))
        current=dict(state=state,missions=sorted(missions,key=lambda a:a['idx']))
        if current!=self.previous or phase!='poll':
            self.log(phase=phase,changes=mission_changes(self.previous,current),**current)
            self.previous=current

    def valid(self,tracker,mission):
        idx=self.index(mission)
        if idx is None or idx<0:return False
        ref=self.seed.seed['missions'][idx]
        if (ref['status']!=1 or ref['index']<0 or str(mission.Class.Name)!='MissionDefinition'
                or int(tracker.GetMissionStatus(mission))!=1 or tracker.bDataValidated is not True
                or tracker.IsMissionBlocked(mission) or tracker.IsMissionFiltered(mission)):return False
        matches=[row for row in tracker.MissionList if row.MissionDef==mission]
        return (len(matches)==1 and matches[0].ActiveObjectiveSet is not None
                and matches[0].ActiveObjectiveSet in list(mission.ObjectiveSetDefs))

    def bind(self):
        if self.complete:return False
        obj=self.sdk.find_class('WillowGame.WillowPlayerController').ClassDefaultObject
        fn=iw_func(obj,'ServerSetActiveMission')
        path='WillowGame.WillowPlayerController:ServerSetActiveMission'
        if (iw_route(fn)!=path or iw_params(fn)!=['Mission'] or
                iw_get(fn,'FunctionFlags')!=2228418):return False
        api=self.sdk.hooks
        identity='bl2_mission.request'
        api.add_hook(path,api.Type.POST,identity,self.request)
        return api.has_hook(path,api.Type.POST,identity) is True

    def player(self,world,engine):
        if (self.ended or not self.ready or (not self.complete and not self.bound) or not jf_matches(world,4)
                or not self.watch.guest_counts.get('ApplyInventorySaveGameData')
                or not self.watch.guest_counts.get('ClientValidateMissionData')
                or int(world.GRI.GetCurrPlaythrough())!=2):return
        pc=gp_guest(world,engine)
        if (pc is not None and pc.PlayerReplicationInfo.bSaveGameLoaded is True
                and pc.Pawn is not None and pc.Pawn.Controller==pc and not pc.Pawn.bDeleteMe
                and pc.Pawn.WorldInfo==world and not iw_get(pc,'bReturningToMenu')):
            return pc

    def sync(self,pc,tracker):
        # Ask the engine to refresh the tracker for this remote controller only.
        fn=iw_func(pc,'ForceSingleNetUpdateFor')
        if (iw_route(fn)=='Engine.PlayerController:ForceSingleNetUpdateFor'
                and iw_params(fn)==['Target']):
            pc.ForceSingleNetUpdateFor(tracker)
            return 'single'
        if all(type(iw_get(tracker,k)) is bool for k in ('bNetDirty','bForceNetUpdate')):
            tracker.bNetDirty=True
            tracker.bForceNetUpdate=True
            return 'tracker'
        return 'initial_only'

    def select(self,pc,mission,reason):
        if self.complete:return
        tracker=pc.WorldInfo.GRI.MissionTracker
        idx=self.index(mission)
        before=self.read(tracker)
        if (not self.valid(tracker,mission) or before['getter']!=before['field']
                or before['getter']==-1 or (reason=='entry' and before['getter'] not in (None,idx))):
            self.log(ignored=reason,requested=idx,before=before)
            return
        if before['field']!=idx:
            tracker.ActiveMission=mission
        state=self.read(tracker)
        if state!=dict(field=idx,getter=idx):
            raise ValueError('Mission readback failed')
        self.log(selection=reason,requested=idx,before=before,state=state,sync=self.sync(pc,tracker))

    def request(self,pc,args,_ret,_fn):
        # Observe the real request *after* normal game processing. Never replay it.
        if self.complete or self.ended or not self.ready or self.requests>=40:return
        try:
            engine=self.sdk.find_object('WillowGame.WillowGameEngine','Transient.WillowGameEngine_0')
            if self.player(pc.WorldInfo,engine)!=pc:return
            self.requests+=1
            self.select(pc,args.Mission,'guest')
        except Exception as exc:self.fail(exc)

    def finish(self,world,engine):
        if self.entered and self.player(world,engine) is not None:
            self.observe(world.GRI.MissionTracker,'before_logout')
        self.ended=True

    def completed_check(self,world,tracker):
        """Check twice in the empty world without selecting a repeatable mission."""
        if self.attempted and world.TimeSeconds<self.recheck:return
        state=self.read(tracker)
        ok=(state==dict(field=None,getter=None) and tracker.bDataValidated is True
            and len(tracker.MissionList)==len(self.ids) and not self.bound)
        if ok:
            completed={self.index(row.MissionDef) for row in tracker.MissionList
                       if row.MissionDef is not None and int(tracker.GetMissionStatus(row.MissionDef))==4}
            ok=completed==set(self.ids.values())
        if not self.attempted:
            self.attempted=True
            self.log(before=state,saved=None,complete=True)
            if not ok:return self.fail(ValueError('Invalid completed journal'))
            self.recheck=world.TimeSeconds+4
            return
        self.ready=ok
        self.ended=not ok
        self.log(retained=state,ready=ok,bound=self.bound,complete=True)

    def poll(self,world,engine,flow):
        if self.ended or not flow.done:return
        if self.ready:
            if world.Game.NumPlayers!=1 or world.TimeSeconds<self.last+2:return
            pc=self.player(world,engine)
            if pc is None:return
            self.last=world.TimeSeconds
            tracker=world.GRI.MissionTracker
            if not self.entered:
                self.entered=True
                if not self.complete and not self.requests:self.select(pc,self.seed.locate(tracker)[self.saved],'entry')
                self.observe(tracker,'entry')
            else:self.observe(tracker,'poll')
            return
        if not jf_matches(world,2) or not jf_empty(world,engine,self.seed,self.sdk):return
        tracker=world.GRI.MissionTracker
        if self.complete:return self.completed_check(world,tracker)
        if not self.attempted:
            self.attempted=True
            self.inspect(tracker)
            self.bound=self.bind()
            if not self.bound:raise ValueError('Guest observer missing')
            mission=self.seed.locate(tracker)[self.saved]
            for m,r in zip(self.seed.locate(tracker),self.seed.seed['missions']):
                if r['status']==1:
                    self.log(objectives=[str(o.Name)[:72] for o in m.ObjectiveDefs
                                         if o is not None and tracker.IsMissionObjectiveActive(o)])
                    self.log(candidate=self.index(m),status=int(tracker.GetMissionStatus(m)),
                             blocked=bool(tracker.IsMissionBlocked(m)),filtered=bool(tracker.IsMissionFiltered(m)),
                             validated=bool(tracker.bDataValidated),eligible=self.valid(tracker,m))
            before=self.read(tracker)
            self.log(before=before,saved=self.saved)
            if before==dict(field=None,getter=None) and self.valid(tracker,mission):
                tracker.ActiveMission=mission
                self.log(assigned=self.read(tracker))
            self.recheck=world.TimeSeconds+4
        elif world.TimeSeconds>=self.recheck:
            self.ready=self.read(tracker)==dict(field=self.saved,getter=self.saved)
            self.ended=not self.ready
            self.observe(tracker,'empty')
            self.log(retained=self.read(tracker),ready=self.ready,bound=self.bound)


def mission_changes(previous,current):
    """Keep selection/visibility distinct from a change in the world's journal."""
    if previous is None:return []
    before={r['idx']:r for r in previous['missions']}
    changes=[]
    for row in current['missions']:
        idx=row['idx']
        old=before.get(idx)
        if old is None or len(row['progress'])!=len(old['progress']):continue
        counters=[i for i,(a,b) in enumerate(zip(old['progress'],row['progress'])) if a!=b]
        group=old['group']!=row['group'] and None not in (old['group'],row['group'])
        if counters or group or old['status']!=row['status']:
            changes.append(dict(idx=idx,counters=counters,group_changed=group,
                                status_changed=old['status']!=row['status']))
    return changes
