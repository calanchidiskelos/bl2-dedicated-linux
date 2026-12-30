"""Summarize two local compare.jsonl streams. Never read a player profile."""
import argparse
import json
from pathlib import Path


def event_counts(row):
    return row.get('dialog',{}).get('counts',{})


def between(first,last):
    if first is None or last is None:return None
    before=event_counts(first)
    after=event_counts(last)
    if any(v>after.get(k,0) for k,v in before.items()):return None
    return {k:v-before.get(k,0) for k,v in after.items() if v>before.get(k,0)}


def numeric_range(rows,key):
    values=[row[key] for row in rows if type(row.get(key)) in (int,float)]
    return [min(values),max(values)] if values else None


def category(rows,kind):
    data=[s[kind] for s in rows if s.get(kind,{}).get('pawns',0)>0]
    fields=set().union(*(s.get('known',{}) for s in data))
    # These are repeated observations. Counts are not distinct NPCs.
    counts={}
    for key in sorted(fields):
        counts[key]=dict(positive=sum(s.get(key,0) for s in data),
                         known=sum(s.get('known',{}).get(key,0) for s in data))
    return dict(present=len(data),pawns=numeric_range(data,'pawns'),measurements=counts)


def summarize(rows):
    if not rows or len(rows)>=480 or any(r.get('seq')!=i for i,r in enumerate(rows)):
        raise ValueError('Missing, truncated or unordered comparison log')
    if sum('dialog_hooks' in r for r in rows)!=1:
        raise ValueError('Missing hook coverage')
    hooks=next(r['dialog_hooks'] for r in rows if 'dialog_hooks' in r)
    result=dict(dialog_hooks=hooks,stages={},timeline=[],garage={})
    for row in rows:
        if 'garage' in row:
            result['garage'][row['at']]=row['garage']
        if any(k in row for k in ('event','observer','journal_result','garage_error')):
            result['timeline'].append({k:row[k] for k in ('t','event','observer','journal_result',
                'world','state','validated','observers','garage_error') if k in row})
    # The pawn disappears before NumPlayers drops at logout. That transient
    # 'joining' observation belongs to teardown, not the login interval.
    phases=('baseline','joining','guest')
    groups={phase:[] for phase in phases}
    current_phase=0
    for row in rows:
        phase=row.get('phase')
        if phase not in groups:continue
        if phases.index(phase)<current_phase:break
        current_phase=phases.index(phase)
        groups[phase].append(row)
    previous=None
    for phase,selected in groups.items():
        if not selected:continue
        dialog=[x['dialog'] for x in selected if 'counts' in x.get('dialog',{})]
        valid=[x for x in selected if 'counts' in x.get('dialog',{})]
        ai=[x['ai'] for x in selected if x.get('ai',{}).get('incomplete') is False]
        current=valid[-1] if valid else None
        state=selected[-1]
        result['stages'][phase]=dict(samples=len(selected),t=numeric_range(selected,'t'),
            last=state['state'],mode=state.get('mode'),observers=state.get('observers'),
            directors=state.get('directors'),watchers=state.get('watchers'),
            complete_ai_samples=len(ai),
            ai={k:category(ai,k) for k in ('other_ai','hostile','deathtrap')},
            flags={k:ai[-1].get(k) for k in ('world','game')} if ai else None,
            dialog=dict(samples=len(dialog),enabled=sum(r.get('enabled') is True for r in dialog),
                use_sound=sum(r.get('use_sound') is True for r in dialog),
                talkers=numeric_range(dialog,'talkers'),live=numeric_range(dialog,'live'),
                speech=numeric_range(dialog,'speech'),active=numeric_range(dialog,'active'),
                known_manager=sum(r.get('manager') is True for r in dialog),
                counts_at_end=event_counts(current) if current else None,
                increments=between(previous or (valid[0] if valid else None),current)))
        if current is not None:previous=current
    return result


def read_summary(path):
    if path.stat().st_size>8*1024*1024:raise ValueError('Unexpected comparison size')
    return summarize([json.loads(x) for x in path.read_text().splitlines()])


def simulation_clock(rows,net):
    """Compare Unreal world time with monotonic time on a single Interlude visit."""
    begin='WillowGame.WillowCoopGameInfo:PostLogin'
    end='begin/WillowGame.WillowCoopGameInfo:Logout'
    def route(row):
        if row.get('net')!=net or row.get('local')!=net-1 or row.get('loading')!=0:return None
        committed=str(row.get('level')).lower()=='interlude_p'
        if net==2:return 'lan' if committed else None
        if net!=1:return None
        world=str(row.get('world')).lower()
        if world=='interlude_p':return 'direct'
        if (world=='loader' and committed and type(row.get('streaming')) is int
                and row['streaming']>0):return 'loader'
        return None
    starts=[i for i,r in enumerate(rows) if r.get('event')==begin and route(r)]
    stops=[i for i,r in enumerate(rows) if r.get('event')==end and route(r)]
    if len(starts)!=1 or len(stops)!=1 or stops[0]<=starts[0]:return None
    part=rows[starts[0]:stops[0]+1]
    initial_route=route(part[0])
    if any(route(r)!=initial_route or any(type(r.get(k)) not in (int,float) for k in ('seconds','wall'))
           for r in part):return None
    if any(b['seconds']<a['seconds'] or b['wall']<a['wall'] for a,b in zip(part,part[1:])):
        return None
    def interval(first,last):
        real=last['wall']-first['wall']
        game=last['seconds']-first['seconds']
        if real<=0:return None
        return dict(real_s=round(real,3),game_s=round(game,3),ratio=round(game/real,4))
    steady=next((x for x in part if x['wall']-part[0]['wall']>=40),None)
    return dict(session=interval(part[0],part[-1]),
                after_40s=interval(steady,part[-1]) if steady else None)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lan',type=Path)
    parser.add_argument('dedicated',type=Path)
    args=parser.parse_args()
    result={name:read_summary(path) for name,path in vars(args).items()}
    for name,net in [('lan',2),('dedicated',1)]:
        entry=result[name]['stages'].get('guest',{}).get('last',{})
        if entry.get('net')!=net or entry.get('local')!=net-1:
            parser.error('Both runs require a verified remote guest on Interlude')
        path=getattr(args,name).with_name('world.jsonl')
        if path.is_file() and path.stat().st_size<=8*1024*1024:
            result[name]['clock']=simulation_clock([json.loads(x) for x in path.read_text().splitlines()],net)
    print(json.dumps(result,sort_keys=True,allow_nan=False,indent=2))


if __name__=='__main__':main()
