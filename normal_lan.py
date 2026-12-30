"""Passive LAN evidence from an ordinary BL2 host and a gate for its private peer."""
import json
import math
import time
from pathlib import Path


_NORMAL_PLAYABLE = ('interlude_p', 'glacial_p', 'southernshelf_p', 'sanctuary_p')
_NORMAL_FLAGS = ('bIsLanMatch', 'bIsDedicated', 'bShouldAdvertise', 'bAllowJoinInProgress',
                 'NumPublicConnections', 'NumPrivateConnections', 'NumOpenPublicConnections')


def _normal_read(read):
    try:
        return read()
    except Exception:
        return None


def _normal_package(obj):
    if obj is None:
        return None
    name = str(obj._path_name()).split('.')[0].lower()
    return name if name in _NORMAL_PLAYABLE + ('loader', 'menumap') else 'other'


def _normal_map(world, level):
    if world == 'loader' and level in _NORMAL_PLAYABLE:
        return level
    if world in _NORMAL_PLAYABLE and level in (None, world):
        return world
    return None


def _normal_session(game):
    interface = _normal_read(lambda: game.GameInterface)
    if interface is None:
        interface = _normal_read(lambda: game.OnlineSub.GameInterface)
    key = _normal_read(lambda: str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName))
    key = key if key in ('Game', 'GameSession') else 'Game'
    current = _normal_read(lambda: interface.GetGameSettings(key))
    flags = {k: _normal_read(lambda: int(getattr(current, k))) for k in _NORMAL_FLAGS} if current else {}
    return dict(status='active' if current is not None else 'absent', flags=flags,
                state=_normal_read(lambda: int(interface.GetGameState(key))),
                lan_port=_normal_read(lambda: int(interface.LanAnnouncePort)),
                lan_state=_normal_read(lambda: int(interface.LanBeaconState)))


def _normal_host(world, engine):
    # Identify the controller by the local player, never by the order of the PRI list.
    pc = engine.GamePlayers[0].Actor
    pri = pc.PlayerReplicationInfo
    pawn = pc.Pawn
    if (str(pc.Class.Name) != 'WillowPlayerController' or pc.WorldInfo != world or pc.bDeleteMe
            or pri.Owner != pc or not any(p == pri for p in world.GRI.PRIArray)
            or pawn is None or pawn.Controller != pc or pawn.WorldInfo != world or pawn.bDeleteMe):
        return None
    return dict(host_verified=True, host_level=_normal_read(lambda: int(pawn.GetExpLevel())),
                host_pri_level=_normal_read(lambda: int(pri.ExpLevel)),
                host_loaded=_normal_read(lambda: bool(pri.bSaveGameLoaded)),
                host_save_level=_normal_read(lambda: int(pc.GetExpLevelLoadedFromSavedGame())))


def _normal_journal(tracker):
    # MissionList is the full catalogue. Only states 1 and 4 are represented in
    # this test's reference diary. Read the fields, do not call a function per mission.
    entries = tracker.MissionList
    if not 0 < len(entries) <= 4096:
        return None
    statuses = [int(item.Status) for item in entries]
    active, completed = statuses.count(1), statuses.count(4)
    return dict(mission_count=active + completed, mission_active=active, mission_completed=completed)


class NormalLan:
    def __init__(self, sdk, logfile):
        self.logfile = Path(logfile)
        self.next_sample = self.next_journal = 0
        self.rows = 0

    def observe(self, world, engine):
        now = time.monotonic()
        if now < self.next_sample or self.rows >= 1000:
            return
        self.next_sample = now + 2
        row = dict(observed_at=round(time.time(), 3),
                   t=_normal_read(lambda: round(float(world.TimeSeconds), 3)),
                   world=_normal_read(lambda: _normal_package(world)),
                   level=_normal_read(lambda: _normal_package(world.CommittedPersistentLevel)),
                   game=_normal_read(lambda: 'WillowCoopGameInfo' if
                                     str(world.Game.Class.Name) == 'WillowCoopGameInfo' else 'other'),
                   net=_normal_read(lambda: int(world.NetMode)),
                   local=_normal_read(lambda: len(engine.GamePlayers)),
                   players=_normal_read(lambda: int(world.Game.NumPlayers)),
                   identities=_normal_read(lambda: len(world.GRI.PRIArray)),
                   limit=_normal_read(lambda: int(world.Game.MaxPlayers)),
                   loading=_normal_read(lambda: len(world.PreparingLevelNames)),
                   streaming=_normal_read(lambda: len(world.StreamingLevels)),
                   host_verified=False, mission_count=None)
        row['map'] = _normal_map(row['world'], row['level'])
        row.update(_normal_session(_normal_read(lambda: world.Game)))
        if row['map'] and row['loading'] == 0 and row['local'] == 1 and row['net'] == 2:
            row.update(_normal_read(lambda: _normal_host(world, engine)) or {})
            row['mode'] = _normal_read(lambda: int(world.GRI.GetCurrPlaythrough()))
            row['active_mission'] = _normal_read(lambda: world.GRI.MissionTracker.GetActiveMission() is not None)
            if now >= self.next_journal:
                row.update(_normal_read(lambda: _normal_journal(world.GRI.MissionTracker)) or {})
                self.next_journal = now + 15
        self.rows += 1
        with self.logfile.open('a', encoding='utf-8') as fp:
            fp.write(json.dumps(row, sort_keys=True, allow_nan=False) + '\n')


def _normal_number(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


def _normal_single(row):
    if not isinstance(row, dict) or not isinstance(row.get('flags'), dict):
        return False
    flags = row['flags']
    if (row.get('status') != 'active' or row.get('game') != 'WillowCoopGameInfo'
            or row.get('map') not in _NORMAL_PLAYABLE
            or _normal_map(row.get('world'), row.get('level')) != row['map']
            or row.get('host_verified') is not True or row.get('host_loaded') is not True
            or not _normal_number(row.get('t')) or not _normal_number(row.get('observed_at'))):
        return False
    expected = dict(net=2, local=1, players=1, identities=1, loading=0,
                    host_level=50, host_pri_level=50, lan_port=14001, lan_state=1)
    if any(type(row.get(k)) is not int or row[k] != v for k, v in expected.items()):
        return False
    if any(type(flags.get(k)) is not int for k in _NORMAL_FLAGS):
        return False
    return (type(row.get('streaming')) is int and row['streaming'] > 0
            and type(row.get('limit')) is int and row['limit'] >= 2
            and flags['bIsLanMatch'] == flags['bShouldAdvertise'] == flags['bAllowJoinInProgress'] == 1
            and flags['bIsDedicated'] == 0
            and 0 < flags['NumOpenPublicConnections'] <= flags['NumPublicConnections'])


def normal_ready(rows, udp_seconds, beacon_seconds):
    """Only the live tail can admit a peer. Wine and Linux share the epoch clock."""
    if (not isinstance(rows, (list, tuple)) or len(rows) < 2
            or not _normal_number(udp_seconds) or udp_seconds < 10
            or not _normal_number(beacon_seconds) or beacon_seconds < 3):
        return False
    first, last = rows[-2:]
    if not _normal_single(first) or not _normal_single(last):
        return False
    now = time.time()
    return (0 <= now - last['observed_at'] <= 12
            and 1 <= last['observed_at'] - first['observed_at'] <= 12
            and last['t'] > first['t']
            and all(first.get(key) == last.get(key)
                    for key in ('world', 'level', 'map', 'limit', 'mode', 'flags')))
