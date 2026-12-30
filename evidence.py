"""Only structured local evidence is used. Network availability alone proves no game state."""
import math
import re

WORLD = re.compile(r'^(?:\[\s*\d+(?:\.\d+)?\]\s*)?Log:\s+Bringing World '
                   r'([a-z0-9_]+)\.TheWorld up for play\b', re.I | re.M)


def menu_observed(log, rows):
    """Confirm a live local MenuMap only. The title need not advance its game clock."""
    if not isinstance(log, str) or not isinstance(rows, (list, tuple)):
        return False
    if [name.lower() for name in WORLD.findall(log)] != ['menumap']:
        return False
    if re.search(r'shutdownaftererror|fatal error|assertion failed|unhandled exception|'
                 r'\bcritical:|\bservertravel\b|'
                 r'command line:[^\r\n]*(?:\s-server\b|\sserver\b|\?dedicated=true\b|\?listen\b)',
                 log, re.I):
        return False

    start = end = previous = None
    for row in rows:
        if not isinstance(row, dict):
            return False
        event = row.get('event')
        if not isinstance(event, str) or event.startswith('server_travel'):
            return False
        if event in ('init', 'ready', 'registration_error'):
            if event == 'init':
                start = end = None
            continue
        wall = row.get('wall')
        if (type(wall) not in (int, float) or not 0 <= wall < math.inf
                or (previous is not None and wall < previous)):
            return False
        previous = wall
        if row.get('net') in (1, 2, 3):
            return False
        if (str(row.get('world')).lower() != 'menumap'
                or (row.get('level') is not None and str(row['level']).lower() != 'menumap')
                or type(row.get('net')) is not int or row['net'] != 0
                or type(row.get('local')) is not int or row['local'] != 1
                or type(row.get('loading')) is not int or row['loading'] != 0):
            start = end = None
            continue
        if event.startswith(('Engine.', 'WillowGame.')) and event.endswith((':Timer', ':Tick', ':PlayerTick')):
            if start is None:
                start = wall
            end = wall
    return start is not None and end - start >= 1.0


def lan_ready(rows, beacon_seconds):
    """Require a fresh sample after the asynchronous request and a live UDP socket."""
    if not rows or not math.isfinite(beacon_seconds) or beacon_seconds < 3:
        return False
    last = rows[-1]
    required = dict(bIsLanMatch=1,bIsDedicated=1,bShouldAdvertise=1,bAllowJoinInProgress=1,
                    NumPublicConnections=1, NumPrivateConnections=0, NumOpenPublicConnections=1)
    return (isinstance(last, dict) and last.get('status')=='active'
            and last.get('lan_state')==1 and last.get('lan_port')==14001
            and last.get('settings_type')=='WillowOnlineGameSettings'
            and isinstance(last.get('flags'),dict)
            and all(last['flags'].get(k)==v for k,v in required.items()))


def content_enumerated(rows):
    """This only confirms discovery of the expected bundles, not DLC availability."""
    for row in reversed(rows):
        if not isinstance(row,dict):
            return False
        if 'content' not in row:
            continue
        try:
            info=row['content']
            manager=info['WillowDownloadableContentManager']['fields']
            bundles=info['DownloadableContentEnumerator']['fields']['NamedDLCCompatibilityBundles']
            return (row.get('status')=='active' and bundles.get('count')==21
                    and manager['bDlcEnumOutstanding'] is False)
        except (AttributeError,KeyError,TypeError):
            return False
    return False


def campaign_ready(world,content,startup,expected,target='Glacial_P',via_loader=False,*,complete=False):
    """Require independent, matching evidence from the current isolated run."""
    if type(expected) is not int or type(complete) is not bool:return False
    if complete:
        if expected!=287 or target!='Interlude_P' or via_loader:return False
    elif not 1<=expected<=128:return False
    if target not in ('Glacial_P','Interlude_P'):return False
    if type(via_loader) is not bool or (via_loader and target!='Interlude_P'):return False
    target=target.lower()
    def matches(row,raw=False):
        if via_loader:
            return row['world'].lower()=='loader' and row['level'].lower()==target
        return (row['world'].lower() if raw else row['world'])==target
    try:
        w=world[-1]
        if (not matches(w,raw=True) or w['game']!='WillowCoopGameInfo'
                or any(type(w[k]) is not int or w[k]!=v for k,v in
                       dict(net=1,local=0,limit=1,players=0,identities=0,loading=0).items())
                or (via_loader and type(w['streaming']) is not int)
                or not w['streaming']>0):return False
        d=next(x for x in reversed(content) if 'world' in x)
        if (not matches(d) or d['local']!=0 or d['net']!=1
                or d['InstalledContent']!=36 or d['RejectedContent']!=0
                or d['NamedDLCCompatibilityBundles']!=21 or d['ContentPackages']!=21
                or d['bDlcEnumOutstanding'] is not False or d['bDlcOfferEnumInstallPending'] is not False):
            return False
        live=next(x for x in reversed(startup) if 'world' in x)
        if (not matches(live) or live['net']!=1 or live['local']!=0 or live['players']!=0
                or live['live']['has_compatibility'] is not True or live['live']['needs_pack'] is not False
                or live['live']['playback']!=2
                or live['campaign']['WillowGame.WillowGameReplicationInfo']['OverpowerLevelModifier']!=0):
            return False
        checks=[x for x in startup if 'journal_matches' in x and x.get('bootstrap') in ('readback','retained')]
        if [x['bootstrap'] for x in checks]!=['readback','retained'] or not checks[1]['t']-checks[0]['t']>=8:
            return False
        for check in checks:
            if complete and (check.get('complete') is not True or check.get('no_active') is not True
                    or check.get('subsets')!=expected or check.get('selected') is not False
                    or check.get('selected_field') is not False or check.get('mismatches')!=[]):return False
            if (not check['journal_matches'] is True or check['mode']!=2
                    or any(check[k]!=expected for k in ('statuses','sets','progress','resolved'))):
                return False
        counts={x['objects']:x['count'] for x in startup if x.get('bootstrap')=='retained' and 'objects' in x}
        return all(type(counts[k]) is int and counts[k]==0 for k in
                   ('WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'))
    except (AttributeError,IndexError,KeyError,StopIteration,TypeError):
        return False


def route_ready(steps, records):
    """Cross-check the empty round trip against independent world samples."""
    route = ['interlude_p', 'sanctuaryair_p', 'interlude_p']
    if not isinstance(steps, (list, tuple)) or not isinstance(records, (list, tuple)):
        return False

    def counts(row, **expected):
        return all(type(row.get(k)) is int and row[k] == v for k, v in expected.items())

    legs = []
    done = False
    for row in steps:
        if not isinstance(row, dict) or 'error' in row or done:
            return False
        if 'route_leg' in row:
            if ('route_done' in row or row.get('verified') is not True
                    or not counts(row, local=0, players=0, missions=287, stations=73)):
                return False
            legs.append(row['route_leg'])
        elif 'route_done' in row:
            if row['route_done'] is not True or legs != route:
                return False
            done = True
    if not done:
        return False

    # ExampleEntry is the engine's empty transition world. It cannot provide
    # clock samples for either side of the change.
    markers = ('init', 'ready', 'registration_error', 'server_travel_requested', 'server_travel_returned')
    visits = []
    current = None
    first = last = None
    for row in records:
        if not isinstance(row, dict) or 'error' in row:
            return False
        event = row.get('event')
        if 'world' not in row and event in markers and set(row) <= {'event', 'wall'}:
            continue
        if (row.get('game') != 'WillowCoopGameInfo'
                or not counts(row, net=1, local=0, players=0, limit=1)
                or (row.get('identities') is not None and not counts(row, identities=0))
                or not isinstance(event, str) or event.endswith((':PreLogin', ':Login', ':PostLogin', ':Logout'))):
            return False
        world = str(row.get('world')).lower()
        if world != current:
            if current in route and (last is None or last <= first):
                return False
            current = world
            first = last = None
            if world in route:
                visits.append(world)
                if visits != route[:len(visits)]:
                    return False
            elif world not in ('menumap', 'loader', 'exampleentry'):
                return False
        if world not in route:
            continue
        seconds = row.get('seconds')
        if (not counts(row, identities=0, loading=0) or row.get('level', '') is not None
                or type(row.get('streaming')) is not int or row['streaming'] <= 0
                or type(seconds) not in (int, float) or not 0 <= seconds < math.inf
                or (last is not None and seconds < last)):
            return False
        if first is None:
            first = seconds
        last = seconds
    return visits == route and current == route[-1] and last is not None and last > first


def publication_evidence(rows):
    """Report the first remote join only. A sent request alone is insufficient."""
    applications={'ApplyPlayerSaveGameData':'applied_player',
                  'ApplyWeaponSaveGameData':'applied_weapon',
                  'ApplyInventorySaveGameData':'applied_inventory'}
    result=dict(nested_publish=False,update_received=False,level=None,
                applied_player=False,applied_weapon=False,applied_inventory=False)
    phase='login'
    for row in rows:
        if not isinstance(row,dict):break
        method=row.get('join_event')
        if not method:continue
        when=row.get('phase')
        if method in ('Logout','PlayerRemoved'):break
        if phase=='login':
            if (method=='PostLogin' and when=='post' and row.get('players')==1
                    and row.get('gri_state')==2):
                phase='wait'
            continue
        if row.get('players')!=1 or method=='PostLogin':break
        if method=='WaitForGRI':
            if phase=='wait' and when=='pre':
                phase='inside'
            elif phase=='published' and when=='post':
                phase='reply'
            else:break
        elif method=='ClientPublishCachedSaveGameToPRI' and when=='pre':
            stack=row.get('nested')
            if (phase!='inside' or not isinstance(stack,list) or stack[-1:]!=['WaitForGRI']
                    or row.get('gri_state')!=2):break
            result['nested_publish']=True
            phase='published'
        elif method=='ServerUpdatePRIWithSaveGame' and when=='post':
            level=row.get('pri_level')
            if phase!='reply' or type(level) is not int or level<=0:break
            result.update(update_received=True,level=level)
            phase='apply'
        elif (phase=='apply' and when=='post' and method in applications
                and row.get('loaded') is True and row.get('pawn') is True
                and row.get('pri_level')==result['level']):
            result[applications[method]]=True
    return result


def exit_status(result, guest_required):
    """Keep the original BL2/Steam lifecycle separate from the test result."""
    if not result['dedicated']:
        return 3
    if result.get('lan_ready') is False:
        return 6
    if guest_required and not result['one_peer']:
        return 5
    return 0


def assess(log, records, udp_seconds, target='Interlude_P'):
    worlds = WORLD.findall(log)
    world = worlds[-1].lower() if worlds else None
    status = dict(world=world, dedicated=False, one_peer=False)
    target=target.lower()
    if (target not in ('interlude_p','glacial_p','southernshelf_p','sanctuary_p','sanctuaryair_p')
            or world not in (target,'loader') or 'shutdownaftererror' in log.lower()
            or not math.isfinite(udp_seconds) or udp_seconds < 10):
        return status

    # Restrict evidence to the final segment of this map. Stale sessions must not
    # satisfy the post-login or advancing-clock checks for the current one.
    times = []
    empty = joined = False
    for row in records:
        if not isinstance(row, dict):
            return status
        if row.get('event') in ('init', 'ready', 'registration_error'):
            continue
        # With ServerTravel the package itself is the current world. BL2
        # leaves CommittedPersistentLevel unset outside the Loader route.
        # Only accept a direct world with explicit live streaming evidence.
        direct = (world == target and 'level' in row and row['level'] is None
                  and type(row.get('streaming')) is int and row['streaming'] > 0
                  and row.get('loading') == 0)
        if (str(row.get('world')).lower() != world
                or not (str(row.get('level')).lower() == target or direct)
                or row.get('loading',0) != 0):
            times.clear()
            empty = joined = False
            continue
        current = row.get('seconds')
        if (row.get('game') != 'WillowCoopGameInfo'
                or any(type(row.get(k)) is not int for k in ('net', 'local', 'limit', 'players'))
                or (row['net'], row['local'], row['limit']) != (1, 0, 1)
                or row['players'] not in (0, 1)
                or type(current) not in (float, int) or not math.isfinite(current) or current < 0
                or (times and current < times[-1])):
            return status
        times.append(current)
        if row['players'] == 0:
            empty = True
        elif empty and row.get('event') in ('Engine.GameInfo:PostLogin',
                                           'WillowGame.WillowCoopGameInfo:PostLogin'):
            joined = True
    status['dedicated'] = empty and len(times) >= 2 and times[-1] > times[0]
    status['one_peer'] = status['dedicated'] and joined
    return status
