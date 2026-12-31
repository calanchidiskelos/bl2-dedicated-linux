"""Verify one-slot, non-seamless rejoins between Dust and Sanctuary from two logs."""

from guest_travel_evidence import _counts, _live, _time, _LIFECYCLE, _LOGIN, _ROUTE, _STARTUP


_ORDER = ('armed', 'queued', 'departure', 'reopen', 'confirmed', 'confirmed')
# sensor.py normally emits every 2.5 to 3 seconds after startup.
_MAX_GAP = 10
_INTERRUPT = _LIFECYCLE + (':RestartPlayer', ':InitGame', ':StartMatch',
                             ':PreCommitMapChange', ':PostCommitMapChange')


def _window(travel, leg=1):
    """Return wall-clock boundaries only for a complete, verified leg."""
    source, target = _ROUTE[leg - 1:leg + 1]
    events = []
    for row in travel:
        if not isinstance(row, dict) or 'error' in row:
            return None
        event = row.get('event')
        if not isinstance(event, str) or event == 'failed':
            return None
        if event not in _ORDER:
            continue
        index = len(events)
        if (index >= len(_ORDER) or event != _ORDER[index] or not _counts(row, leg=leg)
                or row.get('world') != (source if index < 3 else target)
                or not _time(row.get('wall')) or (events and row['wall'] < events[-1]['wall'])):
            return None
        if event in ('reopen', 'confirmed'):
            players = 0 if event == 'reopen' else 1
            if (row.get('verified') is not True
                    or not _counts(row, local=0, players=players, missions=287, stations=73)):
                return None
        if event == 'confirmed' and (not _time(row.get('seconds'))
                or row.get('equipped') is not True or not _counts(row, level=51)):
            return None
        events.append(row)
    if len(events) != len(_ORDER):
        return None
    armed, _, departure, reopen, first, last = (row['wall'] for row in events)
    if not departure < reopen < first or last < first + 3 or events[-1]['seconds'] < events[-2]['seconds']:
        return None
    return armed, departure, reopen, first, last


def rejoined(travel, worlds, *, leg=1):
    """Prove two logins and a live guest after reopening, without reading IDs."""
    if (type(leg) is not int or leg not in (1, 2)
            or not isinstance(travel, (list, tuple)) or not isinstance(worlds, (list, tuple))):
        return False
    window = _window(travel, leg)
    if window is None:
        return False
    armed, departure, reopen, first, end = window
    source, target = _ROUTE[leg - 1:leg + 1]
    logins = 0
    nested = ()
    previous_wall = -1
    last_seconds = first_tick = first_wall = None
    advancing = False
    arrived = False
    for row in worlds:
        if not isinstance(row, dict) or not isinstance(row.get('event'), str):
            return False
        event = row['event']
        if not logins and 'world' not in row and event in _STARTUP:
            continue
        wall = row.get('wall')
        if not _time(wall) or wall < previous_wall:
            return False
        previous_wall = wall
        if wall > end:
            break
        if ('error' in row or not _counts(row, local=0, net=1, limit=1)
                or not (_counts(row, players=0) or _counts(row, players=1))
                or (row.get('identities') is not None
                    and not (_counts(row, identities=0) or _counts(row, identities=1)))):
            return False
        package = str(row.get('world')).lower()
        if event in _LOGIN:
            # One login can produce up to three consecutive return callbacks.
            # They must unwind in superclass order at the same simulation time.
            if not _live(row):
                return False
            if nested and event == nested[0] and package == login_world:
                if row['seconds'] != last_seconds:
                    return False
            elif ((logins == 0 and package == source and wall <= armed)
                  or (logins == 1 and package == target and reopen < wall <= first)):
                logins += 1
                login_world = package
                last_seconds = row['seconds']
            else:
                return False
            nested = _LOGIN[_LOGIN.index(event) + 1:]
            continue
        nested = ()
        if logins == 0:
            if (row['players'] or event.endswith(':Logout')
                    or package not in ('menumap', 'exampleentry', 'loader', source)):
                return False
        elif logins == 1 and wall < departure:
            if package != source or event.endswith(_LIFECYCLE) or not _live(row):
                return False
            if leg == 2 and row['seconds'] < last_seconds:
                return False
            last_seconds = row['seconds']
        elif logins == 1:
            # Logout may be emitted while the old world is being dismantled.
            # Reopening is a new admission, never an inherited controller.
            if package == target:
                arrived = True
                if row['players'] or event.endswith(':Logout'):
                    return False
            elif arrived or wall >= reopen or package not in (source, 'loader', 'exampleentry'):
                return False
            if wall <= reopen and event.endswith((':PreLogin', ':Login', ':PostLogin')):
                return False
        else:
            if (package != target or event.endswith(_LIFECYCLE) or not _live(row)
                    or row['seconds'] < last_seconds):
                return False
            last_seconds = row['seconds']
            if event.endswith((':Timer', ':Tick', ':PlayerTick')):
                if first_tick is None:
                    first_tick, first_wall = last_seconds, wall
                elif last_seconds > first_tick and wall > first_wall:
                    advancing = True
    return advancing


def sustained(travel, worlds, seconds=75, *, leg=1):
    """Verify uninterrupted simulation for the requested time after the second confirmation."""
    if not _time(seconds) or not seconds or not rejoined(travel, worlds, leg=leg):
        return False
    target = _ROUTE[leg]
    start = max(i for i, row in enumerate(travel) if row['event'] == 'confirmed')
    markers = [i for i, row in enumerate(travel) if row['event'] == 'stable']
    if len(markers) != 1 or markers[0] <= start:
        return False
    anchor, stable = travel[start], travel[markers[0]]
    if (stable.get('world') != target or stable.get('verified') is not True
            or stable.get('equipped') is not True
            or not _counts(stable, leg=leg, local=0, players=1, level=51, missions=287, stations=73)
            or not _time(stable.get('seconds')) or not _time(stable.get('wall'))):
        return False
    # Both logs have millisecond resolution. Avoid a rounding error at the boundary.
    clocks = {key: anchor[key] for key in ('wall', 'seconds')}
    if any(round(stable[key] - value, 6) < seconds for key, value in clocks.items()):
        return False
    for row in travel[start+1:markers[0]+1]:
        if (row['event'] == 'error' or row.get('world', target) != target
                or row.get('ended') is True or row.get('waiting') is True
                or any(k in row and not _counts(row, **{k: v})
                       for k, v in (('players', 1), ('local', 0), ('identities', 1), ('leg', leg),
                                    ('game_state', 4), ('gri_state', 4)))):
            return False
        for key in clocks:
            if key in row:
                if not _time(row[key]) or row[key] < clocks[key]:
                    return False
                clocks[key] = row[key]

    last_wall, last_game = anchor['wall'], anchor['seconds']
    progress_wall = last_wall
    reached = started = False
    for row in worlds:
        if not isinstance(row, dict) or not isinstance(row.get('event'), str):
            return False
        event = row['event']
        if not started and 'wall' not in row and 'world' not in row and event in _STARTUP:
            continue
        wall = row.get('wall')
        if not _time(wall):
            return False
        if not started and wall < anchor['wall']:
            continue
        if wall > stable['wall']:
            break
        started = True
        if (event.endswith(_INTERRUPT) or event in ('error', 'failed', 'init') or 'error' in row
                or str(row.get('world')).lower() != target or not _live(row)):
            return False
        game = row['seconds']
        if (wall < last_wall or wall - progress_wall > _MAX_GAP or game < last_game
                or game - last_game > _MAX_GAP or game > stable['seconds']):
            return False
        if game > last_game:
            progress_wall = wall
        last_wall, last_game = wall, game
        if event.endswith((':Timer', ':Tick', ':PlayerTick')):
            # The sensor logs the timer *before* SDK validation. The same tick
            # can precede its matching stable marker by a few milliseconds.
            same_tick = game == stable['seconds'] and stable['wall'] - wall <= 1
            if (round(game - anchor['seconds'], 6) >= seconds
                    and (same_tick or round(wall - anchor['wall'], 6) >= seconds)):
                reached = True
    return (reached and stable['wall'] - progress_wall <= _MAX_GAP
            and stable['seconds'] - last_game <= _MAX_GAP)


def timeline(travel, worlds, *, leg=1):
    """Compare relative times, without returning raw log rows, IDs or wall times."""
    if not rejoined(travel, worlds, leg=leg):
        return dict(rejoined=False, sustained=False)
    _, departure, reopen, first, last = _window(travel, leg)
    result = dict(rejoined=True, sustained=sustained(travel, worlds, leg=leg),
                  reopen_after=round(reopen - departure, 3),
                  equipped_after=round(first - departure, 3))
    login = None
    for row in worlds:
        if (not isinstance(row, dict) or not _time(row.get('wall'))
                or row['wall'] <= reopen or str(row.get('world')).lower() != _ROUTE[leg]):
            continue
        if row.get('event') == _LOGIN[-1] and row['wall'] <= first:
            login = row['wall']
            result['login_after'] = round(login - departure, 3)
        if row['wall'] <= last:
            continue
        if row.get('event') == 'WillowGame.WillowCoopGameInfo:Logout':
            if login is not None and _time(row.get('seconds')) and _counts(row, net=1, local=0, players=0):
                result.update(map_at_logout=row['seconds'], connected_for=round(row['wall'] - login, 3))
            break
        if row.get('event') in _LOGIN:
            break
    return result


def roundtrip_timeline(travel, worlds):
    """Keep the outbound result even if the return is incomplete or fails."""
    result = dict(outbound=dict(rejoined=False, sustained=False),
                  inbound=dict(rejoined=False, sustained=False),
                  rejoined=False, sustained=False)
    if not isinstance(travel, (list, tuple)) or not isinstance(worlds, (list, tuple)):
        return result
    boundary = next((i + 1 for i, row in enumerate(travel)
                     if isinstance(row, dict) and row.get('event') == 'stable'), len(travel))
    outbound, inbound = travel[:boundary], travel[boundary:]
    result['outbound'] = timeline(outbound, worlds)
    if not result['outbound']['sustained'] or not inbound:
        return result
    stable = outbound[-1]
    window = _window(inbound, leg=2)
    if window is None or window[0] < stable['wall']:
        return result
    previous = stable['wall']
    for row in inbound:
        if ('leg' in row and not _counts(row, leg=2)) or row['event'] == 'error':
            return result
        if 'wall' in row:
            if not _time(row['wall']) or row['wall'] < previous:
                return result
            previous = row['wall']

    # Start on the *same* Sanctuary PostLogin proven on the outward journey.
    # Choosing the latest login instead would hide a reconnect between legs.
    _, _, reopen, first, _ = _window(outbound)
    start = next(i for i, row in enumerate(worlds)
                 if row.get('event') in _LOGIN and reopen < row['wall'] <= first)
    shared = worlds[start:]
    # The interval after the first stable marker is still part of the same
    # admission. Reject missing samples, a reset or a restart before departure.
    departure = window[1]
    previous = stable['wall']
    for row in shared:
        if not isinstance(row, dict) or not _time(row.get('wall')):
            return result
        wall = row['wall']
        if wall >= departure:
            break
        if wall <= stable['wall']:
            continue
        if (wall - previous > _MAX_GAP or not _live(row) or row['seconds'] < stable['seconds']
                or not isinstance(row.get('event'), str) or row['event'].endswith(_INTERRUPT)
                or row['event'] in ('error', 'failed', 'init')):
            return result
        previous = wall
    if departure - previous > _MAX_GAP:
        return result
    result['inbound'] = timeline(inbound, shared, leg=2)
    result['rejoined'] = result['inbound']['rejoined']
    result['sustained'] = result['inbound']['sustained']
    return result


def _selection_wait(travel, leg):
    """CLI diagnostic only. A later disconnect cannot undo a measured wait."""
    result = dict(verified=False, waited=None, simulated=None, timer=None)
    if not isinstance(travel, (list, tuple)) or any(not isinstance(r, dict) for r in travel):
        return result
    rows = [r for r in travel if _counts(r, leg=leg)]
    starts = [r for r in rows if r.get('event') == 'quick_start']
    if len(starts) != 1:
        return result
    quick = starts[0]
    for key in ('waited', 'simulated', 'timer'):
        if _time(quick.get(key)):
            result[key] = quick[key]
    if (result['timer'] != 5 or any(result[k] is None or result[k] < 10
                                     for k in ('waited', 'simulated'))):
        return result
    reopen = ready = None
    started = False
    last_wall = last_game = -1
    for row in rows:
        event = row.get('event')
        wall = row.get('wall')
        if 'wall' in row:
            if not _time(wall) or wall < last_wall:
                return result
            last_wall = wall
        if event not in ('reopen', 'selection_ready', 'quick_start'):
            if not started and (
                    event in ('confirmed', 'settled', 'stable', 'failed', 'error') or 'error' in row):
                return result
            continue
        if started or row.get('world') != _ROUTE[leg] or not _time(wall) or 'error' in row:
            return result
        if event == 'reopen':
            if (reopen is not None or row.get('verified') is not True
                    or not _counts(row, local=0, players=0, missions=287, stations=73)):
                return result
            reopen = wall
            continue
        game = row.get('seconds')
        if reopen is None or wall <= reopen or not _time(game) or game < last_game:
            return result
        last_game = game
        if event == 'selection_ready':
            ready = row
            continue
        if ready is None:
            return result
        # Both timestamps are rounded to milliseconds. The wall timestamp is
        # written after the timer call, whereas waited is measured before it.
        elapsed = round(wall - ready['wall'], 3)
        simulated = round(game - ready['seconds'], 3)
        if (min(elapsed, simulated) < 10 or abs(elapsed - quick['waited']) > 0.05
                or round(abs(simulated - quick['simulated']), 6) > 0.001):
            return result
        started = True
    result['verified'] = started
    return result


_SAVE_EVENTS = ('ClientPublishCachedSaveGameToPRI', 'ServerUpdatePRIWithSaveGame',
                'ClientApplySaveGame', 'ServerItemSaveGameDataCompleted', 'ServerSetSaveGameData',
                'ApplyPlayerSaveGameData', 'ApplyWeaponSaveGameData', 'ApplyInventorySaveGameData')


def _admissions(startup, worlds):
    """Split cumulative callbacks at prelogin, never credit a previous visit to Dust."""
    if not all(isinstance(log, (list, tuple)) and all(isinstance(r, dict) for r in log)
               for log in (startup, worlds)):
        return []
    registered = {r['guest_registered'] for r in startup if isinstance(r.get('guest_registered'), str)}
    if not registered.issuperset(_SAVE_EVENTS):
        return []
    # These two clocks have different origins. Match only a complete, ordered
    # sequence of prelogins and admissions in the single-slot session.
    seen = []
    for row in worlds:
        event = row.get('event')
        if event not in ('begin/Engine.GameInfo:PreLogin', _LOGIN[-1]):
            continue
        index, stage = divmod(len(seen), 2)
        if (index >= len(_ROUTE) or event != ('begin/Engine.GameInfo:PreLogin', _LOGIN[-1])[stage]
                or str(row.get('world')).lower() != _ROUTE[index]
                or not _counts(row, net=1, local=0, players=stage)):
            return []
        seen.append(event)
    if not seen or len(seen) % 2:
        return []
    snapshots = []
    for row in startup:
        if row.get('guest_boundary') == 'after_logout':
            continue
        if 'guest_boundary' not in row and 'before_logout' not in row:
            continue
        if (not _time(row.get('t')) or not isinstance(row.get('observed_events'), dict)
                or snapshots and (row['t'] <= snapshots[-1]['t'] or 'before_logout' in snapshots[-1])):
            return []
        if 'before_logout' in row:
            if not snapshots or 'guest_boundary' in row:
                return []
        elif row.get('guest_boundary') != 'prelogin' or not _counts(row, players=0):
            return []
        snapshots.append(row)
    if sum('guest_boundary' in r for r in snapshots) != len(seen) // 2:
        return []
    results = []
    for index, (start, end) in enumerate(zip(snapshots, snapshots[1:])):
        delta = {}
        for key in _SAVE_EVENTS:
            a, b = (s['observed_events'].get(key, 0) for s in (start, end))
            if type(a) is not int or type(b) is not int or not 0 <= a <= b:
                return []
            delta[key] = b - a
        results.append(dict(world=_ROUTE[index], callbacks=delta,
                            applied=all(delta[k] > 0 for k in _SAVE_EVENTS[-3:])))
    return results


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    from steam_session import observations
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--roundtrip', action='store_true',
                        help='show both legs even before the return has started')
    parser.add_argument('folders', nargs='+', type=Path, metavar='trial-*/observer')
    args = parser.parse_args()
    for index, folder in enumerate(args.folders, 1):
        travel, worlds = (observations(folder / (key + '.jsonl')) for key in ('guest_travel', 'world'))
        both = args.roundtrip or any(isinstance(row, dict) and _counts(row, leg=2) for row in travel)
        report = roundtrip_timeline(travel, worlds) if both else timeline(travel, worlds)
        if both:
            report['admissions'] = _admissions(observations(folder / 'startup.jsonl'), worlds)
            for leg, name in enumerate(('outbound', 'inbound'), 1):
                report[name]['selection_wait'] = _selection_wait(travel, leg)
        print(json.dumps(dict(trial=index, **report), sort_keys=True))
