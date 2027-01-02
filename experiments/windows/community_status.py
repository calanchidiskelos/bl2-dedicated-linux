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


def _cs_write(path, row):
    with _cs_tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent,
                                         delete=False, prefix=".community-") as stream:
        temporary = _CsPath(stream.name)
        try:
            _cs_json.dump(row, stream, allow_nan=False, separators=(",", ":"))
            stream.close()
            _cs_os.replace(temporary, path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def _cs_point(location):
    # SDK vector wrappers can change beneath the observer. Copy, never serialize.
    point = tuple(float(getattr(location, key)) for key in "XYZ")
    if not all(_cs_math.isfinite(value) for value in point):
        raise ValueError("Invalid position")
    return point


class _CommunityPlay:
    """Single-guest, server-side evidence. Different events can describe the same shot."""

    events = (("WillowPawn", "WeaponFired"), ("WillowWeapon", "FireAmmunition"),
              ("WillowWeapon", "SharedFireAmmunition"), ("WillowWeapon", "ProjectileDefinitionFire"),
              ("WillowWeapon", "ProcessInstantHitBullet"), ("WillowLightProjectileManager", "AddProj"))

    def __init__(self, sdk, path):
        self.sdk, self.path = sdk, path
        self.pawn = None
        self.bound = []

    @staticmethod
    def _guest(world):
        pri = world.GRI.PRIArray[0]
        pc = pri.Owner
        if (pc is None or str(pc.Class.Name) != "WillowPlayerController" or pc.bDeleteMe
                or pc.WorldInfo != world or pc.PlayerReplicationInfo != pri or pri.bSaveGameLoaded is not True):
            return None
        pawn = pc.Pawn
        if (pawn is not None and pawn.Controller == pc and not pawn.bDeleteMe
                and pawn.WorldInfo == world and str(pawn.Class.Name) == "WillowPlayerPawn"):
            return pawn
        return None

    def _after(self, owner, method):
        def capture(obj, _args, result, _fn):
            pawn = self.pawn
            if pawn is None:
                return
            try:
                # A second guest or a respawn can occur between timer samples.
                if owner == "WillowPawn":
                    if obj != pawn:
                        return
                elif owner == "WillowWeapon":
                    if obj != pawn.Weapon:
                        return
                elif getattr(obj, "PawnOwner", None) != pawn and getattr(pawn, "LightProjMgr", None) != obj:
                    return
                world = pawn.WorldInfo
                if (world.Game.NumPlayers != 1 or len(world.GRI.PRIArray) != 1
                        or world.GRI.PRIArray[0].Owner.Pawn != pawn):
                    return
                self.counts[method] += 1
                if method == "AddProj" and type(result) is int and result >= 0:
                    self.light_slots += 1
                if method == "ProjectileDefinitionFire" and result is not None:
                    self.returned += 1
                    gap = _cs_math.dist(_cs_point(result.Location), _cs_point(pawn.Location))
                    self.max_spawn = round(max(self.max_spawn or 0, gap), 1)
            except Exception:
                self.errors += 1
        return capture

    def _start(self, pawn, point):
        self.pawn = pawn
        self.first = self.previous = point
        self.distance = self.offset = self.peak = 0.0
        self.errors = self.returned = self.light_slots = self.samples = 0
        self.max_spawn = None
        self.counts = {name: 0 for _, name in self.events}
        hooks = self.sdk.hooks
        for owner, method in self.events:
            try:
                key = ("WillowGame." + owner + ":" + method, hooks.Type.POST, "bl2_community." + method)
                if not hooks.has_hook(*key):
                    hooks.add_hook(*key, self._after(owner, method))
                    self.bound.append(key)
            except Exception:
                self.errors += 1

    def _report(self, now, active):
        verified = 0
        for key in self.bound:
            try:
                verified += int(self.sdk.hooks.has_hook(*key) is True)
            except Exception:
                self.errors += 1
        _cs_write(self.path, dict(pid=_cs_os.getpid(), wall=now, world="caverns_p", active=active,
                                  samples=self.samples, distance=round(self.distance, 1),
                                  from_start=round(self.offset, 1), max_from_start=round(self.peak, 1),
                                  counts=self.counts, hooks=verified, errors=self.errors,
                                  projectiles_returned=self.returned, light_slots=self.light_slots,
                                  max_spawn_from_pawn=self.max_spawn))

    def finish(self, now):
        if self.pawn is None:
            return
        self.pawn = self.previous = self.first = None
        try:
            self._report(now, False)
        finally:
            for key in self.bound:
                try:
                    self.sdk.hooks.remove_hook(*key)
                except Exception:
                    pass
            self.bound.clear()

    def poll(self, world, row, now):
        # A session counter can lag the replicated count during admission.
        eligible = (row["players"] == row["identities"] == 1 and row["net"] == 1
                    and not row["local"] and row["guards"] and row["lan"])
        pawn = self._guest(world) if eligible else None
        if pawn != self.pawn:
            self.finish(now)
        if pawn is None:
            return
        point = _cs_point(pawn.Location)
        if self.pawn is None:
            self._start(pawn, point)
        self.samples += 1
        self.distance += _cs_math.dist(point, self.previous)
        self.offset = _cs_math.dist(point, self.first)
        self.peak = max(self.peak, self.offset)
        self.previous = point
        self._report(now, True)


class CommunityStatus:
    """Observe stock game counts only. No account data, player IDs, or session writes."""

    def __init__(self, sdk, guards, path):
        self.sdk, self.guards, self.path = sdk, guards, path
        self.play = _CommunityPlay(sdk, path.with_name("community_play.json"))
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

    def poll(self, obj):
        # This timer survives saturation of the historical diagnostic logs.
        now = _cs_time.monotonic()
        if now < self.next or not self.guards.installed:
            return
        self.next = now + 2
        try:
            world = obj.WorldInfo
            if str(world._path_name()).partition(".")[0].lower() != "caverns_p":
                self.play.finish(now)
                return
            game = world.Game
            if str(game.Class.Name) != "WillowCoopGameInfo" or game.MaxPlayers != 4:
                self.play.finish(now)
                return
            engine = self.sdk.find_object("WillowGame.WillowGameEngine", "Transient.WillowGameEngine_0")
            guards = (not self.guards.failed and len(self.guards.installed) >= 6
                      and all(self.sdk.hooks.has_hook(*entry) is True for entry in self.guards.installed))
            lan, slots = self._session(game)
            row = _cs_snapshot(_cs_os.getpid(), now, int(world.NetMode), len(engine.GamePlayers),
                               int(game.NumPlayers), len(world.GRI.PRIArray), slots, guards, lan)
            _cs_write(self.path, row)
            self.play.poll(world, row, now)
        except Exception:
            # Allow the last successful snapshot to expire if a sample cannot be read.
            try:
                self.play.finish(now)
            except Exception:
                pass
