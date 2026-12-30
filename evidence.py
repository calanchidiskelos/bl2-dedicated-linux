"""Only structured local evidence is used. Network availability alone proves no game state."""
import math
import re

WORLD = re.compile(r'^(?:\[\s*\d+(?:\.\d+)?\]\s*)?Log:\s+Bringing World '
                   r'([a-z0-9_]+)\.TheWorld up for play\b', re.I | re.M)


def assess(log, records, udp_seconds):
    worlds = WORLD.findall(log)
    world = worlds[-1].lower() if worlds else None
    status = dict(world=world, dedicated=False, one_peer=False)
    if world != 'interlude_p' or not math.isfinite(udp_seconds) or udp_seconds < 10:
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
        if str(row.get('world')).lower() != world or str(row.get('level')).lower() != world:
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
