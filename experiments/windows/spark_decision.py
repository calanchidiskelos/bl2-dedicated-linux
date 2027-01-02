"""Passive, synchronous diagnostics for one stock Spark initialization request."""
import threading as _sd_thread
import time as _sd_time


_SD_PROCESS = "GearboxFramework.SparkInitializationProcess"
_SD_EDGES = (_SD_PROCESS + ":InitWithController", _SD_PROCESS + ":StartProcess")
_SD_OWNERS = frozenset((
    _SD_PROCESS, "GearboxFramework.SparkInterfaceImpl", "GearboxFramework.GearboxEngine",
    "OnlineSubsystemSteamworks.SparkInterfaceSteamworks",
    "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks",
    "Engine.OnlineSubsystem", "Engine.OnlinePlayerInterface", "Engine.OnlineSystemInterface",
    "Engine.Engine", "Engine.GameEngine", "Engine.Actor", "Engine.WorldInfo", "Engine.GameInfo",
    "Engine.Controller", "Engine.PlayerController", "Engine.LocalPlayer", "Engine.GameViewportClient",
    "WillowGame.WillowGameEngine", "WillowGame.WillowGameInfo", "WillowGame.WillowPlayerController",
    "WillowGame.WillowLeviathanService",
))
_SD_PRESENCE = frozenset(("GetLocalPlayer", "GetPrimaryLocalPlayer", "GetLocalPlayerFromControllerId",
                          "FindPlayerByControllerId", "GetPlayerControllerFromId", "GetGameViewportClient"))
_SD_PREDICATES = _SD_PRESENCE | frozenset((
    "IsTmsComplete", "GetLoginStatus", "IsLoggedIn", "IsDisabled", "IsInitializing",
    "IsInitialized", "IsSparkEnabled", "IsShiftEnabled", "IsDedicatedServer", "IsServer",
    "IsLocalPlayer", "IsLocalController", "IsPrimaryPlayer", "IsOnline", "IsNetworkConnected",
    "IsGearboxAccountSignedIn", "IsGearboxAccountAuthenticated",
))


class SparkDecision:
    """Install immediately before StartSparkInitialization and close in its finally block."""

    def __init__(self, sdk, log):
        self.log, self.hooks = log, sdk.hooks
        self.thread = _sd_thread.get_ident()
        self.tag = "bl2_spark_decision"
        self.closed = self.expired = self.truncated = False
        self.rows, self.stack, self.installed, self.monitored = [], [], [], []
        self.errors = self.gaps = self.checks = 0
        self.ready = False
        try:
            obj_type = getattr(getattr(sdk, "unreal", None), "UObject", None)
            self.object_type = obj_type if isinstance(obj_type, type) else ()
            self._predicates(sdk)
            self.start = _sd_time.monotonic()
            self.ready = True
        except Exception:
            self.errors += 1

    def _add(self, path, phase, action):
        try:
            kind = getattr(self.hooks.Type, phase)
            label = self.tag + "_" + phase.lower()
            if self.hooks.has_hook(path, kind, label):
                self.errors += 1
                return False
            self.hooks.add_hook(path, kind, label, action)
            if self.hooks.has_hook(path, kind, label) is True:
                self.installed.append((path, kind, label))
                return True
        except Exception:
            pass
        self.errors += 1
        return False

    def _predicates(self, sdk):
        # Inspect function declarations only. Use exact class and method names,
        # including the Steamworks implementation where a method is overridden.
        until = _sd_time.monotonic() + 2
        for i, fn in enumerate(sdk.find_all("Core.Function")):
            if len(self.monitored) >= 64 or (i % 128 == 0 and _sd_time.monotonic() > until):
                self.truncated = True
                break
            try:
                method = str(fn.Name)
                if method not in _SD_PREDICATES:
                    continue
                path = str(fn._path_name())
                owner, _, name = path.partition(":")
                if owner not in _SD_OWNERS or name != method or path in self.monitored:
                    continue
                if method in _SD_PRESENCE:
                    returns = [str(p.Class.Name) for p in fn._properties() if int(p.PropertyFlags) & 1024]
                    if returns != ["ObjectProperty"]:
                        continue
                if self._add(path, "POST", self._predicate(path, method)):
                    self.monitored.append(path)
            except Exception:
                self.errors += 1

    def _active(self):
        if self.closed or not self.ready or self.expired or self.thread != _sd_thread.get_ident():
            return False
        if _sd_time.monotonic() - self.start > 5:
            self.expired = True
            return False
        return True

    def _record(self, stage, path, **flags):
        if len(self.rows) >= 48:
            self.truncated = True
            return
        self.rows.append(dict(action="sp_decision", stage=stage, path=path, depth=len(self.stack),
                              ms=round((_sd_time.monotonic() - self.start) * 1000), **flags))

    def observe(self, method, phase, result):
        # Reuse the game's existing timeline observer, never install a second
        # pair of hooks for the same initialization boundaries.
        path = _SD_PROCESS + ":" + method
        if path not in _SD_EDGES or phase not in ("pre", "post") or not self._active():
            return
        if phase == "pre":
            if len(self.stack) >= 8:
                self.gaps += 1
                self.ready = False
                return
            self.stack.append(path)
            self._record("enter", path)
        elif not self.stack or self.stack[-1] != path:
            self.gaps += 1
            self.ready = False
        else:
            self._record("return", path, boolean=result if type(result) is bool else None)
            self.stack.pop()

    def _predicate(self, path, method):
        def watch(_obj, _args, result, _fn):
            if not self.stack or not self._active() or (self.truncated and len(self.rows) >= 48):
                return
            flags = {}
            if method in _SD_PRESENCE:
                if result is None or isinstance(result, self.object_type):
                    flags["present"] = result is not None
            elif method == "GetLoginStatus":
                try:
                    status = result.name
                except Exception:
                    status = None
                if type(status) is str and status in ("LS_LoggedIn", "LS_NotLoggedIn", "LS_UsingLocalProfile"):
                    flags["logged_in"] = status == "LS_LoggedIn"
            elif type(result) is bool:
                flags["boolean"] = result
            self.checks += 1
            self._record("check", path, in_start=_SD_EDGES[1] in self.stack, **flags)
        return watch

    def close(self):
        if self.closed:
            return
        self.closed = True
        removed = 0
        for path, kind, label in reversed(self.installed):
            try:
                if self.hooks.remove_hook(path, kind, label) is True:
                    removed += 1
            except Exception:
                self.errors += 1
        # Avoid file I/O in game callbacks, even when invoked recursively.
        for row in self.rows:
            try:
                self.log(**row)
            except Exception:
                self.errors += 1
        try:
            self.log(action="sp_decision_summary", monitored=self.monitored, checks=self.checks,
                     registered=len(self.installed), removed=removed, ready=self.ready,
                     gaps=self.gaps, unfinished=len(self.stack), errors=self.errors,
                     expired=self.expired, truncated=self.truncated)
        except Exception:
            pass
