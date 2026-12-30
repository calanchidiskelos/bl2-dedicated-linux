"""Verify a one-slot, non-seamless Dust to Sanctuary rejoin from two logs."""

from guest_travel_evidence import _counts, _live, _time, _LIFECYCLE, _LOGIN, _STARTUP


_DUST = 'interlude_p'
_AIR = 'sanctuaryair_p'
_ORDER = ('armed', 'queued', 'departure', 'reopen', 'confirmed', 'confirmed')
# sensor.py normally emits every 2.5 to 3 seconds after startup.
_MAX_GAP = 10
_INTERRUPT = _LIFECYCLE + (':RestartPlayer', ':InitGame', ':StartMatch',
                             ':PreCommitMapChange', ':PostCommitMapChange')


def _window(travel):
    """Return wall-clock boundaries only for a complete, verified first trip."""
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
        if (index >= len(_ORDER) or event != _ORDER[index] or not _counts(row, leg=1)
                or row.get('world') != (_DUST if index < 3 else _AIR)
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


def rejoined(travel, worlds):
    """Prove two logins and a live guest after reopening, without reading IDs."""
    if not isinstance(travel, (list, tuple)) or not isinstance(worlds, (list, tuple)):
        return False
    window = _window(travel)
    if window is None:
        return False
    armed, departure, reopen, first, end = window
    logins = 0
    nested = ()
    previous_wall = -1
    last_seconds = first_tick = first_wall = None
    advancing = False
    in_air = False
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
            elif ((logins == 0 and package == _DUST and wall <= armed)
                  or (logins == 1 and package == _AIR and reopen < wall <= first)):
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
                    or package not in ('menumap', 'exampleentry', 'loader', _DUST)):
                return False
        elif logins == 1 and wall < departure:
            if package != _DUST or event.endswith(_LIFECYCLE) or not _live(row):
                return False
        elif logins == 1:
            # Logout may be emitted while the old world is being dismantled.
            # Reopening is a new admission, never an inherited controller.
            if package == _AIR:
                in_air = True
                if row['players'] or event.endswith(':Logout'):
                    return False
            elif in_air or wall >= reopen or package not in (_DUST, 'loader', 'exampleentry'):
                return False
            if wall <= reopen and event.endswith((':PreLogin', ':Login', ':PostLogin')):
                return False
        else:
            if (package != _AIR or event.endswith(_LIFECYCLE) or not _live(row)
                    or row['seconds'] < last_seconds):
                return False
            last_seconds = row['seconds']
            if event.endswith((':Timer', ':Tick', ':PlayerTick')):
                if first_tick is None:
                    first_tick, first_wall = last_seconds, wall
                elif last_seconds > first_tick and wall > first_wall:
                    advancing = True
    return advancing


def sustained(travel, worlds, seconds=75):
    """Verify uninterrupted simulation for the requested time after the second confirmation."""
    if not _time(seconds) or not seconds or not rejoined(travel, worlds):
        return False
    start = max(i for i, row in enumerate(travel) if row['event'] == 'confirmed')
    markers = [i for i, row in enumerate(travel) if row['event'] == 'stable']
    if len(markers) != 1 or markers[0] <= start:
        return False
    anchor, stable = travel[start], travel[markers[0]]
    if (stable.get('world') != _AIR or stable.get('verified') is not True
            or stable.get('equipped') is not True
            or not _counts(stable, leg=1, local=0, players=1, level=51, missions=287, stations=73)
            or not _time(stable.get('seconds')) or not _time(stable.get('wall'))):
        return False
    # Both logs have millisecond resolution. Avoid a rounding error at the boundary.
    clocks = {key: anchor[key] for key in ('wall', 'seconds')}
    if any(round(stable[key] - value, 6) < seconds for key, value in clocks.items()):
        return False
    for row in travel[start+1:markers[0]+1]:
        if (row['event'] == 'error' or row.get('world', _AIR) != _AIR
                or row.get('ended') is True or row.get('waiting') is True
                or any(k in row and not _counts(row, **{k: v})
                       for k, v in (('players', 1), ('local', 0), ('identities', 1), ('leg', 1),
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
                or str(row.get('world')).lower() != _AIR or not _live(row)):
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


def timeline(travel, worlds):
    """Compare relative times, without returning raw log rows, IDs or wall times."""
    if not rejoined(travel, worlds):
        return dict(rejoined=False, sustained=False)
    _, departure, reopen, first, last = _window(travel)
    result = dict(rejoined=True, sustained=sustained(travel, worlds),
                  reopen_after=round(reopen - departure, 3),
                  equipped_after=round(first - departure, 3))
    login = None
    for row in worlds:
        if (not isinstance(row, dict) or not _time(row.get('wall'))
                or row['wall'] <= reopen or str(row.get('world')).lower() != _AIR):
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


if __name__ == '__main__':
    import json
    import sys
    from pathlib import Path
    from steam_session import observations
    if len(sys.argv) < 2:
        raise SystemExit('Usage: python3 -B -m reconnect_evidence trial-*/observer')
    for index, name in enumerate(sys.argv[1:], 1):
        folder = Path(name)
        travel, worlds = (observations(folder / (key + '.jsonl')) for key in ('guest_travel', 'world'))
        print(json.dumps(dict(trial=index, **timeline(travel, worlds)), sort_keys=True))
