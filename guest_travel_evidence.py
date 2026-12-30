"""Verify consecutive guest trips against independent sensor.py world samples."""

import math


_ROUTE = ('interlude_p', 'sanctuaryair_p', 'interlude_p')
_LOGIN = ('Engine.GameInfo:PostLogin', 'WillowGame.WillowGameInfo:PostLogin',
          'WillowGame.WillowCoopGameInfo:PostLogin')
_LIFECYCLE = (':PreLogin', ':Login', ':PostLogin', ':Logout')
_STARTUP = ('init', 'ready', 'registration_error', 'server_travel_requested', 'server_travel_returned')


def _time(value):
    return type(value) in (float, int) and 0 <= value < math.inf


def _counts(row, **expected):
    return all(type(row.get(k)) is int and row[k] == v for k, v in expected.items())


def _live(row):
    return (row.get('game') == 'WillowCoopGameInfo'
            and _counts(row, net=1, local=0, limit=1, players=1, identities=1, loading=0)
            and row.get('level', '') is None and type(row.get('streaming')) is int
            and row['streaming'] > 0 and _time(row.get('seconds')))


def _world_leg(worlds, leg, since, queued, departure, end, transition):
    # The first window starts with the original login. The return window starts
    # at the already confirmed arrival, so no earlier Dust ticks can be reused.
    source, target = _ROUTE[leg - 1:leg + 1]
    joined = leg == 2
    nested = ()
    previous_wall = -1
    first = last = first_wall = last_wall = None
    arrived = False
    for row in worlds:
        if not isinstance(row, dict):
            return False
        event = row.get('event')
        if not isinstance(event, str):
            return False
        if ('world' not in row and event in _STARTUP
                and (not joined or ('wall' not in row and previous_wall < since))):
            continue
        wall = row.get('wall')
        if not _time(wall) or wall < previous_wall:
            return False
        previous_wall = wall
        if wall > end:
            break
        if wall <= since:
            continue
        package = str(row.get('world')).lower()
        # A single PostLogin unwinds from Engine to WillowGame to WillowCoop.
        # Allow that contiguous sequence only within the very same game tick.
        if not joined or (nested and event == nested[0]):
            if event not in _LOGIN:
                continue
            if (wall > queued or package != source or not _live(row)
                    or (joined and row['seconds'] != login_seconds)):
                return False
            nested = _LOGIN[_LOGIN.index(event) + 1:]
            login_seconds = row['seconds']
            joined = True
            continue
        nested = ()
        if (event.endswith(_LIFECYCLE) or 'error' in row or not _counts(row, local=0, net=1)
                or event == 'init'):
            return False
        if wall < departure:
            if package != source or not _live(row):
                return False
            continue
        # A seamless transfer can pass through ExampleEntry and expose the
        # destination before the controller or streaming levels are attached.
        if not arrived and package in (source, transition):
            continue
        if package != target or not _counts(row, limit=1):
            return False
        arrived = True
        if (first is None and _counts(row, players=0)
                and (row.get('identities') is None or _counts(row, identities=0) or _counts(row, identities=1))):
            continue
        if not _live(row):
            return False
        seconds = row['seconds']
        if first is None:
            first, first_wall = seconds, wall
        if last is not None and seconds < last:
            return False
        last, last_wall = seconds, wall
    return first is not None and last > first and last_wall > first_wall


def guest_legs(rows, worlds, transition='exampleentry'):
    """Count only the prefix of 0, 1 or 2 trips completed by one connected guest."""
    if (transition not in ('exampleentry','loader') or not isinstance(rows, (list, tuple))
            or not isinstance(worlds, (list, tuple))):
        return 0
    done = 0
    previous_wall = since = -1
    expected = 'armed'
    for row in rows:
        if not isinstance(row, dict) or 'error' in row:
            break
        event = row.get('event')
        if event == 'failed' or not isinstance(event, str):
            break
        if event not in ('armed', 'queued', 'departure', 'confirmed'):
            continue
        if done == 1 and event == 'confirmed' and _counts(row, leg=1) and expected == 'queued':
            continue
        leg = done + 1
        wall = row.get('wall')
        package = _ROUTE[leg if event == 'confirmed' else leg - 1]
        if (event != expected or not _counts(row, leg=leg) or row.get('world') != package
                or not _time(wall) or wall < previous_wall):
            break
        previous_wall = wall
        if event == 'armed':
            expected = 'queued'
        elif event == 'queued':
            queued = wall
            expected = 'departure'
        elif event == 'departure':
            departure = wall
            first_wall = last_seconds = None
            expected = 'confirmed'
        else:
            seconds = row.get('seconds')
            if (row.get('verified') is not True or row.get('equipped') is not True
                    or not _counts(row, local=0, players=1, level=51, stations=73, missions=287)
                    or not _time(seconds) or (last_seconds is not None and seconds <= last_seconds)):
                break
            last_seconds = seconds
            if first_wall is None:
                first_wall = wall
            elif (wall >= first_wall + 3
                  and _world_leg(worlds, leg, since, queued, departure, wall, transition)):
                done += 1
                if done == 2:
                    break
                since = wall
                expected = 'queued'
    return done
