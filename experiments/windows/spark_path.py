"""Observe Spark and support opt-in native requests on a vacant test server."""
import os as _sp_os
import re as _sp_re
import time as _sp_clock

SPARK_DELEGATES = ("SparkInitializedDelegate", "SparkEmergencyMessageDelegate", "EntitlementsUpdatedDelegate")
_SPARK_PACKAGE = ("Engine", "WillowGame", "GearboxFramework", "IpDrv", "OnlineSubsystemSteamworks")
_SPARK_SELECT = ("sparkinit", "initspark", "emergencymessage", "entitlementsupdated",
                 "initializespark", "startspark", "onspark", "sparkstartup", "sparkconnect",
                 "titlefile", "titleupdate", "titlemanaged", "titlestorage", "iniloc", "downloadpatch",
                 "patcher", "downloadtitle", "checkforpatch", "hotfix", "onlinepatch")


def sp_read(fn):
    try:
        return fn()
    except Exception:
        return None


def sp_label(value):
    text = str(value)
    if _sp_re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,80}", text):
        return text
    return None


def sp_params(desc):
    """Field types and directions only. No argument/default values."""
    return [(sp_label(p.Class.Name), int(p.PropertyFlags) & 0x510) for p in desc._properties()
            if int(p.PropertyFlags) & 128][:16]


def sp_bound_name(obj):
    fn = sp_read(lambda: obj.func) or sp_read(lambda: obj._func)
    owner = sp_read(lambda: obj.object)
    if fn is None or owner is None:
        return None
    return dict(owner=sp_read(lambda: sp_label(owner.Class.Name)), method=sp_read(lambda: sp_label(fn.Name)),
                checked=sp_read(lambda: sp_params(fn)))


def sp_bindings(args):
    """Called only in the PRE hook of StartSparkInitialization, never invokes a delegate."""
    return {key: sp_read(lambda: sp_bound_name(getattr(args, key))) for key in SPARK_DELEGATES}


def spark_path(sdk, engine):
    spark = sp_read(lambda: engine.SparkInterface)
    method = sp_read(lambda: spark.StartSparkInitialization)
    desc = sp_read(lambda: method.func) or sp_read(lambda: method._func)
    fields = {}
    if desc is not None:
        for prop in desc._properties():
            if int(prop.PropertyFlags) & 128 and str(prop.Name) in SPARK_DELEGATES:
                fields[str(prop.Name)] = sp_read(lambda: sp_params(prop.Signature))
    found, active = {}, {}
    for fn in sdk.find_all("Core.Function"):
        method_name = sp_read(lambda: str(fn.Name))
        if not method_name or not (str(sp_read(lambda: fn.Outer.Name)) in ("IniLocPatcher", "SparkInitializationProcess")
                                   or "Tms" in method_name or "TMS" in method_name
                                   or any(key in method_name.lower() for key in _SPARK_SELECT)
                                   or method_name in ("HttpInit", "InitWithController", "CompleteInitialization",
                                                      "OnSparkRequestComplete", "GetStateName")):
            continue
        path = sp_read(lambda: str(fn._path_name()))
        if not path or path.split(".", 1)[0] not in _SPARK_PACKAGE or not _sp_re.fullmatch(
                r"[a-zA-Z0-9_]+\.[a-zA-Z0-9_]+:[a-zA-Z0-9_]+", path):
            continue
        kind = path.partition(":")[0]
        if kind not in active and len(active) < 40:
            active[kind] = sp_read(lambda: sum(1 for obj in sdk.find_all(kind)
                                                if not str(obj.Name).startswith("Default__")))
        found[path] = sp_read(lambda: sp_params(fn))
        if len(found) >= 96:
            break
    return dict(signatures=fields, functions=found, live=active,
                locals=sp_read(lambda: len(engine.GamePlayers)))


_PRESS = "WillowGame.WillowGFxMoviePressStart"
_CONTROLLER = "WillowGame.WillowPlayerController"
_PATCHER = "Engine.IniLocPatcher"
_SPARK_IMPL = "GearboxFramework.SparkInterfaceImpl"


def _sp_local_context(sdk, engine):
    """Distinguish a class declaration from an actual local player or viewport."""
    def instances(kind):
        return [obj for obj in sdk.find_all(kind, exact=False)
                if not str(obj.Name).startswith("Default__") and obj != obj.Class.ClassDefaultObject]

    def count(kind):
        return sp_read(lambda: len(instances(kind)))

    def viewport():
        target = engine.GameViewport
        if target is None:
            return False
        return any(obj == target for obj in instances("Engine.GameViewportClient"))

    return dict(registered=len(engine.GamePlayers),
                players=count("Engine.LocalPlayer"), controllers=count("Engine.PlayerController"),
                viewports=count("Engine.GameViewportClient"),
                viewport_assigned=sp_read(lambda: engine.GameViewport is not None),
                viewport_live=sp_read(viewport),
                player_class=sp_read(lambda: engine.LocalPlayerClass is not None))


def sp_service_routes(sdk, world, engine):
    """Offline inventory of compiled service declarations. Never call a login method."""
    if (int(world.NetMode) != 1 or len(engine.GamePlayers) or world.Game.NumPlayers
            or len(world.GRI.PRIArray) or world.Game.MaxPlayers != 4):
        return None
    owners = _sp_re.compile(
        r"Spark|Leviathan|GameServer|Dedicated|ServerAuth|OnlineAuth|OnlineSubsystem|"
        r"OnlinePlayerInterface|OnlineGameInterface|OnlineLobbyInterface|OnlineSystemInterface|"
        r"^Willow(?:GameEngine|GameInfo|CoopGameInfo|Globals|PlayerController|GFxMoviePressStart)$|"
        r"^(?:Engine|GameEngine|GameInfo|Controller|PlayerController|IniLocPatcher|Player)$|"
        r"LocalPlayer$|GameViewportClient$|^GamePlayers?$|^UIInteraction$", _sp_re.I)
    methods = _sp_re.compile(
        r"Login|LogOn|LoggedIn|SignIn|SignedIn|Dedicated|GameServer|ServerAuth|Authenticate|"
        r"AuthServer|AuthGame|InitOnline|OnlineInit|RegisterServer|StartServer|TMS|DownloadPatch|"
        r"InitWithController|SparkInit|StartProcess|InitSpark|PatcherFile|StartOnlineGame|"
        r"InitServer|CreateServer|RegisterHost|^GetControllerId$|^GetLocalPlayer|^IsLocal|"
        r"^IsPrimary|^AutoLogin|^IsServer|^GetOnlineSubsystem|^GetPlayerInterface|"
        r"^(?:Create|Add|Remove|Set|Find|Register|Unregister|Init|Get)(?:Initial|Local|Game|Primary)?Player$|"
        r"LocalPlayer|GameViewport|^SpawnPlayActor$|^SetControllerId$|^GetPlayerControllerFromId$", _sp_re.I)
    # Never export fields, argument names, values, object paths, account material
    # or generic third-party/mod classes. File size limits apply independently.
    omit = _sp_re.compile(r"password|ticket|secret|token|credential|uniqueid|authkey", _sp_re.I)
    services = {}
    for role, getter in (("engine", lambda: engine), ("game", lambda: world.Game),
                         ("spark", lambda: engine.SparkInterface),
                         ("subsystem", lambda: world.Game.OnlineSub),
                         ("player_interface", lambda: world.Game.OnlineSub.PlayerInterface),
                         ("game_interface", lambda: world.Game.GameInterface),
                         ("auth_interface", lambda: world.Game.OnlineSub.AuthInterface),
                         ("lobby", lambda: world.Game.OnlineSub.LobbyInterface)):
        name = sp_read(lambda: str(getter().Class._path_name()))
        if (name and name.partition(".")[0] in _SPARK_PACKAGE and
                _sp_re.fullmatch(r"\w+\.\w{1,84}", name, _sp_re.ASCII) and owners.search(name.split(".")[1])):
            services[role] = name
    found = {}
    truncated = False
    for fn in sdk.find_all("Core.Function"):
        key = sp_read(lambda: str(fn.Name))
        if not key or not methods.search(key) or omit.search(key):
            continue
        route = sp_read(lambda: str(fn._path_name()))
        if not route or not _sp_re.fullmatch(r"\w+\.\w{1,84}:\w{1,88}", route, _sp_re.ASCII):
            continue
        owner, _, method = route.partition(":")
        package, _, cls = owner.partition(".")
        if (package not in _SPARK_PACKAGE or method != key or omit.search(cls)
                or not (owners.search(cls) or _sp_re.search(
                    r"Dedicated|GameServer|ServerAuth|AuthServer|RegisterServer|InitServer|TMS", key, _sp_re.I))):
            continue
        if len(found) >= 384:
            truncated = True
            break
        found[route] = dict(static=sp_read(lambda: bool(int(fn.FunctionFlags) & 0x2000)),
                            params=sp_read(lambda: sp_params(fn)))
    return dict(services=services, functions=found, truncated=truncated,
                local_context=_sp_local_context(sdk, engine))


def sp_view_fields(owner, names):
    """Only reflected field declarations. Opaque native structs stay unknown."""
    out = {}
    for name in names:
        prop = sp_read(lambda: owner.Class._find_prop(name))
        kind = sp_read(lambda: sp_label(prop.Class.Name))
        item = dict(kind=kind, present=None)
        if kind == "StructProperty":
            item["struct"] = sp_read(lambda: sp_label(prop.Struct.Name))
        if kind in ("ObjectProperty", "ClassProperty") and name not in ("Viewport", "ViewportFrame"):
            item["present"] = sp_read(lambda: owner._get_field(prop) is not None)
        out[name] = item
    return out


def sp_view_api(sdk, engine, view):
    """Inventory of engine entry points. Never call renderer or UI methods."""
    functions = {}
    for fn in sdk.find_all("Core.Function"):
        key = sp_read(lambda: str(fn.Name))
        if not key or not _sp_re.search(
                r"Viewport|Headless|Offscreen|CreateWindow|^Init$|^PostRender$|^Detach$|^RenderFrame$", key, _sp_re.I):
            continue
        route = sp_read(lambda: str(fn._path_name()))
        if (not route or not _sp_re.fullmatch(
                r"(?:Engine|WinDrv|WillowGame|GearboxFramework)\.(?:Engine|GameEngine|WillowGameEngine|"
                r"Client|WindowsClient|WillowClient|(?:Willow)?GameViewportClient|(?:Willow)?LocalPlayer)"
                r":[A-Za-z][A-Za-z0-9_]{0,80}", route) or route.partition(":")[2] != key):
            continue
        if len(functions) == 96:
            break
        functions[route] = sp_read(lambda: sp_params(fn))
    return dict(functions=functions, capped=len(functions) >= 96,
                engine=sp_view_fields(engine, ("Client", "GameViewport", "ConsoleClass")),
                view=sp_view_fields(view, ("Viewport", "ViewportFrame", "ViewportConsole", "UIController",
                                           "UIControllerClass")),
                clients=sp_read(lambda: sum(1 for obj in sdk.find_all("Engine.Client", exact=False)
                                            if not str(obj.Name).startswith("Default__"))))


class LocalLifetime:
    """Short read-only trace independent of the rate-limited server samples."""
    events = ("AddLocalPlayer", "NotifyPlayerAdded", "RemovePlayer",
              "RemoveLocalPlayer", "NotifyPlayerRemoved", "LayoutPlayers", "Detach",
              "Init", "PostRender", "GetViewportSize", "NotifyGameSessionEnded")
    signals = ("Engine.GameInfo:Tick", "WillowGame.WillowGameInfo:Tick",
               "WillowGame.WillowCoopGameInfo:Tick", "Engine.GameInfo:Timer",
               "Engine.Actor:Timer", "Engine.Actor:Tick")

    def __init__(self, owner, engine, world):
        self.owner, self.engine, self.world = owner, engine, world
        self.origin = _sp_clock.monotonic()
        self.game_origin = sp_read(lambda: float(world.TimeSeconds))
        self.bound = []
        self.last = None
        self.count = 0
        self.busy = False
        self.first_tick = True
        self.failures = 0

    def mark(self, where, *, force=False, receiver=None):
        if self.busy or self.owner.done or self.count >= 36:
            return
        self.busy = True
        try:
            stamp = _sp_clock.monotonic()
            user, view = self.owner.user, self.owner.view
            current = self.engine.GamePlayers
            fields = dict(registered=len(current), attached=self.engine.GameViewport is not None,
                          same_binding=self.engine.GameViewport == view,
                          platform_client=sp_read(lambda: self.engine.Client is not None),
                          no_render=sp_read(lambda: view.bDisableWorldRendering is True),
                          matching=sp_read(lambda: len(current) == 1 and current[0] == user) if user is not None else None,
                          linked=sp_read(lambda: user.ViewportClient == view),
                          actor=sp_read(lambda: user.Actor is not None),
                          roster=sp_read(lambda: len(self.world.GRI.PRIArray)))
            if force or fields != self.last:
                self.count += 1
                self.last = fields
                self.owner.log(action="local_edge", at=where,
                               ms=round((stamp - self.origin) * 1000, 3),
                               game_ms=sp_read(lambda: round((self.world.TimeSeconds - self.game_origin) * 1000, 2)),
                               same_view=receiver == view if receiver is not None else None,
                               same_user=receiver == user if receiver is not None and user is not None else None,
                               **fields)
        except Exception:
            self.failures += 1
        finally:
            self.busy = False

    def watch(self, route, post, signal):
        hooks = self.owner.sdk.hooks
        phase = "post" if post else "pre"
        kind = hooks.Type.POST if post else hooks.Type.PRE
        label = "bl2_lifetime_" + phase

        def observe(obj, _args, _ret, _fn):
            if signal:
                if self.owner.started is not None and _sp_clock.monotonic() < self.origin + 4:
                    self.mark(phase + "/" + route, force=self.first_tick)
                    self.first_tick = False
            else:
                self.mark(phase + "/" + route, force=True, receiver=obj)

        hooks.add_hook(route, kind, label, observe)
        if hooks.has_hook(route, kind, label) is True:
            self.bound.append((route, kind, label))

    def install(self):
        for route in self.signals:
            sp_read(lambda: self.watch(route, False, True))
        for post in (False, True):
            sp_read(lambda: self.watch("Engine.LocalPlayer:ViewportClosed", post, False))
        for cls in ("Engine.GameViewportClient", self.owner.viewport_type):
            for name in self.events:
                for post in (False, True):
                    sp_read(lambda: self.watch(cls + ":" + name, post, False))
        return sorted({route for route, _, _ in self.bound})

    def close(self):
        for args in self.bound:
            sp_read(lambda: self.owner.sdk.hooks.remove_hook(*args))
        self.bound.clear()


class LocalUserTrial:
    """One headless CreatePlayer request. A disposable process owns its lifetime."""
    viewport_type = "WillowGame.WillowGameViewportClient"
    target_map = "caverns_p"
    shape = [("IntProperty", 0), ("StrProperty", 256), ("BoolProperty", 0), ("ObjectProperty", 1280)]

    def __init__(self, sdk, log):
        self.sdk, self.log = sdk, log
        self.sent = self.done = False
        self.view = self.user = None
        self.spark_test = None
        self.next = 0
        self.samples = 0
        self.started = None
        self.trace = None
        self.retain = False
        self.bind_view = False
        self.initial = False
        self.bound_view = None
        self.view_only = False

    def finish(self, result):
        if not self.done:
            self.done = True
            if self.trace is not None:
                self.trace.close()
                self.log(action="local_coverage", failed=self.trace.failures, capped=self.trace.count >= 36)
            self.log(action="local_finish", result=result)

    def empty(self, world, engine):
        return (int(world.NetMode) == 1 and str(world._path_name()).split(".")[0].lower() == self.target_map
                and engine.GameViewport == self.bound_view and not world.bStartup and world.bBegunPlay
                and not len(world.PreparingLevelNames) and world.Game.MaxPlayers == 4
                and world.Game.NumPlayers == 0 and not len(world.GRI.PRIArray)
                and len(world.Game.OnlineSub.Sessions) == 0)

    def verify(self, world, engine):
        info = _sp_local_context(self.sdk, engine)
        game = world.Game
        self.samples += 1
        self.log(action="local_check", details=info, net=int(world.NetMode), players=int(game.NumPlayers),
                 sample=self.samples, elapsed=round(_sp_clock.monotonic() - self.started, 3),
                 capacity=int(game.MaxPlayers), roster=len(world.GRI.PRIArray), sessions=len(game.OnlineSub.Sessions),
                 actor=sp_read(lambda: self.user.Actor is not None),
                 assigned=sp_read(lambda: self.user.ViewportClient == self.view),
                 primary=sp_read(lambda: self.user.ControllerId == 0))
        return (self.empty(world, engine) and info["players"] == info["registered"] == 1
                and info["viewports"] == 1 and info["controllers"] == 0
                and self.user == engine.GamePlayers[0] and self.user.Outer == engine
                and self.user.Actor is None and self.user.ViewportClient == self.view
                and self.user.ControllerId == 0)

    def start(self, world, engine, *, online=False):
        if self.sent:
            return
        self.sent = True
        stage = "context"
        try:
            if self.initial and (online or self.target_map != "caverns_p" or self.retain or self.view_only
                                 or _sp_os.environ.get("BL2_SERVICE_INSPECT") != "1"):
                return self.finish(stage)
            if not self.allowed(online):
                return self.finish("context")
            if self.view_only and (not self.bind_view or isinstance(self, MenuPairTrial)):
                return self.finish(stage)
            if (self.retain or self.bind_view) and (online or _sp_os.environ.get("BL2_SERVICE_INSPECT") != "1"
                    or self.retain and (self.target_map != "caverns_p" or self.bind_view)
                    or self.bind_view and self.target_map not in ("caverns_p", "menumap")):
                return self.finish("context")
            if (not self.empty(world, engine) or len(engine.GamePlayers)
                    or engine.LocalPlayerClass is None):
                return self.finish(stage)
            info = _sp_local_context(self.sdk, engine)
            if not info["players"] == info["viewports"] == info["controllers"] == 0:
                return self.finish("occupied")
            stage = "class"
            cls = self.sdk.find_class(self.viewport_type)
            if engine.GameViewportClientClass != cls:
                return self.finish(stage)
            stage = "signature"
            fn = cls.ClassDefaultObject.CreatePlayer.func
            if (str(fn._path_name()) != self.viewport_type + ":CreatePlayer" or sp_params(fn) != self.shape
                    or [str(p.Name) for p in fn._properties() if int(p.PropertyFlags) & 128][:3]
                    != ["ControllerId", "OutError", "bSpawnActor"]):
                return self.finish(stage)
            # Use a new engine-owned service object. Never write GamePlayers,
            # open a window or set login state.
            stage = "view"
            self.log(action="local_step", stage=stage)
            # mods_base 3.8, WillowObjectFlags.KEEP_ALIVE. No changes to the
            # engine, the account, or any object predating this offline test.
            keep_alive = 0x4000
            self.view = (self.sdk.construct_object(cls, engine, flags=keep_alive)
                         if self.retain else self.sdk.construct_object(cls, engine))
            if (self.view is None or self.view == cls.ClassDefaultObject or self.view.Class != cls
                    or self.view.Outer != engine or self.view.CreatePlayer.func != fn
                    or not self.empty(world, engine) or len(engine.GamePlayers)):
                return self.finish(stage)
            stage = "create"
            if self.bind_view:
                self.log(action="local_view_api", inventory=sp_read(lambda: sp_view_api(self.sdk, engine, self.view)))
            self.trace = LocalLifetime(self, engine, world)
            self.log(action="local_step", stage=stage, watchers=self.trace.install(), retain=self.retain)
            if self.bind_view:
                # Disposable offline server only. No Init(), renderer or OS
                # window. Never replace a viewport or reattach a detached one.
                stage = "bind_view"
                if engine.GameViewport is not None or type(self.view.bDisableWorldRendering) is not bool:
                    return self.finish(stage)
                self.view.bDisableWorldRendering = True
                if self.view.bDisableWorldRendering is not True:
                    return self.finish(stage)
                self.log(action="local_step", stage=stage)
                self.trace.mark("before_binding", force=True)
                engine.GameViewport = self.view
                self.bound_view = self.view
                self.trace.mark("bound", force=True)
                if not self.empty(world, engine) or len(engine.GamePlayers):
                    return self.finish(stage)
                if self.view_only:
                    self.started = _sp_clock.monotonic()
                    self.log(action="local_view_only")
                    return
                stage = "create"
            self.trace.mark("before_create")
            if self.initial:
                stage = "initial"
                answer = self.initial_player(engine)
            else:
                answer = self.view.CreatePlayer(0, "", False)
            stage = "response"
            if not isinstance(answer, tuple) or len(answer) != 2 or answer[0] is None or answer[1] != "":
                return self.finish(stage)
            self.user = answer[0]
            self.started = _sp_clock.monotonic()
            self.next = self.started + 1
            self.trace.mark("returned", force=True)
            stage = "verify"
            if not self.verify(world, engine):
                return self.finish(stage)
            stage = "controller"
            if not self.prepare(world, engine):
                return self.finish(stage)
            if self.retain:
                stage = "retention"
                self.user.ObjectFlags |= keep_alive
                if not all(obj.ObjectFlags & keep_alive for obj in (self.user, self.view)):
                    return self.finish(stage)
                self.log(action="local_retained", user=True, view=True)
            if online:
                self.spark_test = SparkTrial(self.sdk, self.log, capacity=4, local_trial=self)
            self.log(action="local_registered")
            self.trace.mark("end_create", force=True)
        except Exception:
            self.finish(stage)

    def allowed(self, online):
        return True

    def initial_player(self, engine):
        """Let the stock startup method pick a slot, without allowing an actor."""
        api = self.view.CreateInitialPlayer
        if (str(api.func._path_name()) != "Engine.GameViewportClient:CreateInitialPlayer"
                or sp_params(api.func) != [("StrProperty", 256), ("BoolProperty", 1280)]):
            raise ValueError("initial")
        route = self.viewport_type + ":CreatePlayer"
        hooks = self.sdk.hooks
        calls = []

        def actor_guard(obj, args, _ret, _fn):
            allowed = (obj == self.view and not calls and sp_read(lambda: args.bSpawnActor) is False
                       and sp_read(lambda: args.ControllerId) == 0)
            calls.append(allowed)
            if not allowed:
                return hooks.Block, None

        key = "bl2_initial_no_actor"
        hooks.add_hook(route, hooks.Type.PRE, key, actor_guard)
        try:
            if hooks.has_hook(route, hooks.Type.PRE, key) is not True:
                raise ValueError("initial")
            ok, error = api("")
            self.log(action="local_initial", accepted=ok is True, one_primary=calls == [True],
                     reported_error=bool(error))
            if ok is not True or error != "" or calls != [True] or len(engine.GamePlayers) != 1:
                raise ValueError("initial")
            return engine.GamePlayers[0], ""
        finally:
            hooks.remove_hook(route, hooks.Type.PRE, key)

    def prepare(self, world, engine):
        return True

    def poll_view(self, world, engine):
        if not self.view_only or self.done or self.started is None:
            return
        self.trace.mark("view_timer", force=True)
        if engine.GameViewport is None:
            return self.finish("view_detached")
        if not self.empty(world, engine) or len(engine.GamePlayers) or self.view.bDisableWorldRendering is not True:
            return self.finish("view_context_changed")
        if _sp_clock.monotonic() - self.started >= 10:
            self.finish("view_stable")

    def poll(self, world, engine, login, vacant):
        test = self.spark_test
        if self.done or self.started is None or _sp_clock.monotonic() < self.next:
            return
        self.next = _sp_clock.monotonic() + 2
        try:
            if not self.verify(world, engine):
                if not len(engine.GamePlayers) and self.user.ViewportClient is None:
                    return self.finish("user_detached")
                return self.finish("context_changed")
            if vacant is not True or test is not None and login is not True:
                return self.finish("context_changed")
            if self.samples < 3:
                return
            if test is None:
                return self.finish("registered_without_actor")
            service = engine.SparkInterface
            signed = ServerLogin.account(service, "IsGearboxAccountSignedIn")
            authenticated = ServerLogin.account(service, "IsGearboxAccountAuthenticated")
            self.log(action="local_account", steam=login, signed=signed, authenticated=authenticated,
                     tms=sp_read(lambda: service.IsTmsComplete() is True))
            test.tick(world, engine, approved=True, free=True)
            if test.phase == "initialized":
                self.finish("authenticated" if signed is True and authenticated is True else "account_unconfirmed")
            elif test.phase != "pending":
                self.finish("spark_incomplete")
        except Exception:
            self.finish("inspection_error")


class MenuUserTrial(LocalUserTrial):
    """Same actorless request at the final MenuMap boundary. No map travel."""
    target_map = "menumap"


class MenuPairTrial(MenuUserTrial):
    """Offline only. Pair two new engine objects without logging in a character."""
    pc = None

    def allowed(self, online):
        return (not online and not self.retain and _sp_os.environ.get("BL2_SERVICE_INSPECT") == "1"
                and not _sp_os.environ.get("BL2_SPARK_PROBE"))

    def prepare(self, world, engine):
        cls = self.sdk.find_class(_CONTROLLER)
        shape = [("ClassProperty", 0), ("ObjectProperty", 16), ("NameProperty", 16), ("StructProperty", 16),
                 ("StructProperty", 16), ("ObjectProperty", 16), ("BoolProperty", 16), ("ObjectProperty", 1280)]
        if (not StartupFiles.matches(world.Game, "Engine.Actor", "Spawn", shape)
                or not self.empty(world, engine) or self.user.Actor is not None
                or len(engine.GamePlayers) != 1 or engine.GamePlayers[0] != self.user):
            return False
        self.log(action="local_step", stage="controller_only")
        pc = world.Game.Spawn(cls)
        if (pc is None or pc.Class != cls or pc.WorldInfo != world or pc.bDeleteMe
                or pc.Player is not None or pc.Pawn is not None or self.user.Actor is not None
                or len(engine.GamePlayers) != 1 or engine.GamePlayers[0] != self.user
                or len(world.Game.OnlineSub.Sessions) or world.Game.NumPlayers != 0
                or len(world.GRI.PRIArray) > 1
                or any(item != pc.PlayerReplicationInfo for item in world.GRI.PRIArray)):
            return False
        # Associate only the new slot and its own unpossessed controller.
        # No writes to the registered list, identity, login or session fields.
        self.pc = pc
        pc.Player = self.user
        self.user.Actor = pc
        self.trace.mark("paired", force=True)
        return self.verify(world, engine)

    def verify(self, world, engine):
        if self.pc is None:
            return super().verify(world, engine)
        pc = self.pc
        game = world.Game
        roster = world.GRI.PRIArray
        info = _sp_local_context(self.sdk, engine)
        self.samples += 1
        self.log(action="local_pair", details=info, net=int(world.NetMode), players=int(game.NumPlayers),
                 sample=self.samples, elapsed=round(_sp_clock.monotonic() - self.started, 3),
                 capacity=int(game.MaxPlayers), roster=len(roster), sessions=len(game.OnlineSub.Sessions),
                 linked=self.user.Actor == pc and pc.Player == self.user, pawn=pc.Pawn is not None)
        return (int(world.NetMode) == 1 and str(world._path_name()).split(".")[0].lower() == self.target_map
                and engine.GameViewport == self.bound_view and not world.bStartup and world.bBegunPlay
                and not len(world.PreparingLevelNames) and game.MaxPlayers == 4 and game.NumPlayers == 0
                and not len(game.OnlineSub.Sessions) and len(roster) <= 1
                and all(item == pc.PlayerReplicationInfo for item in roster)
                and info["players"] == info["registered"] == info["controllers"] == info["viewports"] == 1
                and engine.GamePlayers[0] == self.user and self.user.ControllerId == 0
                and self.user.ViewportClient == self.view and self.user.Actor == pc
                and pc.Player == self.user and pc.Pawn is None and not pc.bDeleteMe and pc.WorldInfo == world)

    def poll(self, world, engine, login, vacant):
        now = _sp_clock.monotonic()
        if self.done or self.pc is None or now < self.next:
            return
        self.next = now + 1
        if vacant is not True or not self.verify(world, engine):
            return self.finish("pair_lost")
        if now - self.started >= 10 and self.samples >= 5:
            self.finish("pair_stable")


class ServerLogin:
    """Observe the native GameInfo login path. Never supply command-line credentials."""
    process = "Engine.GameInfo:ProcessServerLogin"
    auto = "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks:AutoLogin"
    routes = (process, auto, "Engine.GameInfo:OnLoginChange", "Engine.GameInfo:OnLoginFailed",
              "Engine.GameInfo:RegisterServer", "WillowGame.WillowGameInfo:RegisterServer",
              "GearboxFramework.SparkInterfaceImpl:SetTmsComplete",
              "GearboxFramework.SparkInterfaceImpl:StartSparkInitialization")

    def __init__(self, sdk, log):
        self.log, self.counts = log, {}
        self.requested = False
        self.failed = False
        self.accepted = None
        self.since = None
        self.previous = None
        self.complete = False
        self.verified = False
        self.phase = "waiting"
        hooks = sdk.hooks
        kind = hooks.Type.POST
        tag = "bl2_dedicated_login"
        for path in self.routes:
            if (not sp_read(lambda: hooks.add_hook(path, kind, tag, self.listener(path)))
                    or sp_read(lambda: hooks.has_hook(path, kind, tag)) is not True):
                self.failed = True
        self.log(action="server_watch", registered=not self.failed)

    def listener(self, path):
        def after(_caller, _args, result, _fn):
            # Do not keep identities, credentials, arguments or session objects.
            count = self.counts[path] = self.counts.get(path, 0) + 1
            value = result if type(result) is bool and path in (self.process, self.auto) else None
            if path == self.process:
                self.accepted = value
            if path == "Engine.GameInfo:OnLoginFailed":
                self.failed = True
            if count <= 4:
                sp_read(lambda: self.log(action="server_event", method=path, result=value, attempt=self.requested))
        return after

    @staticmethod
    def account(spark, method):
        # Two stock predicates for the already signed-in primary Steam slot.
        if method not in ("IsGearboxAccountSignedIn", "IsGearboxAccountAuthenticated"):
            return None
        def read():
            fn = getattr(spark, method)
            desc = fn.func
            if (str(desc._path_name()) != _SPARK_IMPL + ":" + method or sp_params(desc) !=
                    [("ByteProperty", 0), ("BoolProperty", 1280)]):
                return None
            value = fn(0)
            return value if type(value) is bool else None
        return sp_read(read)

    def tick(self, world, engine, *, eligible, vacant, login):
        if self.complete:
            return self.verified
        game = world.Game
        if (eligible is not True or vacant is not True or login is not True or
                str(world._path_name()).partition(".")[0].lower() != "caverns_p" or
                int(world.NetMode) != 1 or len(engine.GamePlayers) or game.NumPlayers or
                game.MaxPlayers != 4 or len(world.GRI.PRIArray) or len(game.OnlineSub.Sessions)):
            if self.since is not None:
                self.finish("context_changed")
            return False
        if self.failed:
            self.finish("login_or_watch_failed")
            return False
        spark = engine.SparkInterface
        if self.since is None:
            self.since = _sp_clock.monotonic()
            self.phase = "observing"
            # An automatic attempt, even if unsuccessful, must never be repeated.
            already = bool(self.counts.get(self.process) or self.counts.get(self.auto))
            if not already and spark.IsTmsComplete() is False and not self.counts.get(self.routes[-1]):
                method = game.ProcessServerLogin
                if (str(method.func._path_name()) != self.process or
                        sp_params(method.func) != [("BoolProperty", 1280)]):
                    self.finish("signature")
                    return False
                self.requested = True
                result = sp_read(method)
                self.accepted = result if type(result) is bool else None
            self.log(action="server_login", auto_observed=already, requested=self.requested,
                     accepted=self.accepted)
            return False
        info = dict(tms=sp_read(lambda: spark.IsTmsComplete()),
                    signed_in=self.account(spark, "IsGearboxAccountSignedIn"),
                    authenticated=self.account(spark, "IsGearboxAccountAuthenticated"))
        if info != self.previous:
            self.log(action="server_account", **info)
            self.previous = info
        if info["tms"] is True:
            # This only authorizes the existing native Spark probe. It does not
            # authorize session creation or turn a login request into success.
            self.verified = True
            self.finish("native_tms")
        elif _sp_clock.monotonic() - self.since >= (45 if self.accepted is True else 15):
            self.finish("no_native_tms")
        return self.verified

    def finish(self, phase):
        self.phase = phase
        self.complete = True
        self.log(action="server_finish", phase=phase, requested=self.requested,
                 accepted=self.accepted, passed=self.verified)


_PRESS_ROUTES = {
    _CONTROLLER: ("DownloadPatcherFiles", "DownloadPatcherFilesComplete", "HandleDownloadPatcherFileResponse",
                  "OnDownloadedPatcherFile", "OnDownloadPatcherFilesComplete", "AddDownloadPatcherFilesCompleteDelegate",
                  "ClearDownloadPatcherFilesCompleteDelegate"),
    _PRESS: ("BeginStartupProcess", "PerformStartupStep", "GotoNextStartupStep",
             "DoDlcEnumeration", "DlcRefreshComplete", "DlcRefreshCompleteFromBusy",
             "DownloadPatcherFiles", "PatcherDownloadProcessComplete", "DoSparkAuthentication",
             "SessionCreationComplete", "CreateSession", "ContinueToMenu"),
    _SPARK_IMPL: ("GetDownloadPatcherFileName", "SetTmsComplete", "StartSparkInitialization",
                  "IssueSparkRequest", "IssueSparkStringRequest", "OnSparkRequestComplete"),
    _PATCHER: ("Init", "AddFileToDownload", "DownloadFiles", "AddReadFileDelegate", "ClearReadFileDelegate",
               "OnReadFileComplete", "OnReadTitleFileComplete", "ProcessIniLocFile"),
    "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks": ("ReadTitleFile", "OnReadTitleFileComplete",
                                                           "GetTitleFileState", "GetTitleFileContents"),
}


def sp_tms_info(sdk):
    """Report only class names, counts and declarations of the startup components."""
    inventory = {}
    for kind in (_PRESS, _PATCHER, _SPARK_IMPL, _CONTROLLER):
        counts = {}
        objects = sp_read(lambda: sdk.find_all(kind, exact=False))
        if objects is None:
            inventory[kind] = None
            continue
        for obj in objects:
            if str(obj.Name).startswith("Default__"):
                continue
            name = sp_label(obj.Class.Name)
            if name:
                counts[name] = counts.get(name, 0) + 1
        inventory[kind] = counts
    methods = {}
    for fn in sdk.find_all("Core.Function"):
        method = sp_read(lambda: str(fn.Name))
        if method in _PRESS_ROUTES[_CONTROLLER] or method == "Spawn":
            path = sp_read(lambda: str(fn._path_name()))
            if path in (_CONTROLLER + ":" + method, "Engine.Actor:Spawn"):
                methods[path] = dict(params=sp_read(lambda: sp_params(fn)),
                                     static=sp_read(lambda: bool(int(fn.FunctionFlags) & 0x2000)),
                                     names=sp_read(lambda: [sp_label(p.Name) for p in fn._properties()
                                                            if int(p.PropertyFlags) & 128][:16]))
        if method in _PRESS_ROUTES[_PRESS] and sp_read(lambda: str(fn._path_name())) == _PRESS + ":" + method:
            methods[method] = dict(params=sp_read(lambda: sp_params(fn)),
                                   static=sp_read(lambda: bool(int(fn.FunctionFlags) & 0x2000)))
    return dict(instances=inventory, methods=methods)


_DOWNLOAD = _CONTROLLER + ":DownloadPatcherFiles"
_DOWNLOAD_OWNERS = ("Engine.Actor", "Engine.WorldInfo", "Engine.Controller", "Engine.PlayerController",
                    "Engine.OnlineSubsystem", "Engine.OnlinePlayerInterface", _CONTROLLER, _SPARK_IMPL,
                    "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks",
                    "OnlineSubsystemSteamworks.SparkInterfaceSteamworks")
_DOWNLOAD_CHECKS = ("IsLocalController", "IsLocalPlayerController", "IsLocalPlayer", "IsPrimaryPlayer",
                    "IsPrimaryPlayerController", "IsNetMode", "IsStandalone", "IsDedicatedServer",
                    "IsNetworkConnected", "IsOnline", "IsLoggedIn", "GetLoginStatus", "IsSparkEnabled",
                    "IsShiftEnabled", "IsTmsComplete", "GetDownloadPatcherFileName", "IssueSparkRequest",
                    "IssueSparkStringRequest")


def sp_download_context(pc):
    """Compare object relationships without recording any object, identifier or player data."""
    return dict(player=sp_read(lambda: pc.Player is not None), pawn=sp_read(lambda: pc.Pawn is not None),
                pri=sp_read(lambda: pc.PlayerReplicationInfo is not None),
                dedicated=sp_read(lambda: int(pc.WorldInfo.NetMode) == 1),
                subsystem=sp_read(lambda: pc.OnlineSub is not None),
                player_interface=sp_read(lambda: pc.PlayerInterface is not None),
                same_subsystem=sp_read(lambda: pc.OnlineSub is not None and pc.OnlineSub == pc.WorldInfo.Game.OnlineSub),
                same_player_interface=sp_read(lambda: pc.PlayerInterface is not None
                                              and pc.PlayerInterface == pc.OnlineSub.PlayerInterface))


class _DownloadWatch:
    """Short-lived POST observers on reflected implementations, including Steamworks overrides."""
    def __init__(self, sdk, pc, thread):
        import threading
        self.paths, self.checks = [], []
        self.hooks = sdk.hooks
        self.tag = "bl2_download_watch_" + str(thread)
        self.active = True

        def observer(path, method):
            def post(_obj, _args, result, _fn):
                if not self.active or thread != threading.get_ident() or len(self.checks) >= 32:
                    return
                row = dict(path=path)
                if type(result) is bool:
                    row["boolean"] = result
                elif method == "GetDownloadPatcherFileName" and type(result) is str:
                    row["has_name"] = bool(result)
                elif method == "GetLoginStatus":
                    label = sp_read(lambda: result.name)
                    if type(label) is str and label in ("LS_LoggedIn", "LS_NotLoggedIn", "LS_UsingLocalProfile"):
                        row["logged_in"] = label == "LS_LoggedIn"
                self.checks.append(row)
            return post

        # Resolve the methods on live objects. Never call them to produce a sample.
        spark = sp_read(lambda: sdk.find_object("WillowGame.WillowGameEngine",
                                                "Transient.WillowGameEngine_0").SparkInterface)
        for owner in (pc, sp_read(lambda: pc.WorldInfo), sp_read(lambda: pc.OnlineSub),
                      sp_read(lambda: pc.OnlineSub.PlayerInterface), sp_read(lambda: pc.PlayerInterface), spark):
            if owner is None:
                continue
            for key in _DOWNLOAD_CHECKS:
                path = sp_read(lambda: str(getattr(owner, key).func._path_name()))
                if not path or path in self.paths:
                    continue
                kind, _, method = path.partition(":")
                if kind not in _DOWNLOAD_OWNERS or key != method:
                    continue
                if sp_read(lambda: self.hooks.add_hook(path, self.hooks.Type.POST, self.tag,
                                                       observer(path, key))) is True:
                    self.paths.append(path)

    def close(self):
        self.active = False
        for path in self.paths:
            sp_read(lambda: self.hooks.remove_hook(path, self.hooks.Type.POST, self.tag))
        return self.checks


def sp_press_trace(sdk, emit):
    """Observe nested calls through the SDK. No delegate, argument or instance identity is retained."""
    import threading
    # The embedded Python runtime may recreate its thread state between
    # callbacks on the same game thread. Do not rely on threading.local().
    stacks = {}
    downloads = {}
    hooks = sdk.hooks
    installed = []
    counts = {}

    def close_download(thread):
        watch = downloads.pop(thread, None)
        return watch.close() if watch is not None else []

    def observe(path, entering):
        def action(obj, _args, result, func):
            try:
                if path not in installed:
                    return
                thread = threading.get_ident()
                stack = stacks.setdefault(thread, [])
                if entering:
                    if len(stack) >= 48:
                        close_download(thread)
                        stack.clear()
                        emit(gap=True, path=path)
                    stack.append(path)
                elif not stack or stack.pop() != path:
                    close_download(thread)
                    stacks.pop(thread, None)
                    emit(gap=True, path=path)
                    return
                elif not stack:
                    stacks.pop(thread, None)
                key = (path, entering)
                counts[key] = count = counts.get(key, 0) + 1
                checks = None
                if path == _DOWNLOAD and not entering and path not in stack:
                    checks = close_download(thread)
                if count > 10:
                    return
                desc = sp_read(lambda: func.func) or sp_read(lambda: func._func)
                data = dict(path=path, enter=entering, order=count, depth=len(stack),
                            receiver=sp_read(lambda: sp_label(obj.Class.Name)))
                if entering:
                    data["outer"] = stack[:-1][-12:]
                    if count == 1:
                        data["signature"] = sp_read(lambda: sp_params(desc))
                elif type(result) is bool:
                    data["boolean"] = result
                if path == _DOWNLOAD:
                    if entering and path not in stack[:-1]:
                        data["context"] = sp_download_context(obj)
                        watch = downloads[thread] = _DownloadWatch(sdk, obj, thread)
                        data["monitored"] = watch.paths
                    elif checks is not None:
                        data["checks"] = checks
                if path == _SPARK_IMPL + ":GetDownloadPatcherFileName" and not entering:
                    data["has_name"] = type(result) is str and bool(result)
                if path == _CONTROLLER + ":OnDownloadedPatcherFile" and entering:
                    data["success"] = sp_read(lambda: _args.bWasSuccessful is True)
                if path.startswith(_PRESS + ":"):
                    data["startup"] = sp_read(lambda: sp_label(obj.CurrentStartupStep.name))
                    if entering and count == 1 and path.endswith(":DownloadPatcherFiles"):
                        data["has_owner"] = sp_read(lambda: obj.LocalPlayerOwner is not None)
                if path.startswith(_PATCHER + ":"):
                    data["files"] = sp_read(lambda: len(obj.Files))
                emit(**data)
            except Exception:
                pass
        return action

    for kind, methods in _PRESS_ROUTES.items():
        for method in methods:
            path = kind + ":" + method
            tag = "bl2_startup_" + kind.partition(".")[2] + "_" + method
            for entering, key in ((False, "POST_UNCONDITIONAL"), (True, "PRE")):
                phase = sp_read(lambda: getattr(hooks.Type, key))
                if phase is None:
                    break
                sp_read(lambda: hooks.add_hook(path, phase, tag, observe(path, entering)))
                if sp_read(lambda: hooks.has_hook(path, phase, tag)) is not True:
                    break
            else:
                installed.append(path)
    emit(installed=installed)


def sp_matches(fn):
    """Only the observed native, void, four-input declaration is eligible."""
    desc = fn.func
    if str(desc._path_name()) != "GearboxFramework.SparkInterfaceImpl:StartSparkInitialization":
        return False
    params = [p for p in desc._properties() if int(p.PropertyFlags) & 128]
    return ([str(p.Name) for p in params] == ["ControllerId", *SPARK_DELEGATES]
            and sp_params(desc) == [("ByteProperty", 0), *[("DelegateProperty", 0)] * 3]
            and [sp_params(p.Signature) for p in params[1:]] ==
            [[("ByteProperty", 0)], [], [("ObjectProperty", 0)]])


_SP_STEP_NAMES = ("CheckForTMS", "TMS", "HttpInit", "Init", "CompleteInitialization",
                  "AuthenticateAccount", "VerifyAuthentication", "StartProcess", "Initialization",
                  "WaitForTMS", "WaitForLogin", "WaitForConnection", "Waiting", "Idle", "None",
                  "Login", "PlatformLogin", "GetPlatformTicket", "Disabled", "Complete")


def sp_step_name(value):
    """Map the native step to a fixed vocabulary. Never record arbitrary text."""
    if type(value) is not str:
        return None
    key = value.strip().replace(" ", "").replace("_", "").lower()
    exact = next((name for name in _SP_STEP_NAMES if name.lower() == key), None)
    if exact:
        return exact
    for label in ("TMS", "TitleFile", "Config", "HttpInit", "Authentication", "Platform",
                  "Initialize", "Connection", "Agreements", "Verification", "Entitlements",
                  "WaitFor", "Download", "Patcher", "Network", "Offline", "Login", "Starting"):
        if label.lower() in key:
            return "contains_" + label
    return "other"


def sp_health(spark):
    """Only call known read methods, after checking their complete parameter lists."""
    process = sp_read(lambda: spark.SparkInitialization)
    signatures, values = {}, {}
    for obj, key, kind in ((process, "IsInitialized", "BoolProperty"),
                           (process, "IsInitializing", "BoolProperty"),
                           (process, "IsDisabled", "BoolProperty"),
                           (process, "GetStepName", "StrProperty"),
                           (process, "GetStateName", "NameProperty"),
                           (spark, "IsTmsComplete", "BoolProperty"),
                           (spark, "GetLoginStatus", "ByteProperty")):
        fn = sp_read(lambda: getattr(obj, key))
        desc = sp_read(lambda: fn.func)
        if desc is None or sp_read(lambda: str(desc.Name)) != key:
            continue
        signature = sp_read(lambda: sp_params(desc))
        signatures[key] = signature
        args = ()
        if key == "GetLoginStatus" and signature and len(signature) == 2:
            params = [p for p in desc._properties() if int(p.PropertyFlags) & 128]
            if signature[0] != ("ByteProperty", 0) or str(params[0].Name) != "ControllerId":
                continue
            args = (0,)
        if not signature or signature[len(args):] not in ([(kind, 1024)], [(kind, 1280)]):
            continue
        result = sp_read(lambda: fn(*args))
        if kind == "BoolProperty" and type(result) is bool:
            values[key] = result
        elif kind == "NameProperty" and result is not None:
            values[key] = sp_label(result)
        elif kind == "ByteProperty":
            values[key] = sp_read(lambda: sp_label(result.name))
        elif kind == "StrProperty":
            values[key] = sp_step_name(result)
    step = sp_read(lambda: process.CurrentStep)
    if type(step) is int and -1 <= step <= 255:
        values["CurrentStep"] = step
    waiting = sp_read(lambda: process.Waiting)
    if type(waiting) is bool:
        values["Waiting"] = waiting
    values["listeners"] = sp_read(lambda: len(process.SparkInitializedDelegates))
    if values["listeners"] in range(1, 7):
        values["receivers"] = sp_read(lambda: [sp_bound_name(v) for v in process.SparkInitializedDelegates])
    values["step"] = sp_read(lambda: sp_label(process.FailureStep.name))
    return dict(values=values, signatures=signatures)


def sp_complete(health):
    values = (health or {}).get("values", {})
    return (values.get("IsInitialized") is True and values.get("IsInitializing") is False
            and values.get("IsDisabled") is False
            and values.get("GetLoginStatus") == "LS_LoggedIn" and values.get("IsTmsComplete") is True)


def sp_progress(spark):
    """Public state flags and enum labels only. No account data, URLs or response text."""
    process = sp_read(lambda: spark.SparkInitialization)
    if process is None:
        return {}
    seen = {}
    for label, obj in (("process", process), ("service", spark)):
        names, states = [], {}
        for key in sorted(dir(obj)):
            if not sp_label(key) or key.startswith("_"):
                continue
            lower = key.lower()
            if (not any(k in lower for k in ("init", "status", "state", "complete", "result", "online",
                                             "connected", "failure", "failed", "success", "ready", "signin", "tick",
                                             "tms", "title", "task", "step", "pending", "wait", "timeout", "update",
                                             "advance", "process", "execute", "start", "timer", "run"))
                    or any(k in lower for k in ("token", "password", "auth", "user", "message", "code", "url",
                                                "ticket"))):
                continue
            names.append(key)
            if not (key.startswith("b") or lower.endswith(("state", "status", "result"))):
                continue
            value = sp_read(lambda: getattr(obj, key))
            if type(value) is bool:
                states[key] = value
            elif isinstance(value, int) and type(value) is not int:
                enum_name = sp_read(lambda: sp_label(value.name))
                if enum_name:
                    states[key] = enum_name
        seen[label] = dict(fields=names[:72], states=states)
    return seen


def sp_structure(sdk, spark):
    """Public declaration names and state types only, never inspect network payloads."""
    process = sp_read(lambda: spark.SparkInitialization)
    patcher = sp_read(lambda: next(obj for obj in sdk.find_all("Engine.IniLocPatcher")
                                    if not str(obj.Name).startswith("Default__")))
    result = {}
    if patcher is not None:
        result["title"] = dict(files=sp_read(lambda: len(patcher.Files)),
                               provider=sp_read(lambda: sp_label(patcher.TitleFileInterface.Class.Name)),
                               live=sp_read(lambda: sum(1 for obj in sdk.find_all("Engine.IniLocPatcher")
                                                        if not str(obj.Name).startswith("Default__"))))
        flags = {}
        for key in dir(patcher):
            if not sp_label(key) or not key.lower().endswith(("delegates", "callbacks")):
                continue
            flags[key] = sp_read(lambda: len(getattr(patcher, key)))
        result["title"]["listeners"] = flags
    for role, obj in (("process", process), ("patcher", patcher)):
        if obj is None:
            continue
        fields, methods, switches = [], {}, {}
        for key in sorted(dir(obj)):
            if not sp_label(key) or key.startswith("_") or key.startswith(("E", "Default", "VfTable")):
                continue
            lower = key.lower()
            if any(k in lower for k in ("secret", "token", "password", "key", "ticket", "url", "auth",
                                        "user", "message", "account", "response", "session", "request")):
                continue
            if not any(k in lower for k in ("process", "ini", "step", "tick", "run", "start", "controller",
                                             "world", "wait", "active", "thread", "stop", "task", "time",
                                             "downlo", "patch", "file", "finish", "complete", "delegate", "tms",
                                             "enable", "disable", "connect", "player", "service", "update")):
                continue
            fields.append(key)
            value = sp_read(lambda: getattr(obj, key))
            if type(value) is bool:
                switches[key] = value
            elif callable(value):
                methods[key] = sp_read(lambda: sp_params(value.func))
        result[role] = dict(fields=fields[:90], methods=methods, switches=switches)
    return result


def sp_title_trace(sdk, emit):
    """Observe title-file setup, without recording file names, URLs or content."""
    hooks = sdk.hooks
    expected_file = [None]
    counters = {}
    installed = []
    def observe(method, phase):
        def action(caller, args, ret, func):
            try:
                counters[method, phase] = index = counters.get((method, phase), 0) + 1
                if index > 8:
                    return
                fn = sp_read(lambda: func.func) or sp_read(lambda: func._func)
                shape = sp_read(lambda: sp_params(fn))
                row = dict(method=method, phase=phase, ordinal=index,
                           files=sp_read(lambda: len(caller.Files)), signature=shape if index == 1 else None)
                if phase == "post" and method == "GetDownloadPatcherFileName":
                    if type(ret) is str and 0 < len(ret) <= 256:
                        expected_file[0] = ret
                        row["has_name"] = True
                if method in ("AddFileToDownload", "DownloadFiles", "ReadTitleFile",
                              "OnReadFileComplete", "OnReadTitleFileComplete") and phase == "pre":
                    for prop in fn._properties():
                        if int(prop.PropertyFlags) & 0x480 != 128:
                            continue
                        key = str(prop.Name)
                        if str(prop.Class.Name) == "StrProperty" and expected_file[0]:
                            row["matches_native"] = getattr(args, key) == expected_file[0]
                        if str(prop.Class.Name) == "ByteProperty":
                            row["primary"] = int(getattr(args, key)) == 0
                        if str(prop.Class.Name) == "BoolProperty":
                            row["flag"] = getattr(args, key) is True
                if phase == "post" and type(ret) is bool:
                    row["boolean"] = ret
                emit(**row)
            except Exception:
                pass
        return action
    for path, methods in (("Engine.IniLocPatcher", ("Init", "AddFileToDownload", "DownloadFiles",
                                                   "OnReadTitleFileComplete", "OnReadFileComplete")),
                          ("GearboxFramework.SparkInterfaceImpl", ("GetDownloadPatcherFileName", "SetTmsComplete")),
                          ("OnlineSubsystemSteamworks.OnlineSubsystemSteamworks", ("ReadTitleFile",))):
        for method in methods:
            target = path + ":" + method
            for phase in ("pre", "post"):
                kind = sp_read(lambda: getattr(hooks.Type, phase.upper()))
                if kind is None:
                    continue
                name = "bl2_title_" + method + "_" + phase
                sp_read(lambda: hooks.add_hook(target, kind, name, observe(method, phase)))
                if sp_read(lambda: hooks.has_hook(target, kind, name)) is True:
                    installed.append(method + "_" + phase)
    emit(installed=installed)


def sp_timeline(sdk, emit, get_spark):
    """Same passive PRE/POST observer in the client and the dedicated server."""
    hooks = sdk.hooks
    counts = {}
    first = [None]
    installed = []
    prefix = "GearboxFramework.SparkInitializationProcess:"
    def observe(method, phase):
        def action(caller, args, ret, func):
            try:
                # Count repeated calls individually and bound the whole trace.
                idx = counts.get((method, phase), 0) + 1
                counts[method, phase] = idx
                if idx > 8 and idx not in (16, 32, 64, 128, 256, 512, 1024):
                    return
                stamp = _sp_clock.monotonic()
                if first[0] is None:
                    first[0] = stamp
                desc = sp_read(lambda: func.func) or sp_read(lambda: func._func)
                shape = sp_read(lambda: sp_params(desc))
                described = sp_read(lambda: str(desc._path_name()) == prefix + method)
                active = sp_read(lambda: get_spark().SparkInitialization)
                current = sp_read(lambda: caller.CurrentStep)
                waiting = sp_read(lambda: caller.Waiting)
                definition = sp_read(lambda: caller.StepConfiguration)
                count = sp_read(lambda: len(definition))
                info = dict(method=method, phase=phase, ordinal=idx,
                            ms=round((stamp - first[0]) * 1000), signature=shape if idx == 1 else None,
                            expected=described, same=(caller == active) if active is not None else None,
                            current=current if type(current) is int and -1 <= current <= 255 else None,
                            waiting=waiting if type(waiting) is bool else None,
                            entries=count if type(count) is int and count <= 255 else None)
                if method == "InitWithController" and phase == "pre" and described and shape == [
                        ("ByteProperty", 0), ("BoolProperty", 0), ("DelegateProperty", 0)]:
                    props = [p for p in desc._properties() if int(p.PropertyFlags) & 128]
                    flag = sp_label(props[1].Name)
                    value = sp_read(lambda: getattr(args, flag))
                    info.update(option=flag, enabled=value if type(value) is bool else None)
                if phase == "post":
                    info["boolean"] = ret if type(ret) is bool else None
                    info["byte"] = int(ret) if isinstance(ret, int) and type(ret) is not bool and 0 <= ret <= 255 else None
                emit(**info)
            except Exception:
                pass
        return action
    for method in ("InitWithController", "StartProcess", "PerformStep", "CheckForTMS", "HttpInit",
                   "CompleteInitialization", "TriggerSparkInitializedDelegates"):
        for phase in ("pre", "post"):
            kind = sp_read(lambda: getattr(hooks.Type, phase.upper()))
            if kind is None:
                continue
            name, path = "bl2_path_" + method + "_" + phase, prefix + method
            sp_read(lambda: hooks.add_hook(path, kind, name, observe(method, phase)))
            if sp_read(lambda: hooks.has_hook(path, kind, name)) is True:
                installed.append(method + "_" + phase)
    emit(installed=installed)


class TitleRead:
    """Request only the game's own title file. Do not apply data or mark it complete."""
    def __init__(self, log):
        self.log = log
        self.since = None
        self.previous = None
        self.file = None

    def poll(self, spark, provider):
        base = "OnlineSubsystemSteamworks.OnlineSubsystemSteamworks:"
        for owner, method, prefix, signature in (
                (spark, "GetDownloadPatcherFileName", "GearboxFramework.SparkInterfaceImpl:",
                 [("StrProperty", 1280)]),
                (provider, "GetTitleFileState", base, [("StrProperty", 0), ("ByteProperty", 1280)]),
                (provider, "ReadTitleFile", base,
                 [("ByteProperty", 0), ("StrProperty", 0), ("BoolProperty", 1280)])):
            desc = sp_read(lambda: getattr(owner, method).func)
            if sp_read(lambda: str(desc._path_name()) == prefix + method and sp_params(desc) == signature) is not True:
                self.log(action="sp_title_unknown", method=method)
                return "unverified_title_api"
        if self.since is None:
            self.since = _sp_clock.monotonic()
            self.file = spark.GetDownloadPatcherFileName()
            if (type(self.file) is not str or not _sp_re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,126}", self.file)
                    or ".." in self.file):
                return "invalid_title"
        state = provider.GetTitleFileState(self.file)
        name = sp_read(lambda: sp_label(state.name))
        done = spark.IsTmsComplete()
        if (name, done) != self.previous:
            self.log(action="sp_title_state", state=name, tms=done if type(done) is bool else None)
            self.previous = name, done
        if done is True:
            return "ready"
        if not hasattr(self, "requested"):
            self.requested = True
            if name in ("OERS_NotStarted", "OERS_Failed"):
                accepted = provider.ReadTitleFile(0, self.file)
                self.log(action="sp_title_request", accepted=accepted if type(accepted) is bool else None)
                if accepted is not True:
                    return "title_not_accepted"
            elif name not in ("OERS_InProgress", "OERS_Done"):
                return "unknown_title_state"
        return "title_timeout" if _sp_clock.monotonic() - self.since > 35 else "waiting"


class StartupFiles:
    """Run only the stock download step on a transient, unopened title screen.

    The game owns TMS and all content handling. Never open a movie, supply
    a local player, enter the UI session flow or call a completion callback.
    """
    def __init__(self, sdk, log):
        self.sdk, self.log = sdk, log
        self.movie = self.service = self.since = None
        self.called = self.notified = self.completed = self.stopped = False
        self.reads = 0

    @staticmethod
    def matches(owner, kind, key, shape):
        fn = getattr(owner, key).func
        return str(fn._path_name()) == kind + ":" + key and sp_params(fn) == shape

    def attach(self):
        hooks = self.sdk.hooks
        block = hooks.Block

        def watch(key):
            def callback(obj, _args, _ret, _fn):
                if not self.called:
                    return
                if key == "SetTmsComplete":
                    if obj == self.service:
                        self.notified = True
                    return
                if obj != self.movie:
                    return
                if key == "PatcherDownloadProcessComplete":
                    self.completed = True
                    return
                # Only this unopened movie's UI navigation is out of scope.
                # Allow the game's download, result handling and TMS notification.
                self.stopped = True
                return block
            return callback

        for owner, method, phase in (
                (_PRESS, "GotoNextStartupStep", hooks.Type.PRE),
                (_PRESS, "CreateSession", hooks.Type.PRE),
                (_PRESS, "PatcherDownloadProcessComplete", hooks.Type.POST),
                (_SPARK_IMPL, "SetTmsComplete", hooks.Type.POST)):
            path, label = owner + ":" + method, "bl2_startup_files_" + method
            hooks.add_hook(path, phase, label, watch(method))
            if hooks.has_hook(path, phase, label) is not True:
                return False
        return True

    def poll(self, spark, engine):
        if self.since is None:
            self.since = _sp_clock.monotonic()
            self.service = spark
            self.log(action="sp_patch", phase="preflight")
            if (not self.matches(spark, _SPARK_IMPL, "IsTmsComplete", [("BoolProperty", 1280)])
                    or not self.matches(spark, _SPARK_IMPL, "SetTmsComplete", [])
                    or spark.IsTmsComplete() is not False):
                return "unexpected_tms"
            if any(not str(obj.Name).startswith("Default__") for obj in self.sdk.find_all(_PRESS, exact=False)):
                return "title_screen_busy"
            cls = self.sdk.find_class(_PRESS)
            default = cls.ClassDefaultObject
            self.log(action="sp_patch", phase="declarations")
            if (not self.matches(default, _PRESS, "DownloadPatcherFiles", [])
                    or not self.matches(default, _PRESS, "PatcherDownloadProcessComplete", [])
                    or not self.matches(default, _PRESS, "GotoNextStartupStep", [])
                    or int(default.DownloadPatcherFiles.func.FunctionFlags) & 0x2000):
                return "unverified_startup_api"
            # Use a live UObject as Outer, as for the other temporary
            # objects in this lab. Do not construct with a null Outer.
            if engine is None or engine.SparkInterface != spark or len(engine.GamePlayers):
                return "startup_context_lost"
            self.log(action="sp_patch", phase="construct")
            self.movie = self.sdk.construct_object(cls, engine)
            self.log(action="sp_patch", phase="guards")
            if (self.movie is None or self.movie == default or self.movie.Class != cls
                    or not self.matches(self.movie, _PRESS, "DownloadPatcherFiles", [])
                    or not self.attach()):
                return "startup_guard_unavailable"
            self.called = True
            self.log(action="sp_patch", phase="request")
            self.movie.DownloadPatcherFiles()
        if not self.called or self.service != spark:
            return "startup_context_lost"
        done = spark.IsTmsComplete()
        self.reads = self.reads + 1 if done is True and self.notified and self.completed else 0
        self.log(action="sp_patch", phase="poll", tms=done if type(done) is bool else None,
                 notified=self.notified, callback=self.completed, ui_stopped=self.stopped, reads=self.reads)
        if self.completed and self.stopped and not self.notified and done is False:
            return "finished_without_tms"
        if _sp_clock.monotonic() - self.since > 15:
            return "startup_timeout"
        return "ready" if self.reads >= 2 else "waiting"


class ControllerFiles:
    """Run the controller's original request in MenuMap, without a Player or a Pawn."""
    def __init__(self, sdk, log, world):
        self.sdk, self.log, self.world = sdk, log, world
        self.since = self.pc = self.service = None
        self.notified = self.completed = self.failed = self.named = False
        self.reads = 0
        self.listener = None
        self.requested = False
        self.request_at = None

    def bind_menu(self, spark, engine):
        """Bind the game's own completion handler on an unopened movie only."""
        key = "AddDownloadPatcherFilesCompleteDelegate"
        matches = StartupFiles.matches
        if (not matches(self.pc, _CONTROLLER, key, [("DelegateProperty", 0)])
                or any(not str(obj.Name).startswith("Default__") for obj in self.sdk.find_all(_PRESS, exact=False))):
            return False
        register = getattr(self.pc, key)
        prop, = [v for v in register.func._properties() if int(v.PropertyFlags) & 128]
        if sp_params(prop.Signature) != []:
            return False
        cls = self.sdk.find_class(_PRESS)
        listener = StartupFiles(self.sdk, self.log)
        listener.service = spark
        listener.movie = self.sdk.construct_object(cls, engine)
        if (listener.movie is None or listener.movie == cls.ClassDefaultObject or listener.movie.Class != cls
                or not matches(listener.movie, _PRESS, "PatcherDownloadProcessComplete", [])
                or not matches(listener.movie, _PRESS, "GotoNextStartupStep", []) or not listener.attach()):
            return False
        self.listener = listener
        listener.called = True
        register(listener.movie.PatcherDownloadProcessComplete)
        return True

    def attach(self):
        hooks = self.sdk.hooks

        def watch(key):
            def observed(obj, args, _ret, _fn):
                if key == "SetTmsComplete" and obj == self.service:
                    self.notified = True
                if key == "GetDownloadPatcherFileName" and obj == self.service:
                    self.named = True
                if obj == self.pc:
                    if key == "OnDownloadedPatcherFile":
                        self.failed |= sp_read(lambda: args.bWasSuccessful) is not True
                    if key in ("DownloadPatcherFilesComplete", "OnDownloadPatcherFilesComplete"):
                        self.completed = True
            return observed

        for kind, key in ((_SPARK_IMPL, "GetDownloadPatcherFileName"), (_SPARK_IMPL, "SetTmsComplete"),
                          (_CONTROLLER, "OnDownloadedPatcherFile"), (_CONTROLLER, "DownloadPatcherFilesComplete"),
                          (_CONTROLLER, "OnDownloadPatcherFilesComplete")):
            path, label = kind + ":" + key, "bl2_controller_files_" + key
            hooks.add_hook(path, hooks.Type.POST, label, watch(key))
            if hooks.has_hook(path, hooks.Type.POST, label) is not True:
                return False
        return True

    def empty(self, engine):
        roster = self.world.GRI.PRIArray
        return ((not len(roster) or len(roster) == 1 and roster[0] == self.pc.PlayerReplicationInfo)
                and len(engine.GamePlayers) == 0 and self.world.Game.NumPlayers == 0
                and len(self.world.Game.OnlineSub.Sessions) == 0 and self.pc.WorldInfo == self.world
                and self.pc.Player is None and self.pc.Pawn is None and self.pc.bDeleteMe is False)

    def poll(self, spark, engine):
        world = self.world
        if (str(world._path_name()).split(".")[0].lower() != "menumap" or int(world.NetMode) != 1
                or world.Game.NumPlayers or len(engine.GamePlayers) or world.Game.MaxPlayers != 1
                or len(world.Game.OnlineSub.Sessions)):
            return "controller_context_lost"
        if self.since is None:
            self.since = _sp_clock.monotonic()
            self.service = spark
            shape = [("ClassProperty", 0), ("ObjectProperty", 16), ("NameProperty", 16), ("StructProperty", 16),
                     ("StructProperty", 16), ("ObjectProperty", 16), ("BoolProperty", 16), ("ObjectProperty", 1280)]
            cls = self.sdk.find_class(_CONTROLLER)
            matches = StartupFiles.matches
            if (not matches(world.Game, "Engine.Actor", "Spawn", shape)
                    or not matches(spark, _SPARK_IMPL, "IsTmsComplete", [("BoolProperty", 1280)])
                    or not matches(cls.ClassDefaultObject, _CONTROLLER, "DownloadPatcherFiles", [])
                    or spark.IsTmsComplete() is not False):
                return "unverified_controller_api"
            if (len(world.GRI.PRIArray) or any(not str(obj.Name).startswith("Default__")
                                              for obj in self.sdk.find_all(_CONTROLLER, exact=False))):
                return "controller_busy"
            self.log(action="sp_control", phase="spawn")
            self.pc = world.Game.Spawn(cls)
            if self.pc is None or self.pc.Class != cls or not self.empty(engine):
                return "controller_unavailable"
            if not matches(self.pc, _CONTROLLER, "DownloadPatcherFiles", []) or not self.attach():
                return "controller_hooks_unavailable"
        if self.service != spark or self.pc is None or not self.empty(engine):
            return "controller_context_lost"
        if not self.requested:
            elapsed = _sp_clock.monotonic() - self.since
            if elapsed > 15:
                return "controller_timeout"
            if _sp_os.environ.get("BL2_MENU_LISTENER") == "1":
                if elapsed < 4:
                    return "waiting"
                if not self.bind_menu(spark, engine) or not self.empty(engine):
                    return "controller_listener_unavailable"
            self.requested = True
            self.log(action="sp_control", phase="request", local=len(engine.GamePlayers),
                     players=world.Game.NumPlayers, roster=len(world.GRI.PRIArray), elapsed_ms=round(elapsed * 1000),
                     subsystem=sp_read(lambda: self.pc.OnlineSub is not None),
                     player_interface=sp_read(lambda: self.pc.PlayerInterface is not None))
            self.request_at = _sp_clock.monotonic()
            self.pc.DownloadPatcherFiles()
        if self.service != spark or not self.empty(engine):
            return "controller_context_lost"
        done = spark.IsTmsComplete()
        self.reads = self.reads + 1 if self.notified and self.named and self.completed and done is True else 0
        self.log(action="sp_control", phase="poll", tms=done if type(done) is bool else None, named=self.named,
                 notified=self.notified, callback=self.completed, failed=self.failed, reads=self.reads,
                 menu_callback=self.listener.completed if self.listener else None,
                 ui_stopped=self.listener.stopped if self.listener else None)
        if self.failed or self.completed and not self.notified and done is False:
            return "controller_no_result"
        # Spawning and optional menu setup have their own budget. A late
        # request must still get the full response window.
        if _sp_clock.monotonic() - self.request_at > 15:
            return "controller_timeout"
        return "ready" if self.reads >= 2 else "waiting"


class SparkTrial:
    """One native request with no UI subscribers. Never set game or auth state."""

    def __init__(self, sdk, log, *, capacity=1, local_trial=None):
        if type(capacity) is not int or capacity not in (1, 4):
            raise ValueError("Invalid Spark trial capacity")
        self.capacity = capacity
        self.local_trial = local_trial
        self.sdk, self.log = sdk, log
        self.phase = "waiting"
        self.outcome = None
        self.since = None
        self.previous = None
        self.streak = 0
        self.sent = False
        self.details = None
        self.health = None
        self.completed_reads = 0
        self.decision = None
        self.events = {}
        self.event_rows = 0
        self.title = None
        self.startup = None

    def finish(self, reason):
        self.phase = reason
        self.log(action="sp_finish", phase=reason, sent=self.sent, streak=self.streak,
                 completed_reads=self.completed_reads, outcome=self.outcome)

    def private_probe_allowed(self, engine):
        # No local activation flag alone can authorize session creation.
        if (self.local_trial is not None or not self.sent or self.phase != "initialized" or self.completed_reads < 2
                or self.outcome is not None and not self.outcome.lower().endswith("_success")):
            return False
        spark = engine.SparkInterface
        return (len(engine.GamePlayers) == 0 and spark.IsShiftEnabled() is True
                and spark.IsSparkEnabled() is True and sp_complete(sp_health(spark)))

    def listen(self, spark):
        fn = spark.OnSparkInitialized.func
        path = str(fn._path_name())
        if (path != "GearboxFramework.SparkInterfaceImpl:OnSparkInitialized"
                or sp_params(fn) != [("ByteProperty", 0)]):
            return False
        prop, = [p for p in fn._properties() if int(p.PropertyFlags) & 128]
        key = str(prop.Name)
        def result(caller, args, _ret, _func):
            if caller != spark or self.phase not in ("pending", "initialized") or not self.sent:
                return
            value = sp_read(lambda: getattr(args, key))
            name = sp_read(lambda: sp_label(value.name))
            code = sp_read(lambda: int(value))
            self.outcome = name or "unknown"
            self.log(action="sp_callback", outcome=name,
                     code=code if type(code) is int and 0 <= code <= 255 else None)
        hooks = self.sdk.hooks
        hooks.add_hook(path, hooks.Type.POST, "bl2_spark_observer", result)
        # Observe step results only. Never invoke a step, signal completion or
        # capture arguments from network requests.
        def watch(key):
            def observe(_obj, _args, ret, _fn):
                if not self.sent or self.phase != "pending":
                    return
                label = sp_read(lambda: sp_label(ret.name))
                code = int(ret) if isinstance(ret, int) and 0 <= ret <= 255 else None
                if self.events.get(key) != (label, code) and self.event_rows < 20:
                    self.event_rows += 1
                    self.events[key] = label, code
                    self.log(action="sp_step", method=key, result=label, code=code)
            return observe
        for step in ("CheckForTMS", "HttpInit", "CompleteInitialization", "TriggerSparkInitializedDelegates",
                     "PerformStep", "StartProcess"):
            name = "GearboxFramework.SparkInitializationProcess:" + step
            sp_read(lambda: hooks.add_hook(name, hooks.Type.POST, "bl2_spark_" + step, watch(step)))
        def timeline(**details):
            if self.decision is not None and "method" in details:
                sp_read(lambda: self.decision.observe(details["method"], details["phase"], details.get("boolean")))
            self.log(action="sp_timing", **details)
        sp_timeline(self.sdk, timeline, lambda: spark)
        return hooks.has_hook(path, hooks.Type.POST, "bl2_spark_observer") is True

    def decision_context(self, world, engine):
        if (self.capacity != 4 or self.local_trial is not None or _sp_os.environ.get("BL2_SPARK_PROBE") != "1"
                or _sp_os.environ.get("BL2_SERVICE_INSPECT") or _sp_os.environ.get("BL2_LOCAL_USER")
                or str(world._path_name()).split(".")[0].lower() != "caverns_p" or int(world.NetMode) != 1
                or world.Game.MaxPlayers != 4 or world.Game.NumPlayers or len(world.GRI.PRIArray)
                or len(world.Game.OnlineSub.Sessions) or len(engine.GamePlayers)
                or engine.GameViewport is not None or engine.Client is not None):
            return False
        info = _sp_local_context(self.sdk, engine)
        return info["players"] == info["viewports"] == info["controllers"] == 0

    def decision_sample(self, engine, stage):
        spark = engine.SparkInterface
        self.log(action="sp_no_view", stage=stage, client=engine.Client is not None,
                 viewport=engine.GameViewport is not None, local=len(engine.GamePlayers),
                 signed=ServerLogin.account(spark, "IsGearboxAccountSignedIn"),
                 authenticated=ServerLogin.account(spark, "IsGearboxAccountAuthenticated"),
                 tms=sp_read(lambda: spark.IsTmsComplete() is True))

    def tick(self, world, engine, *, approved, free):
        if self.phase not in ("waiting", "pending"):
            return
        local = self.local_trial
        tracing = _sp_os.environ.get("BL2_TRACE_DECISION") == "1"
        if tracing and sp_read(lambda: self.decision_context(world, engine)) is not True:
            return self.finish("viewport_or_context_changed")
        if not (approved is True and free is True and int(world.NetMode) == 1
                and len(engine.GamePlayers) == int(local is not None) and int(world.Game.NumPlayers) == 0
                and (local is None or (self.capacity == 4 and local.spark_test is self and not local.done
                     and local.user == engine.GamePlayers[0] and local.user.Actor is None
                     and local.user.ControllerId == 0 and local.empty(world, engine)))
                and int(world.Game.MaxPlayers) == self.capacity):
            if self.phase == "pending" or self.startup is not None:
                self.finish("context_changed")
            return
        spark = engine.SparkInterface
        enabled = sp_read(lambda: spark.IsSparkEnabled())
        shift = sp_read(lambda: spark.IsShiftEnabled())
        initialized = sp_read(lambda: spark.SparkInitialization is not None)
        if self.phase == "waiting" and _sp_os.environ.get("BL2_SPARK_FILES") == "1":
            if (enabled is not False or initialized is not False or shift is not True
                    or _sp_os.environ.get("BL2_SPARK_TITLE")
                    or _sp_os.environ.get("BL2_SPARK_PROBE") not in ("1", "menu")):
                self.finish("startup_unavailable")
                return
            controller = _sp_os.environ.get("BL2_SPARK_CONTROLLER") == "1"
            if controller and _sp_os.environ.get("BL2_SPARK_PROBE") != "menu":
                self.finish("controller_requires_menu")
                return
            if self.startup is None:
                self.startup = (ControllerFiles(self.sdk, self.log, world) if controller
                                else StartupFiles(self.sdk, self.log))
            result = self.startup.poll(spark, engine)
            if result == "waiting":
                return
            if controller:
                # The engine may attach a PRI to an unowned controller.
                # Never turn this measurement into login or map travel.
                self.finish("controller_tms" if result == "ready" else result)
                return
            if result != "ready":
                self.finish(result)
                return
        if (self.phase == "waiting" and _sp_os.environ.get("BL2_SPARK_TITLE") == "1"
                and enabled is False and initialized is False and shift is True):
            if self.title is None:
                self.title = TitleRead(self.log)
                sp_title_trace(self.sdk, lambda **kw: self.log(action="sp_file", **kw))
            result = self.title.poll(spark, world.Game.OnlineSub)
            if result == "waiting":
                return
            if result != "ready":
                self.finish(result)
                return
        state = (enabled, shift, initialized, self.outcome)
        if state != self.previous:
            self.previous = state
            self.log(action="sp_state", enabled=enabled, shift=shift, process_present=initialized, outcome=self.outcome)
        if self.phase == "pending":
            details = sp_read(lambda: sp_progress(spark))
            if details and details != self.details:
                self.details = details
                self.log(action="sp_progress", details=details)
            self.streak = self.streak + 1 if enabled is True and initialized is True and shift is True else 0
            health = sp_read(lambda: sp_health(spark))
            if health != self.health:
                self.health = health
                self.log(action="sp_health", health=health)
            self.completed_reads = self.completed_reads + 1 if self.streak and sp_complete(health) else 0
            if _sp_clock.monotonic() - self.since > 120:
                if tracing:
                    self.decision_sample(engine, "timeout")
                self.finish("timeout")
            elif self.outcome and not self.outcome.lower().endswith("_success"):
                self.finish("callback_observed")
            elif self.completed_reads >= 2:
                if tracing:
                    self.decision_sample(engine, "initialized")
                self.finish("initialized")
            return
        if shift is not True or initialized is not False or enabled is not False:
            self.finish("busy_or_unknown")
            return
        fn = spark.StartSparkInitialization
        if sp_read(lambda: sp_matches(fn)) is not True or sp_read(lambda: self.listen(spark)) is not True:
            self.finish("unverified_api")
            return
        decision = None
        if tracing:
            self.decision_sample(engine, "before")
            decision = SparkDecision(self.sdk, self.log)
            if not decision.ready:
                decision.close()
                # Optional observation only. The mandatory login, vacancy,
                # no-viewport, API and callback checks remain in force.
                decision = None
                self.log(action="sp_decision_unavailable")
            self.decision = decision
        self.phase, self.since, self.sent = "pending", _sp_clock.monotonic(), True
        try:
            self.log(action="sp_setup", patchers=sp_read(lambda: sum(
                1 for obj in self.sdk.find_all("Engine.IniLocPatcher") if not str(obj.Name).startswith("Default__"))))
            self.log(action="sp_request", primary=True, local=len(engine.GamePlayers), subscribers=0)
            # Slot zero has a native online login. The UI delegate parameters
            # are unbound. Do not remove any existing native service listeners.
            fn(0, None, None, None)
        except Exception as exc:
            self.finish("arguments_rejected" if isinstance(exc, (ValueError, TypeError)) else "sdk_error")
            return
        finally:
            self.decision = None
            if decision is not None:
                decision.close()
        if tracing:
            self.decision_sample(engine, "after")
        self.log(action="sp_return")
        self.log(action="sp_structure", **(sp_read(lambda: sp_structure(self.sdk, spark)) or {}))
