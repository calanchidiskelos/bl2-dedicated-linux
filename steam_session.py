"""Only runs inside the private network namespace. Summarize evidence, never print Steam identities."""
from pathlib import Path
import os,json,subprocess as sp,time,stat,socket
from observe import local_ports
from evidence import assess,exit_status,lan_ready,content_enumerated,campaign_ready,publication_evidence
root=Path('/home/bl2/.steam/debian-installation')
apps=root/'steamapps'
game=apps/'common/Borderlands 2'
prefix=apps/'compatdata/49520'

def seed_copy(folder,seed):
    docs=folder/'pfx/drive_c/users/steamuser/Documents'
    if not docs.is_dir():
        return None
    src,=seed.glob('*/Save0001.sav')
    if not (src.parent.name.isdigit() and len(src.parent.name)==17 and
            src.resolve()==src and src.is_file() and 24<src.stat().st_size<=262168):
        raise ValueError('Invalid private reference')
    destination=docs/'My games/Borderlands 2/WillowGame/SaveData'/src.parent.name/src.name
    if destination.resolve()!=destination or folder.resolve()!=folder:
        raise ValueError('Unexpected save destination')
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with destination.open('xb') as fp:fp.write(src.read_bytes())
    return destination

def shutdown():
    path=Path.home()/'.steam/steam.pipe'
    # Do not signal a reader outside this PID namespace. A stale named pipe
    # can survive a previous launch in the private client's home.
    if not owned_fifo(path):
        return
    if path.is_fifo():
        try:
            fd=os.open(path,os.O_WRONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
            try:
                if stat.S_ISFIFO(os.fstat(fd).st_mode) and owned_fifo(path,fd):
                    os.write(fd,b'steam -shutdown\n')
            finally:os.close(fd)
        except OSError:pass

def owned_fifo(path, fd=None):
    try:
        info=path.lstat()
        if not stat.S_ISFIFO(info.st_mode):
            return False
        if fd is not None and not os.path.samestat(info,os.fstat(fd)):
            return False
        for proc in Path('/proc').glob('[0-9]*'):
            try:
                if (proc/'comm').read_text().strip()!='steam':
                    continue
                for opened in (proc/'fd').iterdir():
                    if os.path.samestat(info,opened.stat()):
                        return True
            except OSError:
                continue
    except OSError:
        pass
    return False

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
                elif r.get('players')!=1 or r.get('level')!=51 or r.get('equipped') is not True:
                    return 'failed'
                stable=True
    return phase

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

def process_stamp(proc):
    # Field 22, counted after the closing parenthesis of the process name.
    # Keep the identifier private and report only whether it stayed the same.
    return proc.name,int((proc/'stat').read_text().rsplit(')',1)[1].split()[19])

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
    for row,fields in ((marker,dict(players=0,local=0,missions=287,stations=73,level=51,
                                   game_state=4,gri_state=4,open_slots=1)),
                       (last,dict(net=1,limit=1,players=0,local=0,identities=0,loading=0))):
        if any(type(row.get(k)) is not int or row[k]!=v for k,v in fields.items()):return False
        if any(type(row.get(k)) not in (float,int) or not 0<=row[k]<float('inf')
               for k in ('wall','seconds')):return False
    return all(0<last[k]-marker[k]<=12 for k in ('wall','seconds'))

def run(emit,watch=False):
    if any(prefix.iterdir()) or any(p.exists()!=watch for p in (game/'Binaries/Win32/ddraw.dll',game/'Binaries/Win32/Plugins',game/'sdk_mods')):
        raise SystemExit('Game environment is not clean')
    if watch and sorted(p.name for p in (game/'sdk_mods').iterdir())!=['__main__.py']:
        raise SystemExit('Unexpected SDK modification')
    if [v for k,v in socket.if_nameindex()]!=['lo']:raise SystemExit('Not offline')
    hidden={'stdout':sp.DEVNULL,'stderr':sp.DEVNULL}
    Path('/tmp/.X11-unix').mkdir(mode=0o700,exist_ok=True)
    x=sp.Popen(['Xvfb',os.environ['DISPLAY'],'-nolisten','tcp','-screen','0','960x600x24','-noreset','-extension','MIT-SHM'],**hidden)
    for _ in range(60):
        if Path('/tmp/.X11-unix/X71').is_socket():break
        time.sleep(.1)
    if x.poll() is not None or not Path('/tmp/.X11-unix/X71').is_socket():raise SystemExit('No display')
    wm=sp.Popen(['/opt/bl2/usr/bin/openbox','--sm-disable'],env={**os.environ,'XDG_DATA_DIRS':'/opt/bl2/usr/share:/usr/share'},**hidden)
    target=os.environ['BL2_LAB_LEVEL']
    menu=os.environ.get('BL2_LAB_MENU')=='1'
    view=None
    if menu and os.environ.get('BL2_MENU_VIEW')=='1':
        from menu_view import MenuView
        view=MenuView()
    args=['/usr/games/steam','-offline','-silent','-language','italian','-applaunch','49520']
    args+=['-BL2LabMenu'] if menu else ['server',target+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1']
    emit(requested_offline=True,new_prefix=True,launch='menu' if menu else 'server',requested_map=target)
    start=time.monotonic()
    prev=None
    ever=False
    last_game=0
    base=Path('/tmp/steam-49520.log')
    udp_since=None
    s=''
    udp_seconds=peak_udp=0
    listing=os.environ.get('BL2_LISTING_ONLY')=='1'
    peer=Path('/run/bl2-peer').is_dir()
    guest=peer and not listing
    replies=[]
    traffic={}
    seed=Path('/run/bl2-seed')
    staging=seed.is_dir()
    campaign=os.environ.get('BL2_CAMPAIGN_GUEST')=='1'
    normal=os.environ.get('BL2_LISTEN_GUEST')=='1'
    via_loader=os.environ.get('BL2_VIA_LOADER')=='1'
    complete=os.environ.get('BL2_COMPLETED_WORLD')=='1'
    reference_level=int(os.environ['BL2_REFERENCE_LEVEL']) if complete else None
    first_layer=os.environ.get('BL2_FIRST_LAYER')=='1' or os.environ.get('BL2_DEFER_SCENES')=='1'
    route=os.environ.get('BL2_ROUTE_CHECK')=='1'
    terminal=os.environ.get('BL2_GUEST_TRAVEL')=='1'
    reconnect=os.environ.get('BL2_RECONNECT')=='1'
    round_trip=os.environ.get('BL2_ROUND_TRIP')=='1'
    recover_dust=os.environ.get('BL2_RECOVER_DUST')=='1'
    recovery_started=False
    recovery_ports=set()
    retry_traffic={}
    if recover_dust and not (round_trip and guest and campaign and terminal
            and os.environ.get('BL2_NATIVE_REJOIN')=='1' and os.environ.get('BL2_DISCOVERY')=='1'
            and os.environ.get('BL2_PRIVATE_BROADCAST')=='1'):
        raise SystemExit('Missing Dust recovery checks')
    legs=2 if round_trip else 1
    process_key=None
    unchanged=True
    if round_trip and not (reconnect and os.environ.get('BL2_EMPTY_CLEANUP')=='1'
            and (not route or os.environ.get('BL2_EMPTY_LAN_CHECK')=='1')):
        raise SystemExit('Missing round trip checks')
    if reconnect and not terminal:raise SystemExit('Missing terminal checks')
    if terminal and not (via_loader and complete and not listing and not normal and
                         ((route and not peer) or (not route and campaign and guest))):
        raise SystemExit('Invalid terminal route')
    if os.environ.get('BL2_GARAGE_EVENT')=='1' and (not complete or peer or first_layer or normal
            or campaign or route or os.environ.get('BL2_REFRESH_DYNAMIC')=='1'):
        raise SystemExit('Garage event requires a standalone completed world')
    if listing and (not peer or not complete or campaign or normal or route):
        raise SystemExit('Invalid search-only experiment')
    if os.environ.get('BL2_REFRESH_DYNAMIC')=='1' and (not complete or guest or first_layer or normal or campaign or route):
        raise SystemExit('Dynamic refresh requires the empty completed world')
    if route and (not complete or guest or first_layer or normal or campaign):
        raise SystemExit('Route check is only for the empty completed world')
    if complete and (not via_loader or os.environ.get('BL2_MISSION_TRACK')!='1'
                     or os.environ.get('BL2_JOIN_FLOW')!='selection' or os.environ.get('BL2_MISSION_COUNT')!='287'):
        raise SystemExit('Invalid completed experiment')
    if via_loader and (menu or staging or target!='Interlude_P' or guest!=campaign):
        raise SystemExit('Invalid dedicated Loader trial')
    if normal and not (watch and menu and guest and staging and view and not campaign
            and os.environ.get('BL2_DISCOVERY')=='1' and os.environ.get('BL2_PRIVATE_BROADCAST')=='1'):
        raise SystemExit('Normal LAN requires an isolated host and guest')
    if campaign and (not guest or staging or menu or target not in ('Glacial_P','Interlude_P')):
        raise SystemExit('Private LAN campaign cannot mount a save')
    expected=int(os.environ['BL2_MISSION_COUNT']) if campaign or via_loader else 0
    if staging and not normal and (guest or menu or os.environ.get('BL2_INIT_COMPATIBILITY')!='1'):
        raise SystemExit('Incompatible trial')
    staged=None
    link=None
    ended=None
    discovery=os.environ.get('BL2_DISCOVERY')=='1'
    beacon_since=None
    beacon_seconds=0
    announced=False
    # Allow a slow first DLC load, then the same limited guest window as before.
    deadline=start+(2200 if normal else 795 if guest else 285 if view else 142 if os.environ.get('BL2_DLC_TRACE')=='1' else 120 if discovery else 180)
    if guest and round_trip and os.environ.get('BL2_NATIVE_REJOIN')=='1':
        deadline=start+(1290 if recover_dust else 925)
    if staging and os.environ.get('BL2_WORLD_SEED')=='1':deadline=start+161
    selecting=os.environ.get('BL2_JOIN_FLOW')=='selection'
    shot_origin=os.environ.get('BL2_SHOT_ORIGIN')=='1'
    if selecting and not guest:deadline=start+(202 if os.environ.get('BL2_VIA_LOADER')=='1' else 175)
    if route:
        long_check=round_trip and os.environ.get('BL2_TRAVEL_PURGE_WINDOW')=='1'
        deadline=start+(520 if long_check else 395 if round_trip else 275 if reconnect else 216)
    steam=sp.Popen(args,**hidden)
    audio_at=30 if os.environ.get('BL2_LAB_AUDIO')=='1' else None
    try:
        while time.monotonic()<deadline:
            now=time.monotonic()
            t=round(now-start,1)
            names=[]
            processes=[]
            for pid in Path('/proc').glob('[0-9]*'):
                try:
                    name=(pid/'comm').read_text().strip().lower()
                    names.append(name)
                    if round_trip and name=='borderlands2.ex':processes.append(process_stamp(pid))
                except OSError:pass
            bl2='borderlands2.ex' in names
            if round_trip and (process_key is not None or (bl2 and udp_since is not None)):
                if len(processes)!=1 or (process_key is not None and processes[0]!=process_key):
                    unchanged=False
                    emit(process_changed=True)
                    break
                process_key=processes[0]
            if bl2 and audio_at is not None and t>=audio_at:
                audio_at=t+30
                try:
                    from private_audio import inspect_audio
                    emit(private_audio=inspect_audio(),elapsed=t)
                except Exception:
                    audio_at=None
                    emit(audio_probe_unavailable=True)
            if staging and staged is None:
                staged=seed_copy(prefix,seed)
                if staged is not None:emit(staged_reference=True,elapsed=t,already_in_game=bl2)
            if view and bl2 and link is None:
                view.check(emit)
                if (Path('/run/bl2-view/finish').is_file() and t>=130):
                    emit(menu_observation_complete=True)
                    break
            if bl2:ever=True; last_game=now
            ports=local_ports()
            if bl2 and ('udp',14001) in ports:
                if beacon_since is None:
                    beacon_since=now
                    emit(beacon_14001=True,elapsed=t)
                beacon_seconds=now-beacon_since
            else:
                if beacon_since is not None:emit(beacon_14001=False,elapsed=t)
                beacon_since=None
                beacon_seconds=0
            logs=list(prefix.glob('pfx/drive_c/users/*/Documents/My [Gg]ames/Borderlands 2/WillowGame/Logs/Launch.log'))
            s=summary(logs[0]) if logs else ''
            state=(int(t//10), 'steam' in names,'launcher.exe' in names,bl2,bool(logs),bool(s),('udp',7777) in ports)
            if not (bl2 and state[-1]):
                udp_since=None
            elif udp_since is None:
                udp_since=now
            udp_seconds=now-udp_since if udp_since is not None else 0
            peak_udp=max(udp_seconds,peak_udp)
            if not route and (guest or discovery) and link is None and udp_seconds>=10 and not announced:
                snap=observations(game/'sdk_mods/world.jsonl')
                lan_rows=observations(game/'sdk_mods/lan.jsonl') if discovery else []
                available=not discovery or lan_ready(lan_rows,beacon_seconds)
                if terminal:
                    travel=observations(game/'sdk_mods/guest_travel.jsonl')
                    available=available and terminal_ready(travel,protected=not reconnect,reconnect=reconnect,round_trip=round_trip)
                if selecting:
                    available=available and selection_ready(observations(game/'sdk_mods/join.jsonl'))
                if shot_origin:
                    available=available and origin_ready(observations(game/'sdk_mods/origin.jsonl'))
                if os.environ.get('BL2_MISSION_TRACK')=='1':
                    available=available and mission_ready(observations(game/'sdk_mods/mission.jsonl'),complete=complete)
                if guest and os.environ.get('BL2_REFRESH_CONTENT')=='1':
                    available=available and content_enumerated(lan_rows)
                if via_loader:
                    steps=observations(game/'sdk_mods/loader.jsonl')
                    events=observations(game/'sdk_mods/compare.jsonl')
                    available=available and loader_ready(steps,events,require_early=first_layer)
                    if complete:available=available and stations_ready(steps) and announcement_ready(lan_rows,reference_level)
                if campaign or via_loader:
                    available=available and campaign_ready(snap,observations(game/'sdk_mods/dlc.jsonl'),
                        observations(game/'sdk_mods/startup.jsonl'),expected,target,complete=complete)
                if normal:
                    if normal_peer_allowed(staged,lan_rows,observations(game/'sdk_mods/startup.jsonl'),
                            udp_seconds,beacon_seconds):
                        announced=True
                        deadline=min(deadline,now+795)
                        emit(normal_lan=True,local=1,lan_ready=True)
                elif available and assess(s,snap,udp_seconds,target)['dedicated']:
                    announced=True
                    if via_loader:emit(loader_confirmed=True,early_journal=loader_ready(steps,events))
                    if complete:emit(completed_world=True,stations=73,no_active=True,
                                     advertised_playthrough=2,advertised_level=reference_level)
                    if listing:deadline=min(start+375,now+195)
                    elif complete and not guest:deadline=min(deadline,now+12)
                    if campaign:emit(campaign_ready=True,missions=expected,dlc=36,compatibility=21,local=0)
                    emit(dedicated_map=target,server_no_local_player=True,lan_ready=discovery)
                if peer and announced:
                    from threading import Thread
                    from lan_peer import listen
                    broadcast=os.environ.get('BL2_PRIVATE_BROADCAST')=='1'
                    def relay():
                        def relay_event(**values):
                            if values.get('link')=='client_eof':traffic['eof']=True
                            if terminal and 'from_game' in values:
                                traffic.update({k:values[k] for k in ('from_game','to_game')})
                                if values.get('link')=='reopen':
                                    traffic.setdefault('reopens',[]).append((values['to_game'],values['from_game']))
                            emit(**values)
                        options={'gate':reconnect_log_gate(game/'sdk_mods/guest_travel.jsonl',round_trip=round_trip),
                                 'round_trip':round_trip} if reconnect else {}
                        if recover_dust:options['recovery_ports']=recovery_ports
                        replies.append(listen(deadline,relay_event,discovery,broadcast,search_only=listing,**options))
                    link=Thread(target=relay,daemon=True)
                    link.start()
            if guest and t>(1400 if normal else 215 if campaign else 160) and link is None:break
            if via_loader and link is None and any('error' in row for row in observations(game/'sdk_mods/loader.jsonl')):
                emit(loader_aborted=True)
                break
            if terminal and link is None and any(r.get('event')=='failed' for r in observations(game/'sdk_mods/guest_travel.jsonl')):
                emit(terminal_aborted=True)
                break
            if route and any(row.get('route_done') for row in observations(game/'sdk_mods/loader.jsonl')):
                break
            if route and reconnect and udp_seconds>=10 and any(row.get('event')=='empty_stable'
                    and row.get('leg')==legs
                    for row in observations(game/'sdk_mods/guest_travel.jsonl')):
                break
            if complete and not route and link is None and any(row.get('action')=='failed'
                    for row in observations(game/'sdk_mods/lan.jsonl')):
                emit(announcement_aborted=True)
                break
            if recovery_started and link.is_alive():
                # Do not keep accepting a search after the in-game recovery
                # window expired. A pending player still needs time to exit.
                travel=observations(game/'sdk_mods/guest_travel.jsonl')
                if any(r.get('event')=='failed' for r in travel):
                    recent=observations(game/'sdk_mods/world.jsonl')
                    if recent and recent[-1].get('players')==0:
                        emit(recovery_aborted=True)
                        break
            if link is not None and not link.is_alive():
                if ended is None:ended=now
                retry=(recover_dust and not recovery_started and traffic.get('eof') is True
                       and relay_verified(traffic,2) and len(recovery_ports)==4)
                if (retry and bl2 and unchanged and process_key is not None and udp_seconds>=10
                        and beacon_seconds>=2 and deadline-now>=345):
                    travel=observations(game/'sdk_mods/guest_travel.jsonl')
                    snap=observations(game/'sdk_mods/world.jsonl')
                    if any(r.get('event') in ('failed','stable') and r.get('leg')==2 for r in travel):
                        break
                    if recovery_ready(travel,snap,traffic) and assess(s,snap,udp_seconds,target)['dedicated']:
                        # The first listener has returned and unlinked its private socket.
                        # The manual channel has no travel permissions or further retries.
                        recovery_started=True
                        ended=None
                        def recovery_relay():
                            def report(**values):
                                if 'from_game' in values:retry_traffic.update(values)
                                emit(**dict(values,recovery=True))
                            listen(min(deadline,time.monotonic()+345),report,True,True,
                                   recovery=True,recovery_ports=recovery_ports)
                        link=Thread(target=recovery_relay,daemon=True)
                        link.start()
                        continue
                if listing or now-ended>=(95 if retry else 15):break
            if prev!=state:
                emit(elapsed=t,steam=state[1],launcher=state[2],game=bl2,game_log=bool(logs),log_size=len(s),local_7777=state[-1])
                prev=state
            if steam.poll() is not None and 'steam' not in names and t>6:break
            if ever and not bl2 and now-last_game>4:break
            if t>110 and not ever and not state[2]:break
            time.sleep(.15 if staging and staged is None else .5)
        if staging:
            emit(reference_unchanged=bool(staged and staged.is_file() and
                 staged.read_bytes()==next(seed.glob('*/Save0001.sav')).read_bytes()))
        proton=summary(base)
        rows=observations(game/'sdk_mods/world.jsonl') if watch else []
        result=assess(s,rows,udp_seconds,target)
        if reconnect:result=assess(s,rows,udp_seconds,TRIP_MAPS[legs])
        if normal:
            result={'normal_lan':announced,'guest_roundtrip':normal_outcome(rows)}
        elif menu:
            from evidence import menu_observed
            result['menu_observed']=menu_observed(s,rows) and not peak_udp
        if route:
            from evidence import route_ready
            result['route_verified']=bool(bl2 and result['dedicated'] and 'fatal error' not in proton.lower()
                and not (logs and any(logs[0].parent.glob('*.dmp')))
                and route_ready(observations(game/'sdk_mods/loader.jsonl'),rows))
        elif discovery:
            result['lan_ready']=announced
        if listing:
            result['listing_verified']=bool(announced and replies==[True] and result['dedicated']
                and announcement_ready(observations(game/'sdk_mods/lan.jsonl'),reference_level)
                and not any(r.get('players') or r.get('local') for r in rows))
        if selecting and guest:
            result['publication']=publication_evidence(observations(game/'sdk_mods/join.jsonl'))
        if terminal:
            travel=observations(game/'sdk_mods/guest_travel.jsonl')
            result['terminal_ready']=terminal_ready(travel,protected=guest and not reconnect,reconnect=reconnect,round_trip=round_trip)
            transition='loader' if os.environ.get('BL2_LOADER_TRANSITION')=='1' else 'exampleentry'
            result['transition_count']=transition_count(s,transition)
            if reconnect:
                from evidence import WORLD
                path=[p.lower() for p in WORLD.findall(s)]
                if round_trip:
                    result['same_process']=unchanged and process_key is not None
                    result['round_trip']=True
                gate_state=roundtrip_gate(travel,empty=route) if round_trip else reconnect_gate(travel)
                restart_ok=(result['terminal_ready'] and bl2 and result['dedicated']
                            and (not round_trip or result['same_process'])
                            and gate_state==('reopen2' if round_trip else 'reopen')
                            and path[-(legs+1):]==[p.lower() for p in TRIP_MAPS[:legs+1]]
                            and all(any(r.get('method')=='ProcessClientTravel' and r.get('leg')==leg
                                and r.get('seamless') is False for r in travel) for leg in range(1,legs+1))
                            and 'fatal error' not in proton.lower() and not (logs and any(logs[0].parent.glob('*.dmp'))))
                result['reopened']=bool(restart_ok)
                if route:
                    result['route_verified']=bool(restart_ok and not any(r.get('players') or r.get('local') for r in rows)
                        and [r.get('leg') for r in travel if r.get('event')=='empty_stable'
                            and r.get('seconds',0)>=80 and r.get('verified') is True]==list(range(1,legs+1)))
                    if os.environ.get('BL2_EMPTY_LAN_CHECK')=='1':
                        result['lan_retained']=bool(beacon_seconds>=80 and retained_announcement(travel,round_trip=round_trip)
                            and announcement_ready(observations(game/'sdk_mods/lan.jsonl'),reference_level))
                        result['route_verified'] &= result['lan_retained']
                else:
                    from reconnect_evidence import timeline,roundtrip_timeline
                    stats=roundtrip_timeline(travel,rows) if round_trip else timeline(travel,rows)
                    result['reconnect_traffic']=relay_verified(traffic,legs)
                    result['rejoined']=bool(restart_ok and result['reconnect_traffic'] and result['one_peer']
                                            and stats['rejoined'])
                    result['sustained']=result['rejoined'] and stats['sustained']
                    if recover_dust:
                        from reconnect_evidence import recovered_dust
                        result['manual_channel']=recovery_started
                        result['recovered_dust']=bool(recovery_started and restart_ok and result['reconnect_traffic']
                            and retry_traffic.get('from_search')==1 and retry_traffic.get('to_search')==1
                            and retry_traffic.get('to_game',0)>0 and retry_traffic.get('from_game',0)>0
                            and recovered_dust(travel,rows,observations(game/'sdk_mods/startup.jsonl')))
            elif route:
                result['route_verified']=bool(result['route_verified'] and result['terminal_ready']
                                              and result['transition_count']==2)
            else:
                from guest_travel_evidence import guest_legs
                confirmed=guest_legs(travel,rows,transition)
                result['guest_legs']=min(confirmed,result['transition_count']) if (announced and bl2 and result['terminal_ready']
                    and traffic.get('from_game',0)>0 and traffic.get('to_game',0)>0
                    and 'ShutdownAfterError' not in s and 'fatal error' not in proton.lower()
                    and not (logs and any(logs[0].parent.glob('*.dmp')))) else 0
                result['terminal_protected']=result['terminal_ready']
                result['blocked_requests']=sum(r.get('event')=='blocked' and r.get('phase')=='protected' for r in travel)
        emit(ever_game=ever,observations=len(rows),udp_seconds=round(udp_seconds,1),
             beacon_seconds=round(beacon_seconds,1),
             longest_udp_seconds=round(peak_udp,1),engine_error='ShutdownAfterError' in s,
             dump_found=bool(logs and any(logs[0].parent.glob('*.dmp'))),
             fatal_seen='fatal error' in proton.lower(),
             steam_initialized='STEAMWORKS initialized 1' in s,
             proton_log=bool(proton),api_failure_seen='SteamAPI_Init() failed' in proton,
             server_command_seen='Command line: server '+target+'?' in s,**result)
    finally:
        if peer:
            Path('/run/bl2-peer/guest.sock').unlink(missing_ok=True)
        shutdown()
        try:steam.wait(timeout=25)
        except sp.TimeoutExpired:
            emit(clean_exit=False)
            raise SystemExit(4)
        else:emit(steam_exit=steam.returncode)
    if steam.returncode!=0:return 4
    if not ever:return 2
    if route:return 0 if result['route_verified'] else 6
    if reconnect:return 0 if result['sustained'] or result.get('recovered_dust') else 6
    if terminal and not result.get('terminal_protected'):return 6
    if listing:return 0 if result['listing_verified'] else 6
    if normal:return 0 if announced and result['guest_roundtrip'] else 8
    if menu:return 0 if result['menu_observed'] else 7
    return exit_status(result,guest)
