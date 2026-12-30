"""One-shot application in the empty world. Only observe after a guest joins."""

if __name__=='world_seed':
    from init_watch import iw_interlude,iw_route,iw_get,iw_names,iw_scalar,iw_call


class WorldSeed:
    def __init__(self,sdk,watch,projection,target='Glacial_P'):
        if target not in ('Glacial_P','Interlude_P'):
            raise ValueError('Unsupported reference map')
        self.target=target.lower()
        self.sdk=sdk
        self.watch=watch
        self.seed=projection
        self.attempted=False
        self.stage='precheck'
        self.recheck=None
        self.started=None
        self.verified=False
        self.accepted=False
        self.join_time=None
        self.measured=0

    def log(self,**values):
        name='loader_'+self.stage if getattr(self,'staging',False) else self.stage
        self.watch.log(bootstrap=name,**values)

    def structure(self):
        for kind in ('WillowGame.IMission:MissionStatusPlayerData','WillowGame.IMission.MissionStatusPlayerData'):
            try:return self.sdk.make_struct(kind)
            except Exception:pass
        raise ValueError('Missing status struct')

    def describe(self,tracker):
        sample=tracker.MissionList[0]
        self.log(entry_fields=iw_names(sample)[:30])
        try:
            meta=self.sdk.find_class('WillowGame.MissionDefinition').ClassDefaultObject
            self.log(definition=[k for k in iw_names(meta) if any(s in k.lower() for s in ('stage','region','level'))][:38])
        except Exception:pass

    def locate(self,tracker):
        definitions={}
        for item in tracker.MissionList:
            mission=iw_get(item,'MissionDef',iw_get(item,'Mission'))
            if mission is not None:definitions[iw_route(mission).lower()]=mission
        for row in self.seed['missions']:
            key=row['name'].lower()
            if key not in definitions:
                try:
                    obj=self.sdk.find_object('WillowGame.MissionDefinition',row['name'])
                    if iw_route(obj).lower()==key:definitions[key]=obj
                except Exception:pass
        return [definitions.get(m['name'].lower()) for m in self.seed['missions']]

    def snapshot(self,gri,tracker):
        defs=self.locate(tracker)
        matches=0
        stages=0
        sets=0
        progress=0
        mission_levels=[]
        differs=[]
        for row,mission in zip(self.seed['missions'],defs):
            if mission is None:continue
            if row['status']==1:
                region=iw_get(mission,'GameStageRegion')
                mission_levels.append([row['stage'],iw_scalar(iw_get(mission,'GameStage')),
                    iw_scalar(iw_get(region,'GameStage')),iw_scalar(iw_get(mission,'bGameStageLocked'))])
            if int(tracker.GetMissionStatus(mission))==row['status']:matches+=1
            actual=iw_scalar(iw_get(mission,'GameStage'))
            if actual==row['stage']:stages+=1
            else:differs.append([row['stage'],actual])
            for item in tracker.MissionList:
                if iw_get(item,'MissionDef',iw_get(item,'Mission'))!=mission:continue
                try:
                    if list(item.ObjectivesProgress)==row['progress']:progress+=1
                    target=None if row['index']==-1 else mission.ObjectiveSetDefs[row['index']]
                    if item.ActiveObjectiveSet==target:sets+=1
                except Exception:pass
                break
        mode=int(gri.GetCurrPlaythrough())
        self.verified=bool(self.accepted and mode==self.seed['mode'] and
                           progress==sets==matches==len(defs) and matches>0)
        self.log(mode=mode,resolved=sum(x is not None for x in defs),journal_matches=self.verified,
                 statuses=matches,stages=stages,sets=sets,progress=progress,
                 active_levels=mission_levels,level_changes=differs,
                 selected_field=iw_route(iw_get(tracker,'ActiveMission')).lower()==self.seed['active'].lower(),
                 selected=iw_route(tracker.GetActiveMission()).lower()==self.seed['active'].lower())
        return defs

    def apply(self,gri,tracker,*,inherited_mode=False):
        self.stage='baseline'
        self.describe(tracker)
        definitions=self.snapshot(gri,tracker)
        if (int(gri.GetCurrPlaythrough())!=(self.seed['mode'] if inherited_mode else 0)
                or tracker.GetActiveMission() is not None
                or (inherited_mode and iw_get(tracker,'bDataValidated') is not False)):
            self.log(skipped='nonempty')
            return
        if any(d is None for d in definitions):return
        self.stage='prepare'
        statuses=[]
        selected=None
        for i,(mission,row) in enumerate(zip(definitions,self.seed['missions'])):
            self.index=i
            if str(mission.Class.Name)!='MissionDefinition':raise ValueError('Unexpected class')
            if len(mission.ObjectiveDefs)!=len(row['progress']) or row['index']>=len(mission.ObjectiveSetDefs):
                self.log(inconsistent=i,defs=len(mission.ObjectiveDefs),sets=len(mission.ObjectiveSetDefs))
                return
            entry=self.structure()
            entry.MissionDef=mission
            entry.Status=row['status']
            entry.GameStage=row['stage']
            entry.ObjectivesProgress=row['progress']
            if row['index']>=0:entry.ActiveObjectiveSet=mission.ObjectiveSetDefs[row['index']]
            entry.bNeedsRewards=False
            entry.bHeardKickoff=row['heard']
            statuses.append(entry)
            if row['name']==self.seed['active']:selected=mission
        if not statuses or selected is None:return
        self.stage='mode'
        self.log(request=self.seed['mode'],reference_level=self.seed['level'])
        if not inherited_mode:gri.SetCurrentPlaythrough(None,self.seed['mode'])
        mode=int(gri.GetCurrPlaythrough())
        self.log(mode=mode,inherited=inherited_mode,validated=iw_scalar(iw_get(tracker,'bDataValidated')))
        if mode!=self.seed['mode']:return
        self.stage='journal'
        self.log(request=len(statuses))
        ok=tracker.InitializeWorldMissionState(statuses,[],None)
        self.accepted=bool(ok)
        self.log(accepted=bool(ok))
        if ok and int(tracker.GetMissionStatus(selected))==1 and tracker.GetActiveMission()!=selected:
            self.stage='tracked'
            self.log(request=True)
            tracker.SetActiveMission(selected,True,None)
        self.stage='readback'
        self.snapshot(gri,tracker)

    def poll(self,world,engine,early=False):
        if (self.attempted and self.recheck is None and self.accepted and self.measured<3
                and (iw_route(world).split('.')[0].lower()==self.target
                     or self.target=='interlude_p' and iw_interlude(world)) and int(world.NetMode)==1
                and not len(engine.GamePlayers) and world.Game.NumPlayers==1 and world.Game.MaxPlayers==1
                and not len(world.PreparingLevelNames) and world.GRI and world.GRI.MissionTracker):
            if self.join_time is None:self.join_time=world.TimeSeconds
            if world.TimeSeconds-self.join_time>=(3,15,45)[self.measured]:
                self.measured+=1
                self.stage='guest_check'
                try:
                    self.log(guest_events=dict(self.watch.guest_counts))
                    self.snapshot(world.GRI,world.GRI.MissionTracker)
                    self.world_levels(world)
                except Exception as exc:self.log(error=type(exc).__name__)
            return
        if self.attempted and self.recheck is None:return
        if (iw_route(world).split('.')[0].lower()!=self.target or int(world.NetMode)!=1
                or len(engine.GamePlayers)!=0 or world.Game.NumPlayers!=0 or world.Game.MaxPlayers!=1
                or len(world.PreparingLevelNames) or not len(world.StreamingLevels) or not world.GRI
                or len(world.GRI.PRIArray) or not world.GRI.MissionTracker):
            return
        if self.started is None:self.started=world.TimeSeconds
        if not early and world.TimeSeconds-self.started<3:return
        gri=world.GRI
        tracker=gri.MissionTracker
        if not self.attempted:
            self.attempted=True
            try:
                if (not engine.DLCManager.HasCompatibilityData() or engine.DLCManager.NeedsCompatibilityPack()
                        or len(engine.DLCManager.RejectedContent) or not len(tracker.MissionList)):
                    self.log(skipped='content')
                    return
                for cls in ('WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'):
                    if any(not str(x.Name).startswith('Default__') for x in self.sdk.find_all(cls)):
                        self.log(skipped='player')
                        return
                self.apply(gri,tracker)
            except Exception as exc:
                self.log(error=type(exc).__name__,index=getattr(self,'index',None))
            self.recheck=world.TimeSeconds+9
        elif world.TimeSeconds>=self.recheck:
            self.recheck=None
            self.stage='retained'
            try:
                self.snapshot(gri,tracker)
                self.world_levels(world)
            except Exception as exc:self.log(error=type(exc).__name__)

    def world_levels(self,world):
        counts={}
        pawn=iw_get(world,'PawnList')
        for _ in range(128):
            if pawn is None:break
            if str(pawn.Class.Name)=='WillowAIPawn':
                stage=iw_scalar(iw_call(pawn,'GetGameStage'))
                key=str(stage) if stage is not None else 'unknown'
                counts[key]=counts.get(key,0)+1
            pawn=iw_get(pawn,'NextPawn')
        self.log(ai_stages=counts)
        for name,obj in [('game',world.Game),('gri',world.GRI),('world',world)]:
            keys=[k for k in iw_names(obj) if any(s in k.lower() for s in ('gamestage','playerlevel','playerexperience','highestlevel','experiencelevel','worldlevel'))]
            self.log(owner=name,values={k:iw_scalar(iw_get(obj,k)) for k in keys[:25]})
        for cls in ('WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'):
            self.log(objects=cls,count=sum(not str(x.Name).startswith('Default__') for x in self.sdk.find_all(cls)))
