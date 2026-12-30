"""Reapply observed progress in two tested missions to a copy of the host projection."""
import json
import re
from copy import deepcopy


def resume(reference,rows):
    def require(check):
        if not check:raise ValueError('Incompatible mission checkpoint')
    # At the writer's limit we cannot tell whether later changes were lost.
    require(0<len(rows)<180 and all(isinstance(x,dict) and 'error' not in x for x in rows))
    frames=[x for x in rows if 'phase' in x]
    require(len(frames)>=2 and [r['phase'] for r in frames[:2]]==['empty','entry'])
    result=deepcopy(reference)
    missions=result['missions']
    opened=[i for i,m in enumerate(missions) if m['status']==1]
    active=next(i for i in opened if missions[i]['name']==reference['active'])
    require(any(x.get('ready') is True and x.get('bound') is True for x in rows))
    for pos,f in enumerate(frames):
        if pos>=2:require(f['phase']=='poll' or (pos==len(frames)-1 and f['phase']=='before_logout'))
        selected=f['state']['field']
        require(type(selected) is int and selected in opened and type(f['state']['getter']) is int
                and f['state']['getter']==selected and (pos or selected==active))
        require([m['idx'] for m in f['missions']]==opened)
        for item,i in zip(f['missions'],opened):
            ref=missions[i]
            require(type(item['idx']) is int and type(item['status']) is int and item['status']==1
                    and type(item['group']) is int and 0<=item['group']<=255)
            ramp=ref['name'].lower()=='gd_z3_toocloseformissiles.m_toocloseformissiles'
            a,b=ref['progress'],item['progress']
            require(type(b) is list and len(b)==len(a) and all(type(v) is int and 0<=v<=127 for v in b))
            if pos<2:require(a==b and item['group']==ref['index'])
            if ramp:
                # First two objectives may be passed in a single sample.
                group=item['group']
                require(ref['index']<=group<=2 and len(b)==8 and
                        b[:2]==[1]*group+[0]*(2-group))
            else:require(item['group']==ref['index'])
            for j,(old,new) in enumerate(zip(a,b)):
                if old==new:continue
                if ramp:
                    require(0<=j<2 and old<new)
                    continue
                # The tested counter is parts collected in Rescue Roland. A fifth
                # part changes the objective set and needs a more complete checkpoint.
                require(ref['name'].lower()=='gd_episode06.m_ep6_rescueroland'
                        and ref['index']==6 and j==6 and old<new<5)
            ref['progress']=list(b)
            ref['index']=item['group']
        result['active']=missions[selected]['name']
    return result


def previous_journal(here,trial,projection):
    if not re.fullmatch(r'trial-[a-z0-9_]{8}',trial):raise ValueError('Not a lab trial')
    base=here/trial
    def read(rel,limit=524288):
        f=base/rel
        if not f.is_file() or f.resolve()!=f or f.stat().st_size>limit:raise ValueError('Missing trial data')
        return f.read_text()
    if 'WORLD_SEED = WorldSeed(unrealsdk, INIT_WATCH, '+repr(projection)+",'Interlude_P')" not in read('travel.py'):
        raise ValueError('The source trial used another reference')
    join=[json.loads(line) for line in read('observer/join.jsonl').splitlines()]
    if not join or not (join[-1].get('join_event')=='PlayerRemoved' and join[-1].get('phase')=='post'
                         and join[-1].get('players')==0):
        raise ValueError('Trial has not ended normally')
    return resume(projection,[json.loads(line) for line in read('observer/mission.jsonl').splitlines()])


def restore_journals(here,trials,reference):
    """Validate each starting projection against the end of the preceding trial."""
    if not trials or len(trials)!=len(set(trials)):
        raise ValueError('Missing or repeated trial')
    current=reference
    for trial in trials:
        current=previous_journal(here,trial,current)
    return current
