"""Read-only, bounded sampling of loaded Interlude garage sequences and actors."""
import re
from itertools import islice

if 'iw_start_pair' not in globals():
    from init_watch import iw_interlude


def garage_probe(sdk,world,log):
    def get(obj,key):
        try:return getattr(obj,key)
        except Exception:return None

    def path(obj):
        try:return str(obj._path_name())
        except Exception:return ''

    def flag(obj,key):
        v=get(obj,key)
        return v if type(v) is bool else None

    def token(value):
        text=str(value) if value is not None else ''
        return text if re.fullmatch('[a-zA-Z0-9_]{1,80}',text) else ''

    def flags(obj,names):
        return {key:v for key in names if (v:=flag(obj,key)) is not None}

    try:
        if (not iw_interlude(world) or int(world.NetMode)!=1
                or world.Game.NumPlayers!=0 or world.Game.MaxPlayers!=1 or len(world.GRI.PRIArray)
                or world.Game.GameReplicationInfo!=world.GRI or len(world.PreparingLevelNames)
                or str(world.Game.Class.Name)!='WillowCoopGameInfo'):return
        engine=sdk.find_object('WillowGame.WillowGameEngine','Transient.WillowGameEngine_0')
        if len(engine.GamePlayers):return
        packages={'interlude_p'}
        layers=[]
        for item in islice(world.StreamingLevels,32):
            name=token(get(item,'PackageName')).lower()
            if not name.startswith('interlude_'):continue
            loaded=get(item,'LoadedLevel') is not None
            if loaded:packages.add(name)
            layers.append(dict(package=name,loaded=loaded,**flags(item,(
                'bShouldBeLoaded','bShouldBeVisible','bIsVisible','bIsRequestingUnloadAndRemoval'))))
        log(garage_layers=layers)
    except Exception:return

    def local(obj):
        name=path(obj)
        if (name.split('.')[0].lower() in packages and len(name)<=240
                and re.fullmatch(r'Interlude_\w+\.TheWorld[:.]PersistentLevel\.[a-zA-Z0-9_.:]+',name,re.I|re.ASCII)
                and not re.search('player|controller|replicationinfo',name,re.I)):
            return name.replace('.TheWorld:PersistentLevel.','.').replace('.TheWorld.PersistentLevel.','.')
        return ''

    match=re.compile(r'ellie|garage|shutter|carparts|scootergirl|banditcar|buildcar|episode0?6|ep0?6_',re.I)
    door=re.compile(r'door|gate|garage|shutter|ellie|carparts|banditcar',re.I)
    nodes=[]
    actors={}
    scanned={}
    truncated=[]
    budget=1600

    def objects(cls,limit):
        scanned[cls]=0
        try:
            for obj in islice(sdk.find_all(cls),limit+1):
                if scanned[cls]>=limit:
                    truncated.append(cls)
                    return
                scanned[cls]+=1
                name=local(obj)
                if name:yield obj,name
        except Exception:scanned[cls]=None

    def actor(obj,linked=False):
        if (len(actors)>=24 or get(obj,'WorldInfo')!=world or flag(obj,'bDeleteMe') is not False):return
        name=local(obj)
        if not name or name in actors:return
        kind=token(get(get(obj,'Class'),'Name'))
        if kind not in ('InterpActor','WillowInteractiveObject','BlockingVolume','TriggerVolume',
                        'WillowAIPawn','VehicleSpawnStationTerminal','StaticMeshActor'):return
        mesh=get(get(obj,'StaticMeshComponent'),'StaticMesh')
        labels=[token(get(obj,'Tag')),token(get(mesh,'Name')),
                token(get(get(obj,'InteractiveObjectDefinition'),'Name'))]
        hints=[s for s in labels if door.search(s)]
        if not linked and not hints and not door.search(name):return
        actors[name]=dict(kind=kind,hints=hints,linked=linked,**flags(obj,(
            'bHidden','bCollideActors','bBlockActors','bEnabled','bLocked','bIsOpen','bOpen')))

    for seq,name in objects('Engine.Sequence',3000):
        if budget<=0:break
        focus=bool(match.search(name))
        if not focus and name.count('.')>1:continue
        try:
            for node in islice(seq.SequenceObjects,min(budget,400)):
                budget-=1
                key=local(node)
                if not key or len(nodes)>=36:continue
                kind=token(get(get(node,'Class'),'Name'))
                condition=get(node,'CustomEnableCondition')
                obj=token(get(get(condition,'LinkedObjective'),'Name'))
                mission=token(get(get(condition,'LinkedMission'),'Name'))
                if not (match.search(key) or match.search(obj) or match.search(mission)):continue
                if not re.search('interp|touch|activat|mission|level|loaded|toggle|door|volume|remoteevent|^sequence$',kind,re.I):continue
                row=dict(node=key,kind=kind,**flags(node,(
                    'bEnabled','bRegistered','bActive','bClientSideOnly','bIsPlaying','bReversePlayback')))
                if condition is not None:
                    row.update(condition=token(get(get(condition,'Class'),'Name')),objective=obj,mission=mission)
                count=get(node,'ActivateCount')
                if type(count) is int:row['activations']=count
                refs=[]
                def link(value):
                    target=local(value)
                    if target and target not in refs and len(refs)<5:
                        refs.append(target)
                        actor(value,True)
                link(get(node,'Originator'))
                for variable in islice(get(node,'VariableLinks') or (),6):
                    for var in islice(get(variable,'LinkedVariables') or (),3):
                        link(get(var,'ObjValue'))
                if refs:row['targets']=refs
                nodes.append(row)
        except Exception:continue
    for cls in ('Engine.InterpActor','WillowGame.WillowInteractiveObject','Engine.BlockingVolume'):
        for obj,_ in objects(cls,600):
            actor(obj)
    log(garage_nodes=nodes,garage_node_budget_left=budget)
    log(garage_actors=actors,garage_examined=scanned,garage_limits=truncated)
