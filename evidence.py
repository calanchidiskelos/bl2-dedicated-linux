"""Only structured local evidence is used. Network availability alone proves no game state."""
import math
import re

WORLD = re.compile(r'^(?:\[\s*\d+(?:\.\d+)?\]\s*)?Log:\s+Bringing World '
                   r'([a-z0-9_]+)\.TheWorld up for play\b', re.I | re.M)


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
