"""One-shot application in the empty world. Only observe after a guest joins."""

if __name__=='world_seed':
    from init_watch import iw_interlude,iw_route,iw_get,iw_names,iw_scalar,iw_call,iw_func


class WorldSeed:
    def __init__(self,sdk,watch,projection,target='Glacial_P'):
        if target not in ('Glacial_P','Interlude_P'):
            raise ValueError('Unsupported reference map')
        self.target=target.lower()
        self.sdk=sdk
        self.watch=watch
        self.seed=projection
        self.complete=projection.get('complete') is True
        if self.complete:
            rows=projection['missions']
            if (projection['mode']!=2 or projection['active'] is not None or len(rows)!=287
                    or len({r['name'].lower() for r in rows})!=287
                    or any(r['status']!=4 or not isinstance(r['subsets'],list) for r in rows)):
                raise ValueError('Invalid completed journal')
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
        if self.complete:
            # Every definition must be part of this world's own tracker.
            found=[definitions.get(m['name'].lower()) for m in self.seed['missions']]
            missing=[i for i,d in enumerate(found) if d is None]
            if missing:
                self.log(definitions=len(definitions),missing_count=len(missing),missing_indices=missing[:5])
            return found
        for row in self.seed['missions']:
            key=row['name'].lower()
            if key not in definitions:
                try:
                    obj=self.sdk.find_object('WillowGame.MissionDefinition',row['name'])
                    if iw_route(obj).lower()==key:definitions[key]=obj
                except Exception:pass
        return [definitions.get(m['name'].lower()) for m in self.seed['missions']]

    def subset_schema(self,tracker):
        """Check the nested array against the active set type before assigning objects."""
        try:
            fn=iw_func(tracker,'InitializeWorldMissionState')
            prop,=[p for p in fn._properties() if str(p.Name)=='InMissionList']
            fields={str(p.Name):p for p in prop.Inner.Struct._properties()}
            active=fields['ActiveObjectiveSet']
            sub=fields['SubObjectiveSets'].Inner
            kind=str(sub.Class.Name)
            route=iw_route(iw_get(sub,'PropertyClass'))
            self.log(subset_type=kind,subset_class=route,active_class=iw_route(active.PropertyClass))
            return (kind=='ObjectProperty' and bool(route) and route==iw_route(active.PropertyClass))
        except Exception as exc:
            self.log(subset_schema_error=type(exc).__name__)
            return False

    @staticmethod
    def subsets(mission,row):
        groups=mission.ObjectiveSetDefs
        indexes=row['subsets']
        if len(set(indexes))!=len(indexes) or any(
                type(i) is not int or not 0<=i<len(groups) or groups[i] is None for i in indexes):
            raise ValueError('Invalid subobjective set')
        return [groups[i] for i in indexes]

    def snapshot(self,gri,tracker):
        defs=self.locate(tracker)
        matches=0
        stages=0
        sets=0
        progress=0
        subsets=0
        mission_levels=[]
        differs=[]
        # Index a single view of the list. Repeated SDK scans are costly on a
        # complete campaign, particularly during guest observations.
        entries={}
        for item in tracker.MissionList:
            obj=iw_get(item,'MissionDef',iw_get(item,'Mission'))
            if obj is not None:entries[iw_route(obj).lower()]=item
        mismatches=[]
        for i,(row,mission) in enumerate(zip(self.seed['missions'],defs)):
            if mission is None:continue
            if row['status']==1:
                region=iw_get(mission,'GameStageRegion')
                mission_levels.append([row['stage'],iw_scalar(iw_get(mission,'GameStage')),
                    iw_scalar(iw_get(region,'GameStage')),iw_scalar(iw_get(mission,'bGameStageLocked'))])
            status=int(tracker.GetMissionStatus(mission))
            if status==row['status']:matches+=1
            actual=iw_scalar(iw_get(mission,'GameStage'))
            if actual==row['stage']:stages+=1
            else:differs.append([row['stage'],actual])
            item=entries.get(row['name'].lower())
            if item is not None and iw_get(item,'MissionDef',iw_get(item,'Mission'))==mission:
                try:
                    same_progress=list(item.ObjectivesProgress)==row['progress']
                    if same_progress:progress+=1
                    target=None if row['index']==-1 else mission.ObjectiveSetDefs[row['index']]
                    if item.ActiveObjectiveSet==target:sets+=1
                    if self.complete:
                        same_subsets=list(item.SubObjectiveSets)==self.subsets(mission,row)
                        if same_subsets:subsets+=1
                        if (not same_subsets or not same_progress or item.ActiveObjectiveSet!=target
                                or status!=4) and len(mismatches)<5:
                            mismatches.append([i,status,same_progress,item.ActiveObjectiveSet==target,same_subsets])
                except Exception as exc:
                    if self.complete and len(mismatches)<5:mismatches.append([i,type(exc).__name__])
        mode=int(gri.GetCurrPlaythrough())
        self.verified=bool(self.accepted and mode==self.seed['mode'] and
                           progress==sets==matches==len(defs) and matches>0)
        active=tracker.GetActiveMission()
        field=iw_get(tracker,'ActiveMission',False)
        extra={}
        if self.complete:
            no_active=active is None and field is None
            self.verified=bool(self.verified and subsets==stages==len(defs)==len(tracker.MissionList)
                               and no_active and iw_get(tracker,'bDataValidated') is True)
            extra=dict(no_active=no_active,subsets=subsets,complete=True,mismatches=mismatches)
            differs=differs[:5]
        selected=(self.seed['active'] or '').lower()
        self.log(mode=mode,resolved=sum(x is not None for x in defs),journal_matches=self.verified,
                 statuses=matches,stages=stages,sets=sets,progress=progress,
                 active_levels=mission_levels,level_changes=differs,
                 selected_field=bool(selected and iw_route(field).lower()==selected),
                 selected=bool(selected and iw_route(active).lower()==selected),**extra)
        return defs

    def apply(self,gri,tracker,*,inherited_mode=False):
        self.stage='baseline'
        if self.complete:
            self.accepted=self.verified=False
            if (len(tracker.MissionList)!=287 or iw_get(tracker,'ActiveMission',False) is not None
                    or iw_get(tracker,'bDataValidated') is not False):
                self.log(skipped='nonempty')
                return
        self.describe(tracker)
        definitions=self.snapshot(gri,tracker)
        if (int(gri.GetCurrPlaythrough())!=(self.seed['mode'] if inherited_mode else 0)
                or tracker.GetActiveMission() is not None
                or (inherited_mode and iw_get(tracker,'bDataValidated') is not False)):
            self.log(skipped='nonempty')
            return
        if any(d is None for d in definitions):return
        self.stage='prepare'
        if self.complete and not self.subset_schema(tracker):
            self.log(skipped='subset_schema')
            return
        statuses=[]
        selected=None
        for i,(mission,row) in enumerate(zip(definitions,self.seed['missions'])):
            self.index=i
            if str(mission.Class.Name)!='MissionDefinition':raise ValueError('Unexpected class')
            if (len(mission.ObjectiveDefs)!=len(row['progress']) or not -1<=row['index']<len(mission.ObjectiveSetDefs)
                    or self.complete and row['index']>=0 and mission.ObjectiveSetDefs[row['index']] is None):
                self.log(inconsistent=i,defs=len(mission.ObjectiveDefs),sets=len(mission.ObjectiveSetDefs))
                return
            entry=self.structure()
            entry.MissionDef=mission
            entry.Status=row['status']
            entry.GameStage=row['stage']
            entry.ObjectivesProgress=row['progress']
            if row['index']>=0:entry.ActiveObjectiveSet=mission.ObjectiveSetDefs[row['index']]
            if self.complete and row['subsets']:
                try:entry.SubObjectiveSets=self.subsets(mission,row)
                except Exception as exc:
                    self.log(inconsistent=i,subset_error=type(exc).__name__)
                    return
            entry.bNeedsRewards=False
            entry.bHeardKickoff=row['heard']
            statuses.append(entry)
            if row['name']==self.seed['active']:selected=mission
        if not statuses or (selected is None and not self.complete):return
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
        if ok and selected is not None and int(tracker.GetMissionStatus(selected))==1 and tracker.GetActiveMission()!=selected:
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
