"""Evaluate private session logs and native gameplay readiness on Windows."""
import json
import os
import stat


def summary(p):
    if not p.is_file():return ''
    with p.open('rb') as f:
        head=f.read(65536)
        if f.seek(0,2)>len(head):
            f.seek(max(f.tell()-65536,len(head)))
            head+=f.read()
        return head.decode('utf-8','replace')

def observations(path):
    if not path.is_file():
        return []
    try:
        if path.stat().st_size>524288:return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    except ValueError:
        return []

def normal_peer_allowed(staged,lan_rows,startup,udp_seconds,beacon_seconds):
    from normal_lan import normal_ready
    if not staged or not staged.is_file() or not normal_ready(lan_rows,udp_seconds,beacon_seconds):
        return False
    registered={row['guest_registered'] for row in startup if 'guest_registered' in row}
    return (len(registered)==29 and not any('guest_unavailable' in row for row in startup)
            and {'SaveGame','CanSaveGame','CreateSaveGameReplicationChannel','ApplyPlayerSaveGameData',
                 'ApplyInventorySaveGameData','ServerRequestMissionData'}<=registered)

def normal_outcome(rows):
    # A local host also logs in. Require the actual 1 -> 2 -> 1 transition.
    joined=False
    for row in rows:
        if row.get('net')!=2 or row.get('local')!=1:continue
        if row.get('event')=='WillowGame.WillowCoopGameInfo:PostLogin' and row.get('players')==2:
            joined=True
        if joined and row.get('event')=='WillowGame.WillowCoopGameInfo:Logout' and row.get('players')==1:
            return True
    return False


def origin_ready(rows):
    if not rows or not all(isinstance(row,dict) for row in rows):return False
    if any('origin_disabled' in row for row in rows):return False
    return next((row.get('origin_ready') is True for row in rows if not row.get('origin_pending')),False)


def mission_ready(rows,*,complete=False):
    """Only enable a guest after a stable, selected mission on the empty server."""
    if not rows or any(not isinstance(r,dict) or 'error' in r for r in rows):return False
    if complete:
        empty=dict(field=None,getter=None)
        return (len(rows)==2 and all(r.get('complete') is True for r in rows)
                and rows[0].get('before')==empty and 'saved' in rows[0] and rows[0]['saved'] is None
                and rows[1].get('retained')==empty and rows[1].get('ready') is True
                and rows[1].get('bound') is False)
    initial=[r['saved'] for r in rows if 'saved' in r]
    if len(initial)!=1 or type(initial[0]) is not int or not 0<=initial[0]<128:return False
    idx=initial[0]
    state=rows[-1].get('retained')
    return (any(type(r.get('candidate')) is int and r['candidate']==idx and r.get('eligible') is True for r in rows)
            and rows[-1].get('ready') is True and rows[-1].get('bound') is True and isinstance(state,dict)
            and all(type(state.get(k)) is int and state[k]==idx for k in ('field','getter')))


def announcement_ready(rows,level):
    """Verify the new session, twice after creation, before accepting a peer."""
    def correct(row):
        data=row.get('campaign')
        return (isinstance(data,dict) and data.get('verified') is True
                and type(data.get('mode')) is int and data['mode']==2
                and type(data.get('level')) is int and data['level']==level)
    if type(level) is not int or not 1<=level<=80 or not rows or any(not isinstance(r,dict) for r in rows):
        return False
    actions=[r for r in rows if 'action' in r]
    if [r['action'] for r in actions]!=['campaign_before','campaign_after','request','returned']:
        return False
    if not correct(actions[1]) or actions[-1].get('accepted') is not True:return False
    active=rows[rows.index(actions[-1])+1:]
    if len(active)<2 or not all(r.get('status')=='active' and correct(r) and
            type(r.get('t')) in (int,float) for r in active[-2:]):return False
    return 0<=active[-2]['t']<active[-1]['t']<float('inf')


def stations_ready(steps):
    """Require a fresh destination readback. Counts cannot prove client replication."""
    try:
        if any('error' in r for r in steps):return False
        before,after,retained=[r for r in steps if 'stations' in r]
        if ([r['stations'] for r in (before,after,retained)]!=['before','after','retained']
                or not before['t']<=after['t']<=retained['t']-8):return False
        if any(r['expected']!=73 or r['bytes']!=16 or r['extra']!=0 for r in (before,after,retained)):return False
        return all(r['entries']==r['matches']==r['bits']==73 for r in (after,retained))
    except (ValueError,TypeError,KeyError):return False


def selection_ready(rows):
    if not all(isinstance(x,dict) and (
            'join_status' in x or (x.get('join_event')=='UpdateStartGameState'
            and type(x.get('players')) is int and x['players']==0)) for x in rows):
        return False
    states=[x for x in rows if 'join_status' in x]
    return (len(states)==5 and [x['join_status'] for x in states]==['hooks','baseline','advance','advance','ready']
            and states[0].get('failures')==[] and states[0].get('waiting') is True
            and states[0].get('count')==36 and rows[-1] is states[-1]
            and all(type(x.get(k)) is int and x[k]==value
                    for x,value in zip(states[1:],(0,1,2,2)) for k in ('game_state','gri_state'))
            and all(type(states[-1].get(k)) is int and states[-1][k]==0 for k in ('local','players')))

def loader_ready(steps,events,*,require_early=True):
    """Confirm real Loader startup and journal order from two independent logs."""
    if not steps or not events or any(not isinstance(x,dict) or 'error' in x for x in steps+events):
        return False
    try:
        final=steps[-1]
        if (final['phase']!='retained' or final['verified'] is not True
                or final['local']!=0 or final['players']!=0):return False
        prepare,=[x for x in steps if x.get('ready') is True]
        commit,=[x for x in steps if 'request' in x]
        check,=[x for x in steps if x['phase']=='journal' and 'accepted' in x]
        mapped,=[x for x in steps if x.get('confirmed') is True]
        if (prepare['phase']!='journal' or commit['request']!='ServerTravel'
                or not check['accepted'] is True or not check['verified'] is True
                or check['validated'] is not True or not mapped['streaming']>0
                or not prepare['t']<=check['t']<=commit['t']<=mapped['t']<=final['t']
                or final['t']-mapped['t']<8):return False
        if [x.get('seq') for x in events]!=list(range(len(events))):return False
        journal,=[x for x in events if 'journal_result' in x and x.get('world')=='loader']
        if (journal['journal_result'] is not True or journal['validated'] is not True
                or journal.get('observers') or not prepare['t']<=journal['t']<=commit['t']):return False
        transit,=[x for x in steps if 'inherited' in x]
        if (type(transit['mode']) is not int or transit['mode'] not in (0,2)
                or not commit['t']<=transit['t']<=mapped['t']):return False
        applied=[x for x in events if 'journal_result' in x and x.get('world')=='interlude_p']
        # A tracker already validated before our readback is a different
        # startup path. Do not assign Loader's timestamps to it.
        if transit['inherited'] is not False:return False
        last,=applied
        if (last['journal_result'] is not True or last['validated'] is not True
                or not transit['t']<=last['t']<=mapped['t']
                or not isinstance(last.get('observers'),dict)):return False
        registrations=[x for x in events if 'observer' in x and x.get('world')=='interlude_p']
        if require_early and (last['observers'] or
                any(x['seq']<=last['seq'] for x in registrations)):return False
        if any(x['observer'] not in ('roland_after','ramp_after','roland_before','ramp_before')
               for x in registrations):return False
        for label in ('roland','ramp'):
            group=[x for x in registrations if x['observer'].startswith(label+'_')]
            if not group:return False
            for x in group:
                before=x['seq']<last['seq']
                if x['observer']!=label+('_before' if before else '_after'):return False
                if before and not last['observers'].get(x['observer']):return False
        latest=next(x for x in reversed(events) if 'state' in x)
        if (latest['t']<final['t'] or any(x['seq']>=latest['seq'] for x in registrations)
                or any(x.get('phase') in ('guest','joining') for x in events)):return False
        state=latest['state']
        return (latest['phase']=='baseline' and state['world']=='interlude_p' and state['level'] in (None,'interlude_p')
                and state['net']==1 and state['players']==0 and state['local']==0
                and state['validated'] is True and state['streaming']>0 and state['preparing']==0
                and latest['mode']==2)
    except (ValueError,TypeError,KeyError,StopIteration,IndexError):
        return False


def terminal_ready(rows,*,protected=False,reconnect=False,round_trip=False):
    return (not any(r.get('event')=='failed' for r in rows) and
            any(r.get('event')=='registered' and r.get('guards')==6 and r.get('seamless') is True
                and (not protected or (r.get('protected') is True and r.get('empty') is False))
                and (not reconnect or (r.get('reconnect') is True and r.get('protected') is False))
                and (r.get('round_trip',False) is round_trip)
                and r.get('world')=='interlude_p' for r in rows)
            and {r.get('key') for r in rows if r.get('event')=='station' and r.get('ok') is True}
                =={'interlude','sanctuary'})

def transition_count(log,transition):
    """Count complete engine transfers after the first real gameplay world."""
    from evidence import WORLD
    if transition not in ('exampleentry','loader'):return 0
    maps=[s.lower() for s in WORLD.findall(log)]
    if 'interlude_p' not in maps:return 0
    path=maps[maps.index('interlude_p'):]
    if path[:3]!=['interlude_p',transition,'sanctuaryair_p']:return 0
    return 2 if path[3:5]==[transition,'interlude_p'] else 1

def reconnect_gate(rows):
    phase='open'
    for row in rows:
        event=row.get('event')
        if event=='failed':return 'failed'
        if event=='departure':
            if phase!='open' or row.get('destination')!='SanctuaryAir_P' or row.get('leg')!=1:return 'failed'
            phase='pause'
        if event=='reopen':
            if (phase!='pause' or row.get('world')!='sanctuaryair_p' or row.get('verified') is not True
                    or row.get('missions')!=287 or row.get('stations')!=73 or row.get('local')!=0
                    or row.get('players')!=0 or row.get('leg')!=1):return 'failed'
            phase='reopen'
    return phase

TRIP_MAPS=('Interlude_P','SanctuaryAir_P','Interlude_P')

def roundtrip_gate(rows,*,empty=False):
    """Keep the original relay open between trips. Pause on each real departure."""
    phase='open'
    leg=1
    ready=stable=False
    cleanup_left=None
    for r in rows:
        if not isinstance(r,dict) or 'error' in r or type(r.get('leg')) is not int:return 'failed'
        event=r.get('event')
        if not isinstance(event,str) or event=='failed':return 'failed'
        if r['leg']!=leg:
            if not (leg==1 and stable and r['leg']==2):return 'failed'
            leg=2
            ready=stable=False
            cleanup_left=None
        src,dst=TRIP_MAPS[leg-1:leg+1]
        prior,pause,opened=('open','pause','reopen') if leg==1 else ('reopen','pause2','reopen2')
        if event=='armed':
            if empty or phase!=prior or ready or r.get('world')!=src.lower():return 'failed'
            ready=True
        elif event=='departure':
            if (phase!=prior or not (ready or empty) or r.get('world')!=src.lower()
                    or r.get('destination')!=dst):return 'failed'
            phase=pause
        elif event in ('cleanup_requested','cleanup_followup','reopen','stable','empty_stable'):
            if r.get('world')!=dst.lower() or r.get('local')!=0:return 'failed'
            if event=='cleanup_requested':
                if phase!=pause or cleanup_left is not None or r.get('players')!=0:return 'failed'
                requests=r.get('requests',1)
                if type(requests) is not int or requests not in (1,2):return 'failed'
                cleanup_left=requests-1
                continue
            if event=='cleanup_followup':
                if (phase!=pause or cleanup_left!=1 or r.get('players')!=0
                        or type(r.get('requests')) is not int or r['requests']!=2):return 'failed'
                cleanup_left=0
                continue
            if r.get('verified') is not True or r.get('missions')!=287 or r.get('stations')!=73:
                return 'failed'
            if event=='reopen':
                if phase!=pause or cleanup_left!=0 or r.get('players')!=0:return 'failed'
                phase=opened
            else:
                if phase!=opened or stable or empty!=(event=='empty_stable'):return 'failed'
                if empty:
                    if (r.get('players')!=0 or type(r.get('seconds')) not in (int,float)
                            or not 80<=r['seconds']<float('inf')):return 'failed'
                elif r.get('players')!=1 or r.get('level')!=50 or r.get('equipped') is not True:
                    return 'failed'
                stable=True
    return phase

_RESET_STEPS=('selection_reload','selection_fresh','selection_restored','manual_ready')

def selection_resets(rows):
    """Validate all partial reset histories before opening any slot. No new trip."""
    from guest_travel_evidence import _counts,_time
    progress={}
    previous=-1
    reopened=set()
    left=set()
    stable=set()
    for r in rows:
        if not isinstance(r,dict) or 'error' in r or r.get('event')=='failed':return None
        leg=r.get('leg')
        event=r.get('event')
        if type(leg) is not int or leg not in (1,2):return None
        if event=='reopen':
            if leg in reopened:return None
            reopened.add(leg)
        if event=='leaving' and r.get('method')=='Logout' and leg in reopened and leg not in stable:
            if leg in left:return None
            left.add(leg)
        if event=='stable':
            if leg in progress and progress[leg]!='manual_ready':return None
            stable.add(leg)
        if event not in _RESET_STEPS:continue
        if (leg not in left or leg in stable or r.get('world')!=TRIP_MAPS[leg].lower()
                or not _time(r.get('wall')) or r['wall']<previous):return None
        previous=r['wall']
        i=_RESET_STEPS.index(event)
        if progress.get(leg)!=(_RESET_STEPS[i-1] if i else None):return None
        if i==0 and not _counts(r,players=0,local=0):return None
        if i==1 and not _counts(r,game_state=0,gri_state=0):return None
        if i>=2 and (not _counts(r,game_state=2,gri_state=2) or r.get('verified') is not True):return None
        if i==3 and (not _counts(r,players=0,local=0,level=50,missions=287,stations=73,
                                     open_slots=1,admission=leg+1+len(progress))
                     or r.get('selection_verified') is not True or r.get('lan') is not True):return None
        progress[leg]=event
    return progress

def permit_search(rows,state,*,selection=False):
    """Only one explicit fresh search per destination and never after stability."""
    leg={'reopen':1,'reopen2':2}.get(state)
    if not leg:return 0
    active=[r for r in rows if r.get('leg')==leg]
    if selection:
        progress=selection_resets(rows)
        return leg if (progress and progress.get(leg)=='manual_ready'
                       and not any(r.get('event')=='stable' for r in active)) else 0
    matches=[i for i,r in enumerate(active) if r.get('event')=='manual_ready']
    if len(matches)!=1:return 0
    i=matches[0]
    marker=active[i]
    if not all(marker.get(k)==v for k,v in dict(local=0,players=0,world=TRIP_MAPS[leg].lower(),
            missions=287,stations=73,level=50,game_state=4,gri_state=4,open_slots=1).items()):return 0
    if marker.get('lan') is not True or marker.get('verified') is not True:return 0
    if any(r.get('event') in ('stable','failed') for r in active):return 0
    prior=[r.get('event') for r in active[:i]]
    if 'reopen' not in prior or 'leaving' not in prior[prior.index('reopen')+1:]:return 0
    return leg

def reconnect_log_gate(path,*,round_trip=False):
    """Only trust complete, append-only snapshots from the registered terminal."""
    stamp=None
    snapshot=b''
    state='failed'
    def gate():
        nonlocal stamp,snapshot,state
        try:
            info=path.lstat()
            key=(info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)
            if stamp==key:return state
            if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=524288:return 'failed'
            if stamp and stamp[:2]!=key[:2]:return 'failed'
            with path.open('rb') as fp:
                data=fp.read(524289)
            if len(data)>524288 or not data.startswith(snapshot) or not data.endswith(b'\n'):
                return 'failed'
            rows=[json.loads(line) for line in data.splitlines()]
            if (any(not isinstance(r,dict) or not isinstance(r.get('event'),str)
                    or 'error' in r for r in rows) or not terminal_ready(rows,reconnect=True,round_trip=round_trip)):
                return 'failed'
            state=roundtrip_gate(rows) if round_trip else reconnect_gate(rows)
            if round_trip and os.environ.get('BL2_LAB_RESUME')=='1':
                selection=os.environ.get('BL2_SELECTION_RECOVERY')=='1'
                if selection:
                    resets=selection_resets(rows)
                    if resets is None:return 'failed'
                    leg={'reopen':1,'reopen2':2}.get(state)
                    gate.reset_leg=leg if leg in resets else 0
                gate.search_leg=permit_search(rows,state,selection=selection)
            stamp,snapshot=key,data
            return state
        except (OSError,ValueError,TypeError,RecursionError):
            return 'failed'
    return gate

def retained_announcement(travel,*,round_trip=False):
    if not isinstance(travel,list) or any(not isinstance(r,dict) or r.get('event')=='failed' for r in travel):return False
    entries=[r for r in travel if r.get('event')=='lan_check']
    expected=[]
    for leg in (1,2) if round_trip else (1,):
        src,dst=TRIP_MAPS[leg-1:leg+1]
        expected.extend([(leg,'departure',src.lower()),(leg,'reopen',dst.lower()),
                         (leg,'retained',dst.lower())])
    return ([(r.get('leg',1),r.get('stage'),r.get('world')) for r in entries]==expected
        and all(r.get('verified') is True for r in entries)
        and all(type(r.get('seconds')) in (int,float) and 0<=r['seconds']<float('inf') for r in entries)
        and all(a['seconds']<b['seconds'] and b['seconds']>=80 for a,b in zip(entries[1::3],entries[2::3])))

def relay_verified(traffic,legs):
    starts=traffic.get('reopens',[])
    if legs not in (1,2) or len(starts)!=legs or not {'to_game','from_game'}<=traffic.keys():return False
    samples=[(0,0),*starts,(traffic['to_game'],traffic['from_game'])]
    return all(a<c and b<d for (a,b),(c,d) in zip(samples,samples[1:]))

def selection_path(path,travel):
    """Allow exactly one extra instance of a destination with a proven reset."""
    resets=selection_resets(travel)
    if resets is None or any(v!='manual_ready' for v in resets.values()):return False
    expected=[name.lower() for leg,name in enumerate(TRIP_MAPS) for _ in range(1+(leg in resets))]
    return expected[0] in path and path[path.index(expected[0]):]==expected

def selection_recovered(travel,worlds,startup,traffic):
    """Measure successful admissions independently, excluding each failed interval."""
    from guest_travel_evidence import _counts,_time
    from reconnect_evidence import _SAVE_EVENTS,_transfer_times,roundtrip_timeline
    resets=selection_resets(travel)
    if (not resets or any(v!='manual_ready' for v in resets.values())
            or roundtrip_gate(travel)!='reopen2' or not relay_verified(traffic,2)
            or [r.get('leg') for r in travel if r.get('event')=='stable']!=[1,2]
            or any(not isinstance(r,dict) or 'error' in r for r in [*worlds,*startup])):
        return False
    config=[r for r in travel if r.get('event')=='registered']
    if (len(config)!=1 or config[0].get('lab_resume') is not True
            or config[0].get('selection_recovery') is not True):return False
    expected=[('manual_'+event,leg) for leg in resets for event in ('search','answer')]
    if traffic.get('manual')!=expected:return False
    for leg in resets:
        before=traffic['reopens'][leg-1]
        after=traffic['reopens'][1] if leg==1 else (traffic['to_game'],traffic['from_game'])
        middle=traffic.get('answered',{}).get(leg)
        if not middle or not all(a<b<c for a,b,c in zip(before,middle,after)):return False

    route=[(leg,leg in resets and not retry) for leg in (0,1,2) for retry in range(1+(leg in resets))]
    pre=[r for r in worlds if r.get('event')=='begin/Engine.GameInfo:PreLogin']
    post=[r for r in worlds if r.get('event')=='WillowGame.WillowCoopGameInfo:PostLogin']
    starts=[r for r in startup if r.get('guest_boundary')=='prelogin']
    if (not len(pre)==len(post)==len(starts)==len(route)
            or not all(_time(r.get('wall')) for r in pre+post)
            or not all(_time(r.get('t')) for r in starts)):return False
    removed=[]
    for i,(leg,interrupted) in enumerate(route):
        target=TRIP_MAPS[leg].lower()
        begin,joined=pre[i]['wall'],post[i]['wall']
        end=pre[i+1]['wall'] if i+1<len(pre) else float('inf')
        if (not begin<joined<end or str(pre[i].get('world')).lower()!=target
                or str(post[i].get('world')).lower()!=target
                or not _counts(pre[i],players=0,local=0) or not _counts(post[i],players=1,local=0)):
            return False
        upper=starts[i+1]['t'] if i+1<len(starts) else float('inf')
        seen=_transfer_times(startup,i+1,starts[i]['t'],upper,{})
        if not all(k in seen for k in (_SAVE_EVENTS[:3] if interrupted else _SAVE_EVENTS)):
            return False
        if not interrupted:continue
        marker={r['event']:r for r in travel if r.get('leg')==leg}
        reset=marker['selection_reload'].get('wall')
        ready=marker['manual_ready'].get('wall')
        exits=[r for r in worlds if r.get('event')=='WillowGame.WillowCoopGameInfo:Logout'
               and _time(r.get('wall')) and joined<r['wall']<end]
        if (len(exits)!=1 or not _counts(exits[0],local=0,players=0) or
                not marker['reopen']['wall']<begin<joined<exits[0]['wall']<reset<ready<end or
                not _counts(marker['manual_ready'],admission=i+2)):
            return False
        if any(not _counts(r,local=0,players=0) for r in worlds
               if _time(r.get('wall')) and reset<=r['wall']<end):return False
        removed.append((begin,end))
    # Keep both real departures, their original reopen events and all samples
    # from successful logins. A partial confirmation before recovery cannot count.
    def retained(row):
        return not any(start<=row.get('wall',-1)<stop for start,stop in removed)
    return roundtrip_timeline([r for r in travel if retained(r)],
                              [r for r in worlds if retained(r)])['sustained']

def recovery_ready(travel,worlds,traffic):
    """Only reopen after the first relay ended and an empty final world was measured again."""
    if (traffic.get('eof') is not True or not relay_verified(traffic,2)
            or roundtrip_gate(travel)!='reopen2' or not terminal_ready(travel,reconnect=True,round_trip=True)
            or not worlds or not isinstance(worlds[-1],dict)):
        return False
    configs=[r for r in travel if r['event']=='registered']
    if (len(configs)!=1 or configs[0].get('recover_dust') is not True
            or configs[0].get('native_rejoin') is not True or configs[0].get('empty') is not False):
        return False
    events=[r for r in travel if r['leg']==2 and r['event'] in
            ('reopen','leaving','recovery_ready','confirmed','settled','stable')]
    steps=[r['event'] if r['event']!='leaving' else r.get('method') for r in events]
    if steps not in (['reopen','Destroyed','Logout','recovery_ready'],
                     ['reopen','Logout','recovery_ready']):
        return False
    marker=events[-1]
    last=worlds[-1]
    if (marker.get('verified') is not True or marker.get('lan') is not True
            or marker.get('world')!='interlude_p' or str(last.get('world')).lower()!='interlude_p'
            or last.get('game')!='WillowCoopGameInfo'):
        return False
    for row,fields in ((marker,dict(players=0,local=0,missions=287,stations=73,level=50,
                                   game_state=4,gri_state=4,open_slots=1)),
                       (last,dict(net=1,limit=1,players=0,local=0,identities=0,loading=0))):
        if any(type(row.get(k)) is not int or row[k]!=v for k,v in fields.items()):return False
        if any(type(row.get(k)) not in (float,int) or not 0<=row[k]<float('inf')
               for k in ('wall','seconds')):return False
    return all(0<last[k]-marker[k]<=12 for k in ('wall','seconds'))
