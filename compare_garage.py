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
                    if target and target not in downstream:downstream.append(target)
            out['events'][key]=dict(prison_objective=str(objective).lower()=='gettotheprisonbot',
                    count=count if type(count) is int else None,outputs=downstream[:12],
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
