"""Checked map changes on the game thread of a private empty BL2 server."""
import json
import re
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_start_pair,iw_get,iw_scalar,iw_length,iw_call,iw_func,iw_route,iw_names,iw_params
    from compare_init import ci_package
    from compare_garage import CompareGarage,cg_receiver
    from discovery import lan_schema


def lt_garage_moved(before,after):
    try:
        keys={'InterpActor_12','InterpActor_21'}
        for sample in (before,after):
            action=sample['bindings']['SeqAct_Interp_3']
            if set(action['doors'])!=keys or set(sample['doors'])!=keys:return False
        return (before['bindings']['SeqAct_Interp_3']['position']==0
                and after['bindings']['SeqAct_Interp_3']['position']>0
                and all(abs(after['doors'][k]['xyz'][2]-before['doors'][k]['xyz'][2])>1
                        or after['doors'][k]['rotation']!=before['doors'][k]['rotation'] for k in keys))
    except (KeyError,IndexError,TypeError):return False


def lt_activation(receiver,world,emit):
    """Ask the map's own event to test its conditions. No fabricated player."""
    fn=iw_func(receiver,'CheckActivate')
    if not fn:
        emit(receiver_methods=[n for n in iw_names(receiver)
            if any(k in n.lower() for k in ('activat','event','mission','trigger'))][:48])
        return False
    fields=[p for p in fn._properties() if int(p.PropertyFlags)&128]
    names=iw_params(fn)
    kinds=[str(p.Class.Name) for p in fields]
    emit(receiver_api=iw_route(fn),params=names,kinds=kinds)
    if (iw_route(fn)!='Engine.SequenceEvent:CheckActivate' or len(fields)<4
            or names[:3] not in (['InOriginator','InInstigator','bTest'],['Originator','Instigator','bTest'])
            or names[-1]!='ReturnValue' or kinds[-1]!='BoolProperty'
            or kinds[:3]!=['ObjectProperty','ObjectProperty','BoolProperty']
            or any(iw_route(p.PropertyClass)!='Engine.Actor' for p in fields[:2])
            or any(not int(p.PropertyFlags)&16 for p in fields[3:-1])):
        return False
    allowed=receiver.CheckActivate(world,None,True)
    emit(receiver_test=allowed is True,count=iw_scalar(receiver.ActivateCount))
    if (allowed is not True or receiver.ActivateCount!=0 or receiver.bActive is not False
            or receiver.bRegistered is not True or receiver.bEnabled is not True):return False
    accepted=receiver.CheckActivate(world,None,False)
    emit(receiver_activated=accepted is True,count=iw_scalar(receiver.ActivateCount))
    return accepted is True


def lt_package(world):
    if iw_route(world).partition('.')[0].lower()=='sanctuaryair_p':return 'sanctuaryair_p'
    return ci_package(world)


def lt_air_layers(world):
    """Only the six installed gameplay layers of the airborne Sanctuary."""
    expected={'sanctuaryair_'+name for name in ('audio','combat','dynamic','fx','light','side')}
    layers={}
    for level in world.StreamingLevels:
        if level is None:continue
        key=str(level.PackageName).casefold()
        if key=='sanctuaryair_px':continue
        if key not in expected or key in layers or level.bIsRequestingUnloadAndRemoval is not False:
            raise ValueError('Unexpected layer')
        layers[key]=level
    if set(layers)!=expected:raise ValueError('Incomplete map')
    return list(layers.values())


def lt_empty(world,engine,seed,package):
    if (lt_package(world)!=package or world.NetMode!=1 or len(engine.GamePlayers)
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
    """New trial world or readback. Never clear a list or travel to the station."""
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
    if not apply:
        if complete:
            bits=iw_get(gri,'FastTravelLocationsBitfield')
            if bits is None or len(bits)!=16 or sum(int(x).bit_count() for x in bits)!=73:return False
        return set(found)==wanted and len(found)==len(names)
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
            registered=sum(gri.IsStationInList(obj) is True for obj in definitions.values())
            emit(registered=registered)
            if registered!=len(wanted):return False
        else:
            emit(lookup=[str(x.Class.Name) for x in props])
            return False
    return set(snapshot('after'))==wanted


class LoaderTrial:
    itinerary=('Interlude_P','SanctuaryAir_P','Interlude_P')

    def __init__(self,path,seed,stations=None,*,first_layer=False,defer=False,route=False,refresh_dynamic=False,garage=False,check=False):
        self.stations=stations
        self.complete=seed.seed.get('complete') is True
        if route and (not self.complete or not stations or first_layer or defer):
            raise ValueError('Route check requires a complete baseline')
        self.route=route
        if refresh_dynamic and (not self.complete or not stations or first_layer or defer or route):
            raise ValueError('Dynamic refresh requires a complete baseline')
        self.refresh_dynamic=refresh_dynamic
        if garage and (not self.complete or not stations or first_layer or defer or route or refresh_dynamic):
            raise ValueError('Garage event requires a complete baseline')
        self.garage=garage
        if check and not garage:raise ValueError('Missing garage experiment')
        self.check=check
        self.garage_before=None
        self.refresh_phase='new'
        self.dynamic=None
        self.leg=0
        self.air_requested=False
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
        if self.count>=(250 if self.route else 120):return
        self.count+=1
        row.update(phase=self.phase,t=round(time.monotonic()-self.seed.watch.start,3))
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')

    def stop(self,reason):
        self.failed=True
        self.seed.verified=False
        if self.dynamic is not None:
            try:self.dynamic.bShouldBeVisible=True
            finally:self.dynamic=None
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
        if self.failed or self.busy or self.phase in ('retained','route_done'):return
        package=lt_package(world)
        if self.route and self.phase in ('travel','mapped'):
            if package!=self.itinerary[self.leg].lower():return
        elif package not in ('loader','interlude_p'):return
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
            if self.route:
                try:self.emit(lan_schema=lan_schema(seed.sdk))
                except Exception as exc:self.emit(schema_unavailable=type(exc).__name__)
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
            elif package=='sanctuaryair_p':
                if not event.endswith(':Timer') or not self.route or self.leg!=1:return
                if not self.air_requested and not requested:
                    if not lt_empty(world,engine,seed,package) or world.IsPreparingMapChange():return
                    if world.CommittedPersistentLevel is not None:return self.stop('unexpected_level')
                    self.emit(air_layout=[{k:iw_scalar(iw_get(x,k)) for k in
                              ('bShouldBeLoaded','bShouldBeVisible','bIsVisible','bIsRequestingUnloadAndRemoval')}
                              for x in world.StreamingLevels])
                    air=lt_air_layers(world)
                    if any(x.bIsVisible is not False or x.bShouldBeVisible is not False for x in air):
                        return self.stop('unexpected_visibility')
                    self.air_requested=True
                    for x in air:
                        x.bShouldBeLoaded=True
                        x.bShouldBeVisible=True
                    self.emit(requested_layers=len(air))
                    return
                if layers!=(6,6,6):return
                if any(x.bShouldBeVisible is not True or x.bIsVisible is not True or x.LoadedLevel is None
                       for x in lt_air_layers(world)):return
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
            trial=globals().get('GUEST_TRAVEL')
            if self.route and getattr(trial,'keep_lan',False) and LAN.campaign_readbacks<2:
                # The sensor samples game timers at variable intervals. Wait for
                # the same two independent readbacks used by the guest launcher.
                if world.TimeSeconds-self.timer>22:return self.stop('lan_readback_timeout')
                return
            if self.refresh_dynamic and not self.refresh(world,engine):return
            if self.garage and self.garage_before is None:
                return self.request_garage(world,engine,tracker)
            seed.stage='retained'
            seed.snapshot(world.GRI,tracker)
            seed.world_levels(world)
            if not seed.verified:return self.stop('changed_journal')
            if self.stations is not None and not lt_stations(world.GRI,self.stations,self.emit,False,seed.sdk,self.complete):
                return self.stop('lost_stations')
            if self.route:return self.next_leg(world,engine,package)
            if self.garage:
                after=CompareGarage(seed.sdk,self.emit).sample(world,engine,None)
                self.emit(garage_event='after',garage=after)
                if not lt_garage_moved(self.garage_before,after):return self.stop('no_door_motion')
            self.phase='retained'
            self.emit(verified=True,players=world.Game.NumPlayers,local=len(engine.GamePlayers))

    def request_garage(self,world,engine,tracker):
        # Limit the empty-world experiment to one verified two-door receiver.
        seed=self.seed
        if (not self.garage or self.garage_before is not None or not self.complete or
                not lt_empty(world,engine,seed,'interlude_p') or not seed.verified or
                tracker!=world.GRI.MissionTracker or tracker.bDataValidated is not True or
                tracker.GetActiveMission() is not None or int(world.GRI.GetCurrPlaythrough())!=2 or
                world.IsPreparingMapChange() or iw_call(world,'IsInSeamlessTravel') is not False or
                world.CommittedPersistentLevel is not None or len(world.GRI.FastTravelLocations)!=73):
            return self.stop('garage_state')
        seed.stage='before_garage'
        definitions=seed.snapshot(world.GRI,tracker)
        if not seed.verified:return self.stop('garage_journal')
        mission,=[m for m in definitions if iw_route(m).lower()=='gd_episode06.m_ep6_rescueroland']
        if int(tracker.GetMissionStatus(mission))!=4:return self.stop('garage_mission')
        fn=iw_func(tracker,'RunMissionCustomEvent')
        props=[p for p in fn._properties() if int(p.PropertyFlags)&128]
        kinds=[str(p.Class.Name) for p in props]
        self.emit(garage_api=iw_route(fn),params=iw_params(fn),kinds=kinds)
        if (iw_route(fn)!='WillowGame.MissionTracker:RunMissionCustomEvent'
                or iw_params(fn)!=['Mission','EventName'] or kinds!=['ObjectProperty','NameProperty']
                or iw_route(props[0].PropertyClass)!='WillowGame.MissionDefinition'):
            return self.stop('garage_signature')
        try:receiver=cg_receiver(seed.sdk,world,mission)
        except ValueError as exc:
            code=str(exc)
            return self.stop('receiver_'+code if re.fullmatch('[a-z_]{1,48}',code) else 'receiver')
        if receiver is None:return self.stop('receiver_unavailable')
        before=CompareGarage(seed.sdk,self.emit).sample(world,engine,None)
        if before.get('bindings',{}).get('SeqAct_Interp_3',{}).get('position')!=0:
            return self.stop('garage_already_moved')
        self.garage_before=before
        self.emit(garage_event='before',garage=before)
        if self.check:
            if not lt_activation(receiver,world,self.emit):return self.stop('receiver_refused')
        else:
            tracker.RunMissionCustomEvent(mission,receiver.EventName)
        self.emit(garage_event='returned')
        self.timer=world.TimeSeconds+10

    def refresh(self,world,engine):
        # Keep the asset loaded. Test whether the engine dispatches the missing
        # map events on reattachment with an already validated journal.
        if (world.IsPreparingMapChange() or iw_call(world,'IsInSeamlessTravel') is not False
                or int(world.GRI.GetCurrPlaythrough())!=2 or len(world.StreamingLevels)!=7
                or world.CommittedPersistentLevel is not None):
            return self.stop('refresh_state')
        layer,=[x for x in world.StreamingLevels if str(iw_get(x,'PackageName'))=='Interlude_Dynamic']
        if (layer.LoadedLevel is None or layer.bIsRequestingUnloadAndRemoval is not False
                or layer.bShouldBeLoaded is not True):
            return self.stop('lost_dynamic')
        if self.refresh_phase=='new':
            if layer.bIsVisible is not True or layer.bShouldBeVisible is not True:
                return self.stop('hidden_dynamic')
            self.emit(refresh='before',garage=CompareGarage(self.seed.sdk,self.emit).sample(world,engine,None))
            self.refresh_phase='hiding'
            self.dynamic=layer
            self.since=time.monotonic()
            layer.bShouldBeVisible=False
            return False
        if time.monotonic()-self.since>30:return self.stop('refresh_timeout')
        if self.refresh_phase=='hiding':
            if self.dynamic!=layer or layer.bShouldBeVisible is not False:return self.stop('refresh_changed')
            if layer.bIsVisible is not False:return False
            layer.bShouldBeVisible=True
            self.dynamic=None
            self.emit(refresh='hidden',loaded=True)
            self.refresh_phase='showing'
            return False
        if layer.bShouldBeVisible is not True:return self.stop('refresh_changed')
        if layer.bIsVisible is not True:return False
        if self.refresh_phase=='showing':
            self.emit(refresh='visible')
            self.refresh_phase='settling'
            self.timer=world.TimeSeconds+6
            return False
        if sum(iw_get(x,'bShouldBeVisible') is True and iw_get(x,'bIsVisible') is True
               and iw_get(x,'LoadedLevel') is not None for x in world.StreamingLevels)!=6:
            return self.stop('refresh_incomplete')
        self.emit(refresh='after',garage=CompareGarage(self.seed.sdk,self.emit).sample(world,engine,None))
        return True

    def finish_map(self,world,engine,event,tracker):
        seed=self.seed
        if not (seed.verified and seed.accepted and tracker.bDataValidated):
            return self.stop('changed_on_load')
        if self.stations is not None:
            if (not lt_empty(world,engine,seed,self.itinerary[self.leg].lower())
                    or not lt_stations(world.GRI,self.stations,self.emit,True,seed.sdk,self.complete)):
                return self.stop('station_check')
        self.phase='mapped'
        self.emit(confirmed=True,streaming=len(world.StreamingLevels),event=event)
        self.timer=world.TimeSeconds+(13 if self.route else 9)

    def next_leg(self,world,engine,package):
        # Map names are fixed by the experiment. No player or terminal event
        # can trigger a trip. Never reuse SDK objects across a world change.
        seed=self.seed
        if (not self.route or package!=self.itinerary[self.leg].lower()
                or not lt_empty(world,engine,seed,package) or world.CommittedPersistentLevel is not None
                or world.IsPreparingMapChange() or iw_call(world,'IsInSeamlessTravel') is not False
                or not seed.verified or not world.GRI.MissionTracker.bDataValidated
                or int(world.GRI.GetCurrPlaythrough())!=2):
            return self.stop('unsafe_route')
        if package=='interlude_p':
            self.emit(garage=CompareGarage(seed.sdk,self.emit).sample(world,engine,None))
        trial=globals().get('GUEST_TRAVEL')
        if self.leg==0 and globals().get('LAN') is not None and not getattr(trial,'keep_lan',False):
            # Inspect a disposable settings object only, without creating or
            # advertising a session while the world is about to be replaced.
            try:
                cls=seed.sdk.find_class('WillowGame.WillowOnlineGameSettings')
                owner=iw_get(world.Game,'GameInterface') or world.Game.OnlineSub.GameInterface
                tmp=seed.sdk.construct_object(cls,owner)
                if str(tmp.Class.Name)=='WillowOnlineGameSettings' and not str(tmp.Name).startswith('Default__'):
                    LAN.configure_campaign(world,engine,tmp)
            except Exception as exc:self.emit(announcement_probe=type(exc).__name__)
        if package=='sanctuaryair_p' and any(x.bIsVisible is not True or x.LoadedLevel is None
                                             for x in lt_air_layers(world)):
            return self.stop('lost_layers')
        self.emit(route_leg=package,local=len(engine.GamePlayers),players=world.Game.NumPlayers,
                  missions=len(world.GRI.MissionTracker.MissionList),stations=len(world.GRI.FastTravelLocations),
                  verified=seed.verified)
        if self.leg+1==len(self.itinerary):
            self.phase='route_done'
            self.emit(route_done=True)
            return
        if trial is not None and trial.reconnect:
            if trial.phase!='dry' or self.leg!=0:return self.stop('reconnect_not_ready')
            if trial.keep_lan and not trial.lan_verified(world,'departure'):
                return self.stop('lan_not_ready')
            self.phase='retained'
            trial.depart(world,package)
            return
        self.leg+=1
        self.phase='travel'
        seed.attempted=False
        self.timer=self.prev=self.layers=None
        destination=self.itinerary[self.leg]
        self.emit(request='ServerTravel',destination=destination)
        if trial is not None:
            if trial.phase!='dry':return self.stop('terminal_not_ready')
            return trial.change_map(world,destination)
        world.ServerTravel(destination+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
