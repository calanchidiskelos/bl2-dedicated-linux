"""One checked map change, on the game thread of a private empty BL2 server."""
import json
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_start_pair,iw_get,iw_scalar,iw_length,iw_call,iw_func,iw_route,iw_names,iw_params
    from compare_init import ci_package


def lt_empty(world,engine,seed,package):
    if (ci_package(world)!=package or world.NetMode!=1 or len(engine.GamePlayers)
            or world.Game.NumPlayers!=0 or world.Game.MaxPlayers!=1
            or str(world.Game.Class.Name)!='WillowCoopGameInfo'
            or seed.target!='interlude_p' or seed.seed['mode']!=2
            or len(seed.seed['missions'])!=(287 if seed.seed.get('complete') is True else 16)
            or world.GRI is None or world.Game.GameReplicationInfo!=world.GRI
            or world.GRI.OverpowerLevelModifier!=0 or len(world.GRI.PRIArray)):
        return False
    tracker=world.GRI.MissionTracker
    dlc=engine.DLCManager
    if (not tracker or tracker.WorldInfo!=world or tracker.bDeleteMe or len(tracker.MissionList)!=287
            or len(dlc.InstalledContent)!=36 or len(dlc.RejectedContent) or dlc.bDlcEnumOutstanding
            or len(engine.DLCEnumerator.NamedDLCCompatibilityBundles)!=21 or not dlc.HasCompatibilityData()
            or dlc.NeedsCompatibilityPack()):return False
    return all(not any(not str(obj.Name).startswith('Default__') for obj in seed.sdk.find_all(cls))
               for cls in ('WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'))


def lt_stations(gri,names,emit,apply,sdk,complete=False):
    """Local empty trial only. Never clear a list or travel to the station."""
    wanted={x.casefold() for x in names}
    if not 1<=len(wanted)==len(names)<=128 or 'interlude' not in wanted:return False
    if complete and (len(names)!=73 or 'sanctuary' not in wanted):return False
    fn=iw_func(gri,'AddFastTravelLocation')
    args=[(str(p.Name),str(p.Class.Name)) for p in fn._properties() if int(p.PropertyFlags)&128]
    def read():
        return [str(x).casefold() for x in gri.FastTravelLocations]
    def snapshot(phase):
        found=read()
        bits=iw_get(gri,'FastTravelLocationsBitfield')
        counts=dict(entries=len(found),matches=len(set(found)&wanted),expected=len(wanted),
                    extra=len(set(found)-wanted),bytes=iw_length(gri,'FastTravelLocationsBitfield'))
        try:counts['bits']=sum(int(x).bit_count() for x in bits)
        except Exception:pass
        emit(stations=phase,**counts)
        return found
    schema={}
    try:
        for p in list(gri.Class._properties())+list(fn._properties()):
            if str(p.Name) not in ('FastTravelLocations','FastTravelLocationsBitfield','TravelLocation'):continue
            inner=iw_get(p,'Inner') or p
            schema[str(p.Name)]=[str(inner.Class.Name),iw_route(iw_get(inner,'PropertyClass'))]
    except Exception:pass
    emit(station_api=iw_route(fn),params=args,schema=schema)
    found=snapshot('before' if apply else 'retained')
    if not apply:return set(found)==wanted and len(found)==len(names)
    if (iw_route(fn)!='WillowGame.WillowGameReplicationInfo:AddFastTravelLocation'
            or args!=[('TravelLocation','ObjectProperty')]
            or schema.get('TravelLocation')!=['ObjectProperty','WillowGame.TravelStationDefinition']
            or not set(found)<=wanted
            or len(found)!=len(set(found))):return False
    candidates={key:[] for key in wanted}
    total=0
    for obj in sdk.find_all('WillowGame.FastTravelStationDefinition'):
        if str(obj.Class.Name)!='FastTravelStationDefinition' or str(obj.Name).startswith('Default__'):continue
        total+=1
        key=str(obj.Name).casefold()
        if key in candidates and obj not in candidates[key]:candidates[key].append(obj)
    definitions={}
    base_matches=0
    for key,options in candidates.items():
        base=[o for o in options if iw_route(o).lower().startswith('gd_fasttravelstations.')]
        base_matches+=int(len(base)==1)
        if len(options)>1:
            emit(ambiguous=len(options),sources=[(iw_route(o).rsplit('.',1)[0][:80],
                iw_scalar(iw_get(o,'bSendOnly'))) for o in options[:6]])
            # Only the observed base + Sage pair is disambiguated.
            if (not complete or key=='cliffs') and len(base)==1 and len(options)==2 and any(
                    iw_route(o).casefold()=='gd_sage_fasttravel.'+key for o in options):
                options=base
        if len(options)==1:
            route=iw_route(options[0]).casefold()
            if not base:
                if not complete:emit(unique_source=route.rsplit('.',1)[0][:80],station_key=key)
                # Only this exact package and name were verified on Interlude.
                if complete:
                    if not route.startswith('gd_') or not route.endswith('.'+key):continue
                elif key!='sanctuaryintro' or route!='gd_anemone_fasttravel.sanctuaryintro':continue
            definitions[key]=options[0]
    emit(catalog=total,base_matches=base_matches,resolved_stations=len(definitions),missing=sum(not x for x in candidates.values()),
         send_only=sum(bool(iw_get(x,'bSendOnly')) for x in definitions.values()))
    if complete:
        if (total!=75 or base_matches!=32 or {k for k in candidates if len(candidates[k])>1}!={'cliffs'}
                or sum(iw_get(v,'bSendOnly') is True for v in definitions.values())!=10):
            return False
        emit(packages=sorted({iw_route(obj).rsplit('.',1)[0] for obj in definitions.values()}),
             absent=sorted(wanted-set(definitions)),collisions=sorted(k for k in candidates if len(candidates[k])>1))
        for cls in ('WillowGameReplicationInfo','WillowGameInfo','WillowPlayerController','FastTravelStationDefinition'):
            try:
                obj=sdk.find_class('WillowGame.'+cls).ClassDefaultObject
                emit(travel_api=cls,member={k:iw_params(iw_func(obj,k)) for k in iw_names(obj)
                     if any(s in k.lower() for s in ('travel','teleporter','station','mapchange'))})
            except Exception:pass
        emit(outbound_only=sorted(k for k,v in definitions.items() if iw_get(v,'bSendOnly') is True))
    if set(definitions)!=wanted or (not complete and base_matches<len(wanted)-1):return False
    known=set(found)
    for name in names:
        if name.casefold() in known:continue
        gri.AddFastTravelLocation(definitions[name.casefold()])
        known.add(name.casefold())
        current=read()
        if set(current)!=known or len(current)!=len(known):
            emit(at=len(known),send_only=iw_scalar(iw_get(definitions[name.casefold()],'bSendOnly')))
            snapshot('mismatch')
            return False
    if complete:
        check=iw_func(gri,'IsStationInList')
        props=[p for p in check._properties() if str(p.Name)=='TravelLocation']
        if (iw_route(check)=='WillowGame.WillowGameReplicationInfo:IsStationInList'
                and iw_params(check)==['TravelLocation','ReturnValue'] and len(props)==1
                and str(props[0].Class.Name)=='ObjectProperty'
                and iw_route(iw_get(props[0],'PropertyClass'))=='WillowGame.TravelStationDefinition'):
            emit(registered=sum(gri.IsStationInList(obj) is True for obj in definitions.values()))
        else:emit(lookup=[str(x.Class.Name) for x in props])
    return set(snapshot('after'))==wanted


class LoaderTrial:
    def __init__(self,path,seed,stations=None,*,first_layer=False,defer=False):
        self.stations=stations
        self.complete=seed.seed.get('complete') is True
        self.first_layer=first_layer
        self.defer=defer
        self.held=[]
        self.path=path
        self.seed=seed
        self.prev=None
        self.count=0
        self.phase='waiting'
        self.busy=False
        self.timer=None
        self.failed=False

    def emit(self,**row):
        if self.count>=120:return
        self.count+=1
        row.update(phase=self.phase,t=round(time.monotonic()-self.seed.watch.start,3))
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')

    def stop(self,reason):
        self.failed=True
        self.seed.verified=False
        if self.held:self.release()
        self.emit(error=reason)

    def hold(self,world,requested):
        names={'Interlude_'+x for x in ('Audio','Combat','Dynamic','Skybox','Light','FX')}
        if (len(world.StreamingLevels)!=7 or len(requested)!=6
                or {str(x.PackageName) for x in requested}!=names):
            raise ValueError('Unexpected map')
        targets=[x for x in requested if str(x.PackageName) in ('Interlude_Combat','Interlude_Dynamic')]
        if any(x.bShouldBeLoaded is not True or x.bIsVisible is not False or
                x.bIsRequestingUnloadAndRemoval is not False or x.LoadedLevel is not None
                or x.bShouldBeVisible is not True for x in targets):
            raise ValueError('Streaming already started')
        self.since=time.monotonic()
        for layer in targets:
            self.held.append(layer)
            layer.bShouldBeVisible=False
        self.emit(deferred=len(self.held))

    def release(self):
        restored=0
        for layer in self.held:
            try:
                layer.bShouldBeVisible=True
                if layer.bShouldBeVisible is True:restored+=1
            except Exception:pass
        self.held=[]
        self.emit(released=restored)
        if restored!=2:raise ValueError('Failed to restore layer requests')

    def poll(self,world,engine,event):
        if self.failed or self.busy or self.phase=='retained':return
        package=ci_package(world)
        if package not in ('loader','interlude_p'):return
        self.busy=True
        try:self.advance(world,engine,event,package)
        except Exception as exc:self.stop(type(exc).__name__)
        finally:self.busy=False

    def advance(self,world,engine,event,package):
        if world.NetMode!=1 or len(engine.GamePlayers) or world.Game.MaxPlayers!=1 or world.Game.NumPlayers:
            return self.stop('role')
        tracker=iw_get(world.GRI,'MissionTracker')
        state=dict(world=package,players=world.Game.NumPlayers,game=str(world.Game.Class.Name),
                   level=ci_package(world.CommittedPersistentLevel),
                   preparing=iw_length(world,'PreparingLevelNames'),streaming=iw_length(world,'StreamingLevels'),
                   startup=iw_scalar(iw_get(world,'bStartup')),begun=iw_scalar(iw_get(world,'bBegunPlay')),
                   travelling=iw_call(world,'IsInSeamlessTravel'),
                   validated=iw_scalar(iw_get(tracker,'bDataValidated')),
                   missions=iw_length(tracker,'MissionList'),**iw_start_pair(world))
        if state!=self.prev:
            self.prev=state
            self.emit(state=state,event=event)
        if tracker is None:return
        seed=self.seed
        if package=='loader':
            if self.phase!='waiting' or not event.endswith(':Timer'):return
            if (world.CommittedPersistentLevel is not None or len(world.PreparingLevelNames)
                    or len(world.StreamingLevels) or world.IsPreparingMapChange()
                    or iw_call(world,'IsInSeamlessTravel') is not False
                    or not lt_empty(world,engine,seed,package)):return
            if (int(world.GRI.GetCurrPlaythrough())!=0 or tracker.GetActiveMission() is not None
                    or any(x is None for x in seed.locate(tracker))):
                self.emit(unresolved=sum(x is None for x in seed.locate(tracker)))
                return self.stop('journal_source')
            self.phase='journal'
            self.emit(ready=True,validated_before=iw_scalar(tracker.bDataValidated))
            # The intermediate world owns its own tracker. Do not mix its
            # readback into the proof for the playable world.
            seed.staging=True
            try:seed.apply(world.GRI,tracker)
            finally:seed.staging=False
            self.emit(verified=seed.verified,accepted=seed.accepted,validated=iw_scalar(tracker.bDataValidated))
            if not (seed.verified and seed.accepted and tracker.bDataValidated and lt_empty(world,engine,seed,package)
                    and int(world.GRI.GetCurrPlaythrough())==2):
                return self.stop('journal')
            self.phase='travel'
            self.emit(request='ServerTravel')
            world.ServerTravel('Interlude_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
            return
        if self.phase not in ('travel','mapped'):return self.stop('missing_loader')
        if len(world.PreparingLevelNames) or not len(world.StreamingLevels):return
        if self.phase=='travel':
            # The persistent actors can run PostBeginPlay while the previous
            # world is still travelling. Its successor rejects the journal then.
            if (state['startup'] is not False or state['begun'] is not True
                    or state['travelling'] is not False):return
            # A completed travel can still have pending sublevels. Observe the
            # ones requested by this map, ignoring e.g. the disabled physics layer.
            requested=[x for x in world.StreamingLevels if iw_get(x,'bShouldBeVisible') is True]
            loaded=sum(iw_get(x,'LoadedLevel') is not None for x in requested)
            visible=sum(iw_get(x,'bIsVisible') is True for x in requested)
            layers=(len(requested),loaded,visible)
            if layers!=getattr(self,'layers',None):
                self.layers=layers
                self.emit(layers=layers,event=event,visible=[str(iw_get(x,'PackageName',''))[:60] for x in requested if iw_get(x,'bIsVisible') is True])
            if self.defer and not seed.attempted:
                if not self.held:
                    if len(requested)!=6:return
                    if not lt_empty(world,engine,seed,package):return
                    self.hold(world,requested)
                    return
                if (len(requested)!=4 or time.monotonic()-self.since>20 or
                        any(x.bShouldBeLoaded is not True or x.bIsVisible is not False or
                            x.bIsRequestingUnloadAndRemoval is not False or x.bShouldBeVisible is not False
                            for x in self.held)):
                    return self.stop('activation_order')
                if loaded!=4 or visible!=4 or any(x.LoadedLevel is None for x in self.held):return
                self.emit(loaded_deferred=2)
            elif len(requested)!=6:return
            elif self.first_layer and not seed.attempted:
                if (loaded,visible)!=(1,1):
                    if visible>1:return self.stop('missed_first')
                    return
            elif loaded!=6 or visible!=loaded:return
            if not lt_empty(world,engine,seed,package):return
            if seed.attempted:
                if not (self.first_layer or self.defer) or not seed.verified or not tracker.bDataValidated:return self.stop('repeat')
                seed.stage='layers_loaded'
                seed.snapshot(world.GRI,tracker)
                return self.finish_map(world,engine,event,tracker)
            seed.attempted=True
            inherited=bool(tracker.bDataValidated)
            mode=int(world.GRI.GetCurrPlaythrough())
            self.emit(inherited=inherited,mode=mode,event=event)
            if inherited:
                seed.stage='readback'
                seed.snapshot(world.GRI,tracker)
            else:
                if (mode not in (0,seed.seed['mode']) or tracker.GetActiveMission() is not None or
                        any(m is None for m in seed.locate(tracker))):return self.stop('unexpected_campaign')
                seed.accepted=seed.verified=False
                if mode==seed.seed['mode']:
                    seed.apply(world.GRI,tracker,inherited_mode=True)
                else:seed.apply(world.GRI,tracker)
            if not (seed.verified and seed.accepted and tracker.bDataValidated):
                return self.stop('target_journal')
            if self.defer:
                self.release()
                return
            if self.first_layer:
                self.emit(first_layer=True)
                return
            return self.finish_map(world,engine,event,tracker)
        if self.phase=='mapped':
            if not event.endswith(':Timer'):return
            if not lt_empty(world,engine,seed,package) or not tracker.bDataValidated:return self.stop('lost_map')
            if world.TimeSeconds<self.timer:return
            seed.stage='retained'
            seed.snapshot(world.GRI,tracker)
            seed.world_levels(world)
            if not seed.verified:return self.stop('changed_journal')
            if self.stations is not None and not lt_stations(world.GRI,self.stations,self.emit,False,seed.sdk,self.complete):
                return self.stop('lost_stations')
            self.phase='retained'
            self.emit(verified=True,players=world.Game.NumPlayers,local=len(engine.GamePlayers))

    def finish_map(self,world,engine,event,tracker):
        seed=self.seed
        if not (seed.verified and seed.accepted and tracker.bDataValidated):
            return self.stop('changed_on_load')
        if self.stations is not None:
            if (not lt_empty(world,engine,seed,'interlude_p')
                    or not lt_stations(world.GRI,self.stations,self.emit,True,seed.sdk,self.complete)):
                return self.stop('station_check')
        self.phase='mapped'
        self.emit(confirmed=True,streaming=len(world.StreamingLevels),event=event)
        self.timer=world.TimeSeconds+9
