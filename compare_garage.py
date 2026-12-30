"""Passive Interlude map comparison. Only static map node labels and door transforms."""
from itertools import islice
import math
import re

if 'iw_start_pair' not in globals():
    from init_watch import iw_get, iw_route


def cg_components(value,fields):
    a=[iw_get(value,k) for k in fields]
    if all(type(v) in (float,int) and math.isfinite(v) for v in a):
        return [round(v,2) for v in a]


def cg_flags(obj,keys):
    return {k:v for k in keys if type(v:=iw_get(obj,k)) is bool}


def cg_list(obj,key,n):
    try:return list(islice(getattr(obj,key),n))
    except Exception:return []


def cg_id(obj):
    # Keep no runtime identities or arbitrary object labels.
    name=iw_route(obj)
    if not re.match(r'^Interlude_Dynamic\.TheWorld[:.]PersistentLevel\.',name,re.I):return None
    last=name.rsplit('.',1)[-1]
    if re.fullmatch(r'(?:InterpActor|Seq(?:Act|Event|Cond|Var)_[a-zA-Z0-9_]{1,60})_[0-9]{1,6}',last):
        return last


def cg_class(obj):
    """Only stock class paths, never object names or event labels."""
    path=iw_route(iw_get(obj,'Class'))
    if re.fullmatch(r'(?:Engine|WillowGame)\.(?:Willow)?(?:Seq(?:Event|Act|Cond|Var)_'
                    r'|Sequence(?:Event|Action|Condition|Variable)|Behavior)[A-Za-z0-9_]{0,80}',path):
        return path


def cg_related(node,bounded):
    """Classes only. A link does not imply the action ran."""
    classes=set()
    def remember(obj):
        cls=cg_class(obj)
        if cls:classes.add(cls)
    for field in ('Behavior','BehaviorSequence','BehaviorSequenceProvider','CustomEnableCondition'):
        remember(iw_get(node,field))
    for obj in bounded(node,'Behaviors',8):remember(obj)
    for pin in bounded(node,'EventLinks',8):
        for obj in bounded(pin,'LinkedEvents',8):remember(obj)
    for pin in bounded(node,'OutputLinks',12):
        for link in bounded(pin,'Links',12):
            op=iw_get(link,'LinkedOp')
            remember(op)
            remember(iw_get(op,'Behavior'))
    return sorted(classes)[:12]


def cg_mission_refs(obj):
    """Keep mission and event comparisons in memory. Report only reflected metadata."""
    schema={}
    roland={}
    missions=set()
    events=set()
    try:
        properties=islice(obj.Class._properties(),128)
        for prop in properties:
            name=str(prop.Name)
            kind=str(prop.Class.Name)
            if (not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,62}',name)
                    or not re.search('mission|event|objective',name,re.I)
                    or kind not in ('ObjectProperty','NameProperty','BoolProperty','StrProperty',
                                    'StructProperty','ByteProperty','IntProperty','ArrayProperty')):continue
            if len(schema)>=24:break
            schema[name]=kind
    except Exception:pass
    # Some builds expose inherited properties only on the instance.
    for name in ('Mission','MissionDef','LinkedMission','MissionDefinition','EventName','Event',
                 'MissionEventName','CustomEventName','MissionRemoteEvent','RemoteEventName',
                 'MissionEvent','CustomMissionEvent','RemoteEvent'):
        if name not in schema:
            value=iw_get(obj,name)
            if value is not None and not callable(value):schema[name]='inherited'
    for field,kind in schema.items():
        value=iw_get(obj,field)
        if value is None or callable(value):continue
        if kind in ('ObjectProperty','inherited'):
            if iw_route(iw_get(value,'Class'))=='WillowGame.MissionDefinition':
                roland[field]=str(iw_get(value,'Name')).casefold()=='m_ep6_rescueroland'
                path=iw_route(value)
                if path:missions.add(path.casefold())
                continue
        if 'event' not in field.casefold():continue
        if kind in ('NameProperty','StrProperty') or (kind=='inherited' and isinstance(value,str)):
            token=str(value).casefold()
            if token not in ('','none') and len(token)<=128:events.add(('name',token))
        elif kind=='ObjectProperty':
            path=iw_route(value)
            if path:events.add(('object',path.casefold()))
    return dict(fields=schema,roland=roland,has_event=bool(events)),missions,events


def cg_mission_senders(receiver,nodes,bounded):
    """Look for possible senders in this sequence. Never call an event or behavior."""
    out,missions,events=cg_mission_refs(receiver)
    out.update(checked=0,matches=[],limited=False)
    if not events:return out
    for i,source in nodes.values():
        cls=cg_class(source)
        # A stock ApplyBehavior wrapper can be in a different package.
        # Still restrict its payload to the same static class whitelist.
        if not ((cls and ('SeqAct_' in cls or 'Behavior' in cls))
                or re.fullmatch(r'SeqAct_ApplyBehavior_[0-9]{1,6}',cg_id(source) or '')):continue
        candidates=[source,iw_get(source,'Behavior')]+bounded(source,'Behaviors',8)
        for candidate in candidates:
            typ=cg_class(candidate)
            if not typ or not ('SeqAct_' in typ or 'Behavior' in typ):continue
            if not re.search('mission|event',typ,re.I):continue
            if out['checked']>=96 or len(out['matches'])>=12:
                out['limited']=True
                return out
            out['checked']+=1
            meta,which,keys=cg_mission_refs(candidate)
            if not events.intersection(keys):continue
            same=bool(missions.intersection(which)) if missions and which else None
            out['matches'].append(dict(node=i,kind=typ,same_mission=same,roland=meta['roland']))
    return out


def cg_upstream(sdk,action):
    """Bounded reverse walk of static links inside the garage action's own sequence."""
    root=iw_route(action)
    owner=root.rsplit('.',1)[0]
    parent=iw_get(action,'ParentSequence')
    if iw_route(parent)!=owner:
        # A stock SequenceOp does not always expose ParentSequence.
        parent=next((x for x in islice(sdk.find_all('Engine.Sequence'),96)
                     if iw_route(x)==owner),None)
    if parent is None:return dict(unavailable=True)
    nodes={}
    links={}
    result=dict(nodes=[],edges=[],limited=False)
    def bounded(obj,field,n):
        items=cg_list(obj,field,n+1)
        if len(items)>n:result['limited']=True
        return items[:n]
    for i,node in enumerate(bounded(parent,'SequenceObjects',384)):
        name=iw_route(node)
        if name.rsplit('.',1)[0]!=owner:continue
        nodes[name]=(i,node)
    if root not in nodes:return dict(unavailable=True,limited=result['limited'])
    result['root']=nodes[root][0]
    budget=768
    for src,(_,node) in nodes.items():
        if not budget:
            result['limited']=True
            break
        for pin_idx,pin in enumerate(bounded(node,'OutputLinks',12)):
            for link in bounded(pin,'Links',12):
                if not budget:
                    result['limited']=True
                    break
                budget-=1
                dst=iw_route(iw_get(link,'LinkedOp'))
                if dst not in nodes:continue
                target=iw_get(link,'InputLinkIdx')
                links.setdefault(dst,[]).append((src,pin_idx,
                    target if type(target) is int and 0<=target<128 else None,
                    cg_flags(pin,('bDisabled','bDisabledPIE','bHasImpulse'))))
    # Export numeric ordinals and a closed vocabulary, never comments, pin labels,
    # player names, arbitrary object paths, custom event names or variable values.
    queue=[(root,0)]
    seen={root}
    for dest,depth in queue:
        i,node=nodes[dest]
        key=cg_id(node) or ''
        safe=re.fullmatch(r'Seq(?:Event_(?:LevelLoaded|RemoteEvent|Touch|SequenceActivated|MissionStatusChanged)'
                          r'|Act_(?:Interp|Toggle|Gate|Delay|Log|ApplyBehavior|ActivateRemoteEvent|ChangeCollision)'
                          r'|Cond_(?:CompareBool|CompareInt|CompareFloat|MissionStatus))_[0-9]{1,6}',key)
        info=dict(id=i,depth=depth,kind=key if safe else 'other',
                  **cg_flags(node,('bEnabled','bRegistered','bActive','bClientSideOnly','bOpen','bDisabled')))
        cls=cg_class(node)
        if cls:info['class']=cls
        if depth==1:
            info.update(cg_flags(node,('bPlayerOnly','bAutoActivate','bTriggerOnceOnly',
                                       'bStatusIsOk','bPendingKill','bSuppressAutoActivation')))
            info['has_originator']=iw_get(node,'Originator') is not None
            info['linked_classes']=cg_related(node,bounded)
            info['input_count']=len(bounded(node,'InputLinks',12))
            info['output_count']=len(bounded(node,'OutputLinks',12))
            info['variable_count']=len(bounded(node,'VariableLinks',12))
            if cls=='WillowGame.WillowSeqEvent_MissionRemoteEvent':
                try:info['mission_event']=cg_mission_senders(node,nodes,bounded)
                except Exception:info['mission_event']=dict(unavailable=True)
            if cls=='Engine.SeqEvent_RemoteEvent':
                # Only compare the label in memory. Emit an aggregate count.
                name=iw_get(node,'EventName')
                if name is not None and str(name).casefold() not in ('','none'):
                    info['local_senders']=sum(
                        cg_class(source)=='Engine.SeqAct_ActivateRemoteEvent'
                        and iw_get(source,'EventName')==name for _,source in nodes.values())
        for field in ('ActivateCount','MaxTriggerCount'):
            value=iw_get(node,field)
            if type(value) is int and 0<=value<=100000:info[field]=value
        cond=iw_get(node,'CustomEnableCondition')
        if cond is not None:
            mission=iw_get(cond,'LinkedMission')
            info['condition']=dict(has_mission=mission is not None,
                roland=str(iw_get(mission,'Name')).lower()=='m_ep6_rescueroland',
                prison_objective=str(iw_get(iw_get(cond,'LinkedObjective'),'Name')).lower()=='gettotheprisonbot',
                **cg_flags(cond,('bInvert','bNegate','bEnabled')))
        result['nodes'].append(info)
        for src,output,inp,flags in links.get(dest,()):
            if depth>=5 or len(result['edges'])>=32 or (src not in seen and len(seen)>=20):
                result['limited']=True
                break
            result['edges'].append(dict(src=nodes[src][0],dst=i,output=output,input=inp,**flags))
            if src not in seen:
                seen.add(src)
                queue.append((src,depth+1))
    return result


def cg_receiver(sdk,world,mission):
    """Resolve the single unused garage receiver by its wiring. Never fire it."""
    event_class='WillowGame.WillowSeqEvent_MissionRemoteEvent'
    class Reject(ValueError):pass
    def require(ok,code):
        if not ok:raise Reject(code)
    def bounded(items,limit):
        values=list(islice(items,limit+1))
        require(len(values)<=limit,'garage_limit')
        return values
    def live(obj):
        route=iw_route(obj)
        require(route,'garage_identity')
        return ('default__' not in route.casefold()
                and not str(iw_get(obj,'Name','')).casefold().startswith('default__'))
    def unique(items,code):
        values=list(items)
        require(len(values)==1,code)
        return values[0]
    try:
        require(iw_route(world).partition('.')[0].lower()=='interlude_p' and live(world),'garage_world')
        require(iw_route(mission.Class)=='WillowGame.MissionDefinition' and live(mission)
                and str(mission.Name).casefold()=='m_ep6_rescueroland','garage_mission')
        # A local animation number can recur in other parent sequences.
        # Qualify the lookup by BOTH actual actor links before requiring uniqueness.
        def linked_pair(a):
            keys={cg_id(iw_get(var,'ObjValue')) for pin in bounded(a.VariableLinks,32)
                  for var in bounded(pin.LinkedVariables,32)}
            return {'InterpActor_12','InterpActor_21'}<=keys
        candidates=[a for a in bounded(sdk.find_all('Engine.SeqAct_Interp'),600)
                    if live(a) and cg_id(a)=='SeqAct_Interp_3']
        require(candidates,'no_animation')
        action=unique((a for a in candidates if linked_pair(a)),'garage_animation')
        require(cg_class(action)=='Engine.SeqAct_Interp' and action.bActive is False
                and action.bIsPlaying is False and action.bPaused is False
                and action.Position==0 and action.ActivateCount==0,'garage_state')
        doors=set()
        for pin in bounded(action.VariableLinks,16):
            for var in bounded(pin.LinkedVariables,8):
                door=iw_get(var,'ObjValue')
                if door is None:continue
                key=cg_id(door)
                mesh=iw_get(iw_get(door,'StaticMeshComponent'),'StaticMesh')
                require(key in ('InterpActor_12','InterpActor_21') and key not in doors
                        and live(door) and door.WorldInfo==world and door.bDeleteMe is False
                        and 'garagedoor' in (str(iw_get(door,'Tag')).lower(),
                                             str(iw_get(mesh,'Name')).lower()),'garage_door')
                doors.add(key)
        require(len(doors)==2,'garage_pair')

        owner=iw_route(action).rsplit('.',1)[0]
        parent=iw_get(action,'ParentSequence')
        if iw_route(parent)!=owner:
            parent=unique((p for p in bounded(sdk.find_all('Engine.Sequence'),2048)
                           if iw_route(p)==owner),'garage_parent')
        nodes=bounded(parent.SequenceObjects,384)
        require(sum(node==action for node in nodes)==1,'garage_member')
        incoming=[]
        for node in nodes:
            if node is None:continue
            for pin in bounded(iw_get(node,'OutputLinks',()),16):
                for link in bounded(pin.Links,24):
                    if link.LinkedOp==action:incoming.append((node,pin,link))
        event,pin,link=unique(incoming,'garage_input')
        require(cg_class(event)==event_class and live(event)
                and iw_route(event).rsplit('.',1)[0]==owner and event.AssociatedMissionDefinition==mission,
                'garage_source')
        require(link.InputLinkIdx==0 and len(event.OutputLinks)==1 and len(pin.Links)==1
                and pin.bDisabled is False and pin.bHasImpulse is False
                and not len(event.InputLinks) and not len(event.VariableLinks),'garage_output')
        require(event.bEnabled is True and event.bRegistered is True and event.bActive is False
                and event.ActivateCount==0 and event.bClientSideOnly is False
                and event.bPlayerOnly is False,'garage_receiver_state')
        name=str(event.EventName).casefold()
        require(name.strip() not in ('','none') and len(name)<=128,'garage_name')
        # Include other levels and disabled receivers when ruling out duplicates.
        matches=[]
        for obj in bounded(sdk.find_all(event_class),512):
            if not live(obj):continue
            if obj.AssociatedMissionDefinition==mission and str(obj.EventName).casefold()==name:
                matches.append(obj)
        require(len(matches)==1 and matches[0]==event,'garage_unique')
        return event
    except Reject as exc:raise ValueError(str(exc)) from None
    except Exception:raise ValueError('garage_schema') from None


class CompareGarage:
    def __init__(self,sdk,emit):
        self.sdk=sdk

    def sample(self,world,engine,pc):
        package=iw_route(world).split('.')[0].lower()
        committed=iw_route(iw_get(world,'CommittedPersistentLevel')).split('.')[0].lower()
        if not (package=='interlude_p' or (package=='loader' and committed=='interlude_p')):
            return dict(skipped=True)
        out=dict(doors={},events={},bindings={},limits=[],unavailable=[])
        def find(cls,limit):
            try:
                for i,obj in enumerate(islice(self.sdk.find_all('Engine.'+cls),limit+1)):
                    if i==limit:
                        out['limits'].append(cls)
                        break
                    key=cg_id(obj)
                    if key:yield key,obj
            except Exception:out['unavailable'].append(cls)

        for key,obj in find('InterpActor',600):
            if (not key.startswith('InterpActor_') or iw_get(obj,'WorldInfo')!=world
                    or iw_get(obj,'bDeleteMe') is not False):continue
            component=iw_get(obj,'StaticMeshComponent')
            mesh=iw_get(component,'StaticMesh')
            if 'garagedoor' not in (str(iw_get(mesh,'Name')).lower(),str(iw_get(obj,'Tag')).lower()):continue
            if len(out['doors'])>=8:break
            out['doors'][key]=dict(xyz=cg_components(iw_get(obj,'Location'),'XYZ'),
                    rotation=cg_components(iw_get(obj,'Rotation'),('Pitch','Yaw','Roll')),
                    offset=cg_components(iw_get(component,'Translation'),'XYZ'),
                    **cg_flags(obj,('bHidden','bCollideActors','bBlockActors','bIsOpen','bOpen')))

        for key,event in find('SeqEvent_LevelLoaded',600):
            if not key.startswith('SeqEvent_LevelLoaded_'):continue
            condition=iw_get(event,'CustomEnableCondition')
            mission=iw_get(iw_get(condition,'LinkedMission'),'Name')
            if str(mission).lower()!='m_ep6_rescueroland':continue
            if len(out['events'])>=16:break
            objective=iw_get(iw_get(condition,'LinkedObjective'),'Name')
            count=iw_get(event,'ActivateCount')
            downstream=[]
            for pin in cg_list(event,'OutputLinks',6):
                for link in cg_list(pin,'Links',5):
                    target=cg_id(iw_get(link,'LinkedOp'))
                    if (target and target not in downstream and
                            re.fullmatch(r'SeqAct_(?:Interp|ApplyBehavior|ChangeCollision|Log|Gate|Toggle)_\d{1,6}',target)):
                        downstream.append(target)
            out['events'][key]=dict(prison_objective=str(objective).lower()=='gettotheprisonbot',
                    count=count if type(count) is int else None,outputs=downstream[:12],
                    behavior_classes=sorted({cls for pin in cg_list(event,'OutputLinks',6)
                        for link in cg_list(pin,'Links',5)
                        if (cls:=cg_class(iw_get(iw_get(link,'LinkedOp'),'Behavior')))}),
                    **cg_flags(event,('bEnabled','bRegistered','bActive','bClientSideOnly')))

        # A link shows a potential association, not proof the sequence ran.
        if out['doors']:
            for key,action in find('SeqAct_Interp',600):
                if not key.startswith('SeqAct_Interp_'):continue
                linked=set()
                for pin in cg_list(action,'VariableLinks',16):
                    for var in cg_list(pin,'LinkedVariables',6):
                        door=cg_id(iw_get(var,'ObjValue'))
                        if door in out['doors']:linked.add(door)
                if linked:
                    pos=iw_get(action,'Position')
                    out['bindings'][key]=dict(doors=sorted(linked),
                        position=round(pos,3) if type(pos) in (float,int) and math.isfinite(pos) else None,
                        **cg_flags(action,('bActive','bIsPlaying','bReversePlayback','bPaused')))
                    if key=='SeqAct_Interp_3' and 'upstream' not in out:
                        try:out['upstream']=cg_upstream(self.sdk,action)
                        except Exception:out['upstream']=dict(unavailable=True)
                if len(out['bindings'])>=16:break
        return out
