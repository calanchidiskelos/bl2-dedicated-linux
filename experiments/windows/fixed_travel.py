"""Caverns-only travel guards for the dedicated Windows sensor, after init_watch.py."""
import json
import re
import time


# The six terminal and map-travel entry points verified in guest_travel.GT_GUARDS.
# Do not block client disconnects, menu returns or the loader's ServerTravel.
_FIXED_PC = "ServerTeleportPlayerToStation"
_FIXED_GUARDS = {
    _FIXED_PC: ("StationDefinition",),
    "InitiateTravel": ("InstigatingPlayer", "StationDefinitionName", "Behavior",
                       "EventInterface", "StationDefinition"),
    "TravelToFastTravelStation": ("StationDefinitionName",),
    "TravelToStation": ("DestTravelStation", "bForceLevelLoad"),
    "TravelToRealDestinationLevel": (),
    "DoTravelTheWorld": (),
}


class FixedTravel:
    """Keep admission closed until every reflected travel entry point is guarded."""

    def __init__(self, sdk, path, *, capacity=1):
        if type(capacity) is not int or capacity not in (1, 4):
            raise ValueError("Unsupported capacity")
        self.capacity = capacity
        self.sdk, self.path = sdk, path
        self.installed = []
        self.failed = False
        self.blocked = 0

    def _emit(self, event, **fields):
        row = dict(event=event, wall=time.monotonic(), **fields)
        with self.path.open("a", encoding="ascii") as stream:
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")

    def _fail(self, reason):
        if not self.failed:
            self.failed = True
            try:
                self._emit("failed", reason=reason)
            except Exception:
                pass
        return False

    def _guard(self, method):
        block = self.sdk.hooks.Block

        def prevent(_obj, _args, _ret, _func):
            # Never inspect player-supplied arguments or let a log error permit travel.
            if self.blocked < 126:
                self.blocked += 1
                try:
                    self._emit("blocked", method=method)
                except Exception:
                    self._fail("log")
            return block
        return prevent

    def _routes(self, game):
        self.stage = "classes"
        controller = self.sdk.find_class("WillowGame.WillowPlayerController")
        base_game = self.sdk.find_class("WillowGame.WillowGameInfo")
        targets = {}

        def include(fn, method, required):
            self.stage = "resolve_" + method
            route = iw_route(fn)
            if route in targets:
                return
            # The active method is resolved on the actual cooperative game or
            # controller CDO, just like GuestTravel.bind. A reflected Outer can
            # be a generic UObject. Resolve extra classes through the SDK.
            match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]{0,80}\.[A-Za-z_][A-Za-z0-9_]{0,80})"
                                 r":(?:[A-Za-z_][A-Za-z0-9_]{0,80}[:.])?" + method, route)
            if not match:
                if required:
                    self.stage = ("format_" if route else "missing_") + method
                    raise ValueError("Unexpected travel owner")
                return
            if not required:
                self.stage = "override_" + method
                if not match[1].startswith("WillowGame."):
                    return
                owner = self.sdk.find_class(match[1])
                base = controller if method == _FIXED_PC else base_game
                if owner != base and not owner._inherits(base):
                    return
            self.stage = "signature_" + method
            if iw_params(fn) != list(_FIXED_GUARDS[method]):
                raise ValueError("Unexpected travel signature")
            targets[route] = method

        # Resolve all six active methods first. Then include loaded subclass and
        # state overrides, even when the active object resolved a parent method.
        for method in _FIXED_GUARDS:
            obj = controller.ClassDefaultObject if method == _FIXED_PC else game
            include(iw_func(obj, method), method, True)
        self.stage = "functions"
        for fn in self.sdk.find_all("Core.Function"):
            method = str(fn.Name)
            if method in _FIXED_GUARDS:
                include(fn, method, False)
        return targets

    def ready(self, world, engine):
        if self.failed or iw_route(world).partition(".")[0].casefold() != "caverns_p":
            return False
        reason = "context"
        try:
            game = world.Game
            if (world.NetMode != 1 or len(engine.GamePlayers) or game.MaxPlayers != self.capacity
                    or str(game.Class.Name) != "WillowCoopGameInfo" or not 0 <= game.NumPlayers <= self.capacity
                    or world.bStartup or not world.bBegunPlay or len(world.PreparingLevelNames)
                    or world.CommittedPersistentLevel is not None):
                return False
            hooks = self.sdk.hooks
            if not self.installed:
                if game.NumPlayers or len(world.GRI.PRIArray):
                    return self._fail("occupied")
                reason = "declarations"
                routes = self._routes(game)
                reason = "registration"
                for route, method in routes.items():
                    registration = (route, hooks.Type.PRE, "bl2_fixed_travel." + method)
                    if hooks.add_hook(*registration, self._guard(method)) is not True:
                        return self._fail(reason)
                    self.installed.append(registration)
                if not all(hooks.has_hook(*entry) is True for entry in self.installed):
                    return self._fail(reason)
                reason = "log"
                self._emit("registered", guards=len(_FIXED_GUARDS), hooks=len(self.installed),
                           routes=sorted(routes))
            elif not all(hooks.has_hook(*entry) is True for entry in self.installed):
                return self._fail("hook_lost")
            return True
        except Exception:
            return self._fail(self.stage if reason == "declarations" else reason)
