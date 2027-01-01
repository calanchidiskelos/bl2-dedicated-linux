"""Passive measurements of the original BL2 client. No travel or session requests."""
import json
from pathlib import Path
import time

BOOL = ("bIsLanMatch", "bIsDedicated", "bShouldAdvertise", "bAllowInvites", "bAllowJoinViaPresence",
        "bAllowJoinViaPresenceFriendsOnly", "bUsesPresence", "bAllowJoinInProgress",
        "bUsesStats", "bUsesArbitration", "bWasFromInvite", "bAntiCheatProtected")
SLOTS = ("NumPublicConnections", "NumPrivateConnections", "NumOpenPrivateConnections", "NumOpenPublicConnections")
METHODS = ("CreateOnlineGame", "OnCreateOnlineGameComplete", "StartOnlineGame", "OnStartOnlineGameComplete",
           "UpdateOnlineGame", "OnUpdateOnlineGameComplete", "EndOnlineGame", "DestroyOnlineGame",
           "OnDestroyOnlineGameComplete", "HostOnlineGame", "OnSparkInitialized", "SetNetworkMode",
           "SetNetworkOptions", "SetOnlineStatus", "StartSparkInitialization", "CreateLobby")
STATES = ("OGS_NoSession", "OGS_Pending", "OGS_Starting", "OGS_InProgress", "OGS_Ending", "OGS_Ended")


def read(fn):
    try:
        return fn()
    except Exception:
        return None


def state(obj):
    name = read(lambda: obj.name)
    if name in STATES:
        return STATES.index(name)
    return obj if type(obj) is int and 0 <= obj < len(STATES) else None


def flags(obj):
    out = {}
    for key in BOOL + SLOTS:
        value = read(lambda: getattr(obj, key))
        if (key in BOOL and type(value) is bool) or (key in SLOTS and type(value) is int and 0 <= value <= 255):
            out[key] = value
    return out


STEP_HOOKS = ("StartProcess", "PerformStep", "CheckForTMS", "HttpInit",
              "CompleteInitialization", "TriggerSparkInitializedDelegates")


def spark_info(obj):
    out = dict(instance=obj is not None, init=read(lambda: obj.SparkInitialization is not None))
    for k in ("IsSparkEnabled", "IsShiftEnabled", "IsTmsComplete"):
        result = read(lambda: getattr(obj, k)())
        if type(result) is bool:
            out[k] = result
    if "sp_health" in globals() and out["init"] is True:
        values = read(lambda: sp_health(obj)["values"]) or {}
        for key in ("IsInitializing", "IsInitialized", "IsDisabled", "IsTmsComplete", "Waiting"):
            if type(values.get(key)) is bool:
                out[key] = values[key]
        if type(values.get("CurrentStep")) is int and 0 <= values["CurrentStep"] <= 255:
            out["CurrentStep"] = values["CurrentStep"]
        login = values.get("GetLoginStatus")
        if login in ("LS_LoggedIn", "LS_NotLoggedIn", "LS_UsingLocalProfile"):
            out["spark_login"] = login == "LS_LoggedIn"
    return out


def spark_declaration(desc):
    """Only public SDK field declarations. Never read an argument or a default."""
    def label(value):
        value = str(value)
        if not (value.isascii() and value.isidentifier() and len(value) <= 64):
            return None
        return value

    fields = []
    for prop in desc._properties():
        bits = int(prop.PropertyFlags)
        if not bits & 128:
            continue
        if len(fields) >= 16:
            return None
        fields.append(dict(field=label(prop.Name), kind=label(prop.Class.Name),
                           optional=bool(bits & 16), output=bool(bits & 256), result=bool(bits & 1024)))
    return fields


def data(interface, sub, key):
    try:
        current = interface.GetGameSettings(key)
    except Exception:
        return dict(status="unavailable", flags={}, state=None, cached=None, sessions=None, match=None)
    mode = read(lambda: interface.CurrentMatchmakingType.name)
    if not (type(mode) is str and mode.startswith("SMT_") and mode.isascii() and mode.isidentifier() and len(mode) < 64):
        mode = None
    count = read(lambda: len(sub.Sessions))
    entry = read(lambda: sub.Sessions[0]) if count == 1 else None
    return dict(status="active" if current is not None else "absent", flags=flags(current), key=key,
                state=state(read(lambda: interface.CurrentGameState)), cached=state(read(lambda: current.GameState)),
                sessions=count, match=mode, linked=read(lambda: entry.GameSettings == current),
                named=read(lambda: str(entry.SessionName) == key),
                server_key=read(lambda: str(interface.ServerSessionName) == key),
                create_listeners=read(lambda: len(interface.CreateOnlineGameCompleteDelegates)),
                start_listeners=read(lambda: len(interface.StartOnlineGameCompleteDelegates)))


class LobbyProbe:
    def __init__(self, sdk, file):
        self.sdk, self.file = sdk, file
        self.start = time.monotonic()
        self.next = self.count = 0
        self.busy = False
        self.registered = set()
        self.scanned = set()
        self.last = None
        self.last_at = -10
        self.log(event="init")

    def log(self, **row):
        if self.count >= 1400:
            return
        row["t"] = round(time.monotonic() - self.start, 4)
        with self.file.open("a", encoding="ascii") as fp:
            fp.write(json.dumps(row, separators=(",", ":"), ensure_ascii=True) + "\n")
        self.count += 1

    def callback(self, method, phase):
        def observe(caller, args, result, function):
            # PRE observers never block or change a native function.
            try:
                if method == "StartSparkInitialization" and phase == "pre" and "sp_bindings" in globals():
                    self.log(event="native_binding", delegates=sp_bindings(args))
                options = {}
                for field in ("NewGameSettings", "UpdatedGameSettings", "GameSettings", "Settings"):
                    options = flags(read(lambda: getattr(args, field)))
                    if options:
                        break
                key = read(lambda: str(args.SessionName))
                ok = read(lambda: args.bWasSuccessful)
                if type(ok) is not bool and phase == "post":
                    ok = result
                self.log(event="call", method=method, phase=phase, flags=options,
                         key=key if key in ("Game", "GameSession") else None,
                         ok=ok if type(ok) is bool else None)
            except Exception:
                pass
        return observe

    def inspect(self, role, owner):
        if owner is None or role in self.scanned:
            return
        self.scanned.add(role)
        hooks = self.sdk.hooks
        names = []
        for method in METHODS:
            fn = read(lambda: getattr(owner, method))
            if not callable(fn):
                continue
            desc = read(lambda: fn._func) or read(lambda: fn.func) or fn
            path = read(lambda: str(desc._path_name()))
            if (not path or not path.endswith(":" + method) or path in self.registered
                    or not path.startswith(("Engine.", "IpDrv.", "OnlineSubsystemSteamworks.", "WillowGame.",
                                            "GearboxFramework."))):
                continue
            installed = 0
            for phase, kind in (("pre", hooks.Type.PRE), ("post", hooks.Type.POST)):
                read(lambda: hooks.add_hook(path, kind, "bl2_lobby_" + phase, self.callback(method, phase)))
                if read(lambda: hooks.has_hook(path, kind, "bl2_lobby_" + phase)) is True:
                    installed += 1
            if installed:
                self.registered.add(path)
            if installed == 2:
                names.append(method)
                if method == "StartSparkInitialization":
                    self.log(event="declaration", role=role, method=method, fields=read(lambda: spark_declaration(desc)))
        self.log(event="api", role=role, methods=names)

    def poll(self, obj, args, result, function):
        now = time.monotonic()
        if self.busy or now < self.next or self.count >= 1400:
            return
        self.busy = True
        self.next = now + .55
        try:
            self.capture(obj, now)
        except Exception:
            if "fault" not in self.scanned:
                self.scanned.add("fault")
                read(lambda: self.log(event="fault"))
        finally:
            self.busy = False

    def capture(self, obj, now):
        engine = self.sdk.find_object("WillowGame.WillowGameEngine", "Transient.WillowGameEngine_0")
        pc = read(lambda: engine.GamePlayers[0].Actor)
        world = read(lambda: pc.WorldInfo) or read(lambda: obj.WorldInfo)
        if world is None:
            return
        game = read(lambda: world.Game)
        sub = read(lambda: game.OnlineSub) or read(lambda: pc.OnlineSub) or read(lambda: engine.OnlineSubsystem)
        api = read(lambda: game.GameInterface) or read(lambda: sub.GameInterface)
        if api is None:
            return
        key = read(lambda: str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName))
        key = key if key in ("Game", "GameSession") else "Game"
        spark = read(lambda: engine.SparkInterface)
        self.inspect("interface", api)
        self.inspect("game", game)
        self.inspect("sub", sub)
        self.inspect("pc", pc)
        self.inspect("spark", spark)
        if "lobby" not in self.scanned:
            self.inspect("lobby", read(lambda: self.sdk.find_class("WillowGame.LobbyGFxMovie").ClassDefaultObject))
        info = data(api, sub, key)
        package = read(lambda: str(world._path_name()).split(".")[0].lower())
        label = {"menumap":"MenuMap", "interlude_p":"Interlude_P", "loader":"Loader",
                 "exampleentry":"ExampleEntry"}.get(package, "other")
        status = read(lambda: sub.PlayerInterface.GetLoginStatus(0).name)
        info.update(map=label, local=read(lambda: len(engine.GamePlayers)), net=read(lambda: int(world.NetMode)),
                    spark=spark_info(spark), signed_in=status == "LS_LoggedIn" if status else None,
                    players=read(lambda: int(game.NumPlayers)), started=read(lambda: int(game.StartGameState)))
        if info != self.last or now - self.last_at > 4:
            self.last, self.last_at = info, now
            self.log(event="sample", **info)

    def install_steps(self):
        """Attach before the first menu tick. No request or delegate is issued."""
        hooks = self.sdk.hooks
        last, installed = {}, []
        def observer(key):
            def post(_caller, _args, result, _fn):
                try:
                    code = int(result) if isinstance(result, int) and 0 <= result <= 255 else None
                    if key not in last or last[key] != code:
                        last[key] = code
                        self.log(event="call", method=key, phase="post", code=code,
                                 ok=result if type(result) is bool else None)
                except Exception:
                    pass
            return post
        for key in STEP_HOOKS:
            target = "GearboxFramework.SparkInitializationProcess:" + key
            name = "bl2_lobby_step_" + key
            read(lambda: hooks.add_hook(target, hooks.Type.POST, name, observer(key)))
            if read(lambda: hooks.has_hook(target, hooks.Type.POST, name)) is True:
                installed.append(key)
        self.log(event="api", role="spark_steps", methods=installed)

    def install(self):
        if "sp_press_trace" in globals():
            read(lambda: sp_press_trace(self.sdk, lambda **kw: self.log(event="sp_press", **kw)))
        if "sp_title_trace" in globals():
            read(lambda: sp_title_trace(self.sdk, lambda **kw: self.log(event="sp_title", **kw)))
        if "sp_timeline" in globals():
            def get_spark():
                return self.sdk.find_object("WillowGame.WillowGameEngine", "Transient.WillowGameEngine_0").SparkInterface
            read(lambda: sp_timeline(self.sdk, lambda **kw: self.log(event="sp_timing", **kw), get_spark))
        read(self.install_steps)
        for path in ("Engine.PlayerController:PlayerTick", "Engine.GameInfo:Timer",
                     "WillowGame.WillowGameInfo:Timer", "Engine.GameInfo:PostBeginPlay",
                     "WillowGame.WillowPlayerController:PlayerTick", "Engine.Actor:Timer"):
            read(lambda: self.sdk.hooks.add_hook(path, self.sdk.hooks.Type.POST, "bl2_lobby_probe", self.poll))


if Path(__file__).name == "__main__.py" or __name__ == "__main__":
    import unrealsdk
    monitor = LobbyProbe(unrealsdk, Path(__file__).absolute().with_name("lobby.jsonl"))
    monitor.install()
