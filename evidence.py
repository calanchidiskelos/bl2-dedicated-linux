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


def campaign_ready(world,content,startup,expected):
    """Require independent, matching evidence from the current isolated run."""
    if type(expected) is not int or not 1<=expected<=128:return False
    try:
        w=world[-1]
        if (w['world'].lower()!='glacial_p' or w['game']!='WillowCoopGameInfo'
                or any(type(w[k]) is not int or w[k]!=v for k,v in
                       dict(net=1,local=0,limit=1,players=0,identities=0,loading=0).items())
                or not w['streaming']>0):return False
        d=next(x for x in reversed(content) if 'world' in x)
        if (d['world']!='glacial_p' or d['local']!=0 or d['net']!=1
                or d['InstalledContent']!=36 or d['RejectedContent']!=0
                or d['NamedDLCCompatibilityBundles']!=21 or d['ContentPackages']!=21
                or d['bDlcEnumOutstanding'] is not False or d['bDlcOfferEnumInstallPending'] is not False):
            return False
        live=next(x for x in reversed(startup) if 'world' in x)
        if (live['world']!='glacial_p' or live['net']!=1 or live['local']!=0 or live['players']!=0
                or live['live']['has_compatibility'] is not True or live['live']['needs_pack'] is not False
                or live['live']['playback']!=2
                or live['campaign']['WillowGame.WillowGameReplicationInfo']['OverpowerLevelModifier']!=0):
            return False
        checks=[x for x in startup if 'journal_matches' in x and x.get('bootstrap') in ('readback','retained')]
        if [x['bootstrap'] for x in checks]!=['readback','retained'] or not checks[1]['t']-checks[0]['t']>=8:
            return False
        for check in checks:
            if (not check['journal_matches'] is True or check['mode']!=2
                    or any(check[k]!=expected for k in ('statuses','sets','progress','resolved'))):
                return False
        counts={x['objects']:x['count'] for x in startup if x.get('bootstrap')=='retained' and 'objects' in x}
        return all(type(counts[k]) is int and counts[k]==0 for k in
                   ('WillowGame.WillowPlayerController','WillowGame.WillowPlayerPawn'))
    except (AttributeError,IndexError,KeyError,StopIteration,TypeError):
        return False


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
    if (target not in ('interlude_p','glacial_p','southernshelf_p','sanctuary_p')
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
