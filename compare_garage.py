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
                if len(out['bindings'])>=16:break
        return out
