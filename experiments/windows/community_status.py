"""Bounded, process-specific snapshot for the four-slot Windows LAN server."""
import json as _cs_json
import math as _cs_math
import os as _cs_os
from pathlib import Path as _CsPath
import tempfile as _cs_tempfile
import time as _cs_time


def _cs_state(net, local, players, identities, open_slots, guards, lan):
    if net != 1 or local or not guards or not lan or open_slots is None:
        return "unavailable"
    if players != identities or open_slots != 4 - players:
        return "transition"
    return "full" if players == 4 else "open"


def _cs_snapshot(pid, wall, net, local, players, identities, open_slots, guards, lan):
    if (type(pid) is not int or pid <= 0 or type(wall) not in (int, float)
            or not _cs_math.isfinite(wall) or wall < 0
            or any(type(v) is not int or not 0 <= v <= 4 for v in (net, local, players, identities))
            or open_slots is not None and (type(open_slots) is not int or not 0 <= open_slots <= 4)
            or type(guards) is not bool or type(lan) is not bool):
        raise ValueError("Invalid server counters")
    state = _cs_state(net, local, players, identities, open_slots, guards, lan)
    return dict(pid=pid, wall=wall, world="caverns_p", net=net, local=local,
                players=players, identities=identities, capacity=4, available=4 - players,
                open_slots=open_slots, guards=guards, lan=lan, state=state,
                ready=state in ("open", "full"))


def _cs_unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate status field")
    return row


def read_status(path, *, pid=None, max_age=15, now=None):
    """Validate a same-machine snapshot. Never trust a previous process or a stale clock."""
    try:
        path = _CsPath(path)
        if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
                or path.absolute() != path.resolve(strict=True)):
            return None
        with path.open("rb") as stream:
            data = stream.read(1025)
        if len(data) > 1024:
            return None
        row = _cs_json.loads(data.decode("ascii"), object_pairs_hook=_cs_unique)
        now = _cs_time.monotonic() if now is None else now
        if (type(row) is not dict or pid is not None and (type(pid) is not int or row["pid"] != pid)
                or any(type(n) not in (int, float) or not _cs_math.isfinite(n) for n in (now, max_age))
                or not 0 <= now - row["wall"] <= max_age):
            return None
        expected = _cs_snapshot(*(row[name] for name in (
            "pid", "wall", "net", "local", "players", "identities", "open_slots", "guards", "lan")))
        if row != expected or any(type(row[k]) is not type(v) for k, v in expected.items()):
            return None
        return expected
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, OverflowError):
        return None


class CommunityStatus:
    """Observe stock game counts only. No account data, player IDs, or session writes."""

    def __init__(self, sdk, guards, path):
        self.sdk, self.guards, self.path = sdk, guards, path
        self.next = 0

    @staticmethod
    def _session(game):
        try:
            interface = game.GameInterface or game.OnlineSub.GameInterface
            # Only use a stock session key. Do not query an individual player.
            name = str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName)
            settings = interface.GetGameSettings("GameSession" if name == "GameSession" else "Game")
            valid = (str(settings.Class.Name) == "WillowOnlineGameSettings"
                     and int(interface.LanAnnouncePort) == 14001 and int(interface.LanBeaconState) == 1
                     and settings.bIsLanMatch and settings.bIsDedicated and settings.bShouldAdvertise
                     and settings.bAllowJoinInProgress and settings.NumPublicConnections == 4
                     and settings.NumPrivateConnections == 0)
            return bool(valid), int(settings.NumOpenPublicConnections)
        except Exception:
            return False, None

    def _write(self, row):
        with _cs_tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=self.path.parent,
                                             delete=False, prefix=".community-") as stream:
            temporary = _CsPath(stream.name)
            try:
                _cs_json.dump(row, stream, allow_nan=False, separators=(",", ":"))
                stream.close()
                _cs_os.replace(temporary, self.path)
            finally:
                stream.close()
                temporary.unlink(missing_ok=True)

    def poll(self, obj):
        # This timer survives saturation of the historical diagnostic logs.
        now = _cs_time.monotonic()
        if now < self.next or not self.guards.installed:
            return
        self.next = now + 2
        try:
            world = obj.WorldInfo
            if str(world._path_name()).partition(".")[0].lower() != "caverns_p":
                return
            game = world.Game
            if str(game.Class.Name) != "WillowCoopGameInfo" or game.MaxPlayers != 4:
                return
            engine = self.sdk.find_object("WillowGame.WillowGameEngine", "Transient.WillowGameEngine_0")
            guards = (not self.guards.failed and len(self.guards.installed) >= 6
                      and all(self.sdk.hooks.has_hook(*entry) is True for entry in self.guards.installed))
            lan, slots = self._session(game)
            self._write(_cs_snapshot(_cs_os.getpid(), now, int(world.NetMode), len(engine.GamePlayers),
                                     int(game.NumPlayers), len(world.GRI.PRIArray), slots, guards, lan))
        except Exception:
            # Allow the last successful snapshot to expire if a sample cannot be read.
            return
