"""Passive online session diagnostics, with a separate opt-in private request."""

import math
import os
import time
from pathlib import Path

if "LanSession" not in globals():
    from discovery import LanSession, lan_campaign_readback, maybe
    from join_flow import jf_empty, jf_matches


_PRIVATE_SETTINGS = dict(bIsLanMatch=False, bIsDedicated=True, bShouldAdvertise=False,
                         bUsesPresence=True,
                         bAllowInvites=True, bAllowJoinViaPresence=False, bAllowJoinInProgress=True,
                         NumPublicConnections=0, NumPrivateConnections=1)
_PRIVATE_OPEN = dict(NumOpenPublicConnections=0, NumOpenPrivateConnections=1)


def _private_flags(settings):
    observed = {}
    for key, expected in {**_PRIVATE_SETTINGS, **_PRIVATE_OPEN}.items():
        value = maybe(lambda: getattr(settings, key))
        if type(value) is type(expected) and (type(value) is bool or 0 <= value <= 255):
            observed[key] = value
    return observed


def _private_login(player):
    """Do not treat a local profile or an unrecognised integer as online login."""
    status = maybe(lambda: player.GetLoginStatus(0))
    name = status if type(status) is str else maybe(lambda: status.name)
    logged = maybe(lambda: player.IsLoggedIn(0))
    if name in ("LS_NotLoggedIn", "LS_UsingLocalProfile", "NotLoggedIn", "UsingLocalProfile"):
        return False
    if logged is False or (type(status) is int and status in (0, 1)):
        return False
    if name in ("LS_LoggedIn", "LoggedIn") or logged is True:
        return True
    return None


def _private_invites(game, player, extended):
    """Inspect method declarations only. Never invoke an invite method or log values."""
    allowed = ("LocalUserNum", "Friend", "Friends", "SessionName", "InviteText", "ReturnValue",
               "Text", "Message", "GameName", "InviteMessage", "Count", "StartingAt")
    methods = {}
    for role, obj in (("game", game), ("player", player), ("extended", extended)):
        for key in ("SendGameInviteToFriend", "SendGameInviteToFriends", "GetFriendsList", "ReadFriendsList",
                    "GetGameState", "GetGameSessionState", "GetGameSettings", "GetResolvedConnectString",
                    "StartOnlineGame", "OnCreateOnlineGameComplete"):
            method = maybe(lambda: getattr(obj, key))
            if not callable(method):
                continue
            fn = maybe(lambda: method._func) or maybe(lambda: method.func) or method
            params = maybe(lambda: [str(p.Name) for p in fn._properties() if int(p.PropertyFlags) & 128])
            methods[role + "." + key] = (None if params is None else
                                         [p if p in allowed else "other" for p in params[:10]])
    return methods


_ONLINE_STATES = {"OGS_NoSession": 0, "OGS_Pending": 1, "OGS_Starting": 2, "OGS_InProgress": 3,
                  "OGS_Ending": 4, "OGS_Ended": 5}


def _online_code(state):
    name = state if type(state) is str else maybe(lambda: state.name)
    return state if type(state) is int and 0 <= state <= 5 else _ONLINE_STATES.get(name)


def _session_indicators(interface, sub, key, current=None):
    kind = maybe(lambda: interface.CurrentMatchmakingType)
    name = maybe(lambda: kind.name)
    key_hint = maybe(lambda: str(interface.ServerSessionName))
    count = maybe(lambda: len(sub.Sessions))
    single = maybe(lambda: sub.Sessions[0]) if count == 1 else None
    return dict(match_type=name if type(name) is str and name.isidentifier() and name.isascii()
                and len(name) <= 64 and type(kind).__name__ == "ESteamMatchmakingType" else None,
                match_index=maybe(lambda: int(kind)) if isinstance(kind, int) and 0 <= kind <= 32 else None,
                name_match=key_hint == key if key_hint not in (None, "None", "") else None,
                name_hint=key_hint if key_hint in ("Game", "GameSession") else None,
                sessions=count, account=maybe(lambda: sub.bHasSteamworksAccount is True),
                named=maybe(lambda: str(single.SessionName) == key),
                linked=maybe(lambda: current is not None and single.GameSettings == current),
                named_state=_online_code(maybe(lambda: single.GameState)),
                linked_state=_online_code(maybe(lambda: single.GameSettings.GameState)),
                create_listeners=maybe(lambda: len(interface.CreateOnlineGameCompleteDelegates)),
                start_listeners=maybe(lambda: len(interface.StartOnlineGameCompleteDelegates)))


def _session_surface(obj):
    """Names of relevant public SDK declarations only, never their values."""
    return [s for s in (maybe(lambda: dir(obj)) or ())
            if s.isascii() and s.isidentifier() and not s.startswith("_") and len(s) <= 68
            and any(k in s.lower() for k in ("onlinegame", "lobby", "gamestate", "session", "crossplay",
                                            "presence", "matchmaking", "gameserver", "steamworks",
                                            "spark", "shift", "netmode", "networkmode", "inviteonly"))
            and not any(k in s.lower() for k in ("token", "password", "key", "secret", "auth"))][:90]


def _spark_status(engine):
    """Observe an existing instance. Never start, restart or register with SHiFT."""
    spark = maybe(lambda: engine.SparkInterface)
    info = dict(instance=spark is not None, init=maybe(lambda: spark.SparkInitialization is not None))
    # Inspect the exposed signature only. Never invoke the initializer here.
    method = maybe(lambda: spark.StartSparkInitialization)
    if callable(method):
        desc = maybe(lambda: method._func) or maybe(lambda: method.func) or method
        count = maybe(lambda: sum(1 for field in desc._properties()
                                  if int(field.PropertyFlags) & 128 and not int(field.PropertyFlags) & 1024))
        info["init_available"] = True
        if type(count) is int and 0 <= count <= 32:
            info["init_parameters"] = count
    for label in ("WithSpark", "WithShift", "IsSparkEnabled", "IsShiftEnabled"):
        value = maybe(lambda: getattr(spark, label))
        if label.startswith("Is") and callable(value):
            value = maybe(lambda: value())
        if type(value) is bool:
            info[label] = value
    return info


def _completion_ready(action, hooked, results, info, state, native, cached):
    if action in results:
        return results[action] is True
    if action not in hooked:
        return True
    # A POST hook is not a delegate subscription. With an empty delegate list
    # require matching native state on both the interface and the named record.
    return (info[action + "_listeners"] == 0 and state in (1, 3) and native == cached == state
            and info["sessions"] == 1 and info["named"] is True and info["linked"] is True
            and info["linked_state"] == state)


def _private_session_state(interface, key):
    if key not in ("Game", "GameSession"):
        return "unavailable", None, None
    try:
        settings = interface.GetGameSettings(key)
        getter = getattr(interface, "GetGameSessionState", None)
        if not callable(getter):
            getter = getattr(interface, "GetGameState", None)
        if callable(getter):
            state = getter(key)
        elif settings is not None and hasattr(interface, "CurrentGameState"):
            state = interface.CurrentGameState
        elif settings is not None:
            state = maybe(lambda: settings.GameState)
        else:
            if hasattr(interface, "CurrentGameState") and _online_code(interface.CurrentGameState) != 0:
                return "unavailable", None, None
            # Some Willow builds expose GetGameSettings but no state method.
            # A second check in a later tick is mandatory on this path.
            return "no_settings", None, None
        code = _online_code(state)
        if hasattr(interface, "CurrentGameState") and _online_code(interface.CurrentGameState) != code:
            return "conflicting", None, settings
        return ("absent" if settings is None else "active"), code, settings
    except Exception:
        return "unavailable", None, None


def _private_slot(interface, state):
    return type(state) is int and state in (1, 3)


def _private_transport(interface, key):
    """Only keep the verdict. The address and any connection token stay in the engine."""
    result = maybe(lambda: interface.GetResolvedConnectString(key, ""))
    if (type(result) is tuple and len(result) == 2 and type(result[0]) is bool
            and type(result[1]) is str):
        return result[0] and bool(result[1].strip())
    return None


class PrivateSession(LanSession):
    def __init__(self, sdk, target, logfile, refresh=False, via_loader=False, *,
                 campaign_level=None, create=False):
        if (type(create) is not bool or refresh or via_loader or
                target.lower() not in (("interlude_p",) if create else ("interlude_p", "caverns_p"))):
            raise ValueError("Invalid private session profile")
        super().__init__(sdk, target, logfile, campaign_level=campaign_level)
        self.create = create
        self.samples = 0
        self.confirmed = False
        self.slot_reads = 0
        self.started_once = False
        self.pending_reads = 0
        self.readbacks = 0
        self.results = {}
        self.hooked = set()
        self.bound = None
        self.empty_checks = 0
        self.spark_test = None
        self.invite = None
        self.menu_seen = False
        self.server_login = None
        self.local_trial = None
        if (not create and target.lower() == "caverns_p" and os.environ.get("BL2_LOCAL_USER") == "1"
                and ((os.environ.get("BL2_SERVICE_INSPECT") == "1" and not os.environ.get("BL2_SPARK_PROBE"))
                     or (os.environ.get("BL2_SPARK_PROBE") == "1" and not os.environ.get("BL2_SERVICE_INSPECT")))
                and not os.environ.get("BL2_SERVER_LOGIN")):
            menu_user = os.environ.get("BL2_LOCAL_MENU") == "1"
            pair = menu_user and os.environ.get("BL2_LOCAL_PAIR") == "1"
            trial_type = MenuPairTrial if pair else MenuUserTrial if menu_user else LocalUserTrial
            self.local_trial = trial_type(self.sdk, self.log)
            self.local_trial.retain = os.environ.get("BL2_LOCAL_RETAIN") == "1"
            self.local_trial.bind_view = os.environ.get("BL2_LOCAL_VIEW") == "1"
            self.local_trial.view_only = os.environ.get("BL2_VIEW_ONLY") == "1"
            self.local_trial.initial = os.environ.get("BL2_INITIAL_PLAYER") == "1"
        if (not create and target.lower() == "caverns_p" and
                os.environ.get("BL2_SERVER_LOGIN") == "1"):
            self.server_login = ServerLogin(self.sdk, self.log)
        if not create and "sp_press_trace" in globals():
            origin = time.monotonic()
            maybe(lambda: sp_press_trace(self.sdk, lambda **kw: self.log(
                action="sp_press", t=round(time.monotonic() - origin, 4), **kw)))

    def _listen(self, owner, key, action):
        """POST observer only. Do not execute, clear or replace engine delegates."""
        name = "On" + action.title() + "OnlineGameComplete"
        method = getattr(owner, name)
        fn = getattr(method, "_func", None) or getattr(method, "func", None) or method
        path = str(fn._path_name())
        if not path.startswith(("OnlineSubsystemSteamworks.", "Engine.", "IpDrv.", "WillowGame.")) \
                or not path.endswith(":" + name):
            return False
        params = [(str(p.Name), str(p.Class.Name)) for p in fn._properties() if int(p.PropertyFlags) & 128]
        if params != [("SessionName", "NameProperty"), ("bWasSuccessful", "BoolProperty")]:
            return False

        def completion(caller, args, _ret, _fn):
            if (caller != owner or not self.attempted or self.bound is None
                    or (action == "start" and not self.started_once)
                    or maybe(lambda: str(args.SessionName)) != key):
                return
            value = maybe(lambda: args.bWasSuccessful)
            if type(value) is not bool or self.results.get(action) is False:
                return
            self.results[action] = value
            self.log(action=action + "_complete", successful=value)

        hooks = self.sdk.hooks
        uid = "bl2.private." + action
        hooks.add_hook(path, hooks.Type.POST, uid, completion)
        return hooks.has_hook(path, hooks.Type.POST, uid) is True

    def _diagnose(self, world, engine, sub, interface, key, obj):
        for action in ("create", "start"):
            if maybe(lambda: self._listen(interface, key, action)):
                self.hooked.add(action)
        # Inspect class declarations only. Do not query identities or player services.
        targets = {}
        for cls in self.sdk.find_all("Core.Class"):
            label = str(cls.Name)
            if (not label.isascii() or not label.isidentifier() or len(label) > 68
                    or not any(k in label.lower() for k in ("spark", "matchmaking", "lobby", "crossplay",
                                                            "shiftinterface", "willowglobals", "onlinesession"))
                    or any(k in label.lower() for k in ("token", "login", "user", "password", "key", "auth"))):
                continue
            labels = _session_surface(maybe(lambda: cls.ClassDefaultObject))
            targets[label] = sorted(set(labels))[:32]
            if len(targets) >= 60:
                break
        self.log(action="routes", classes=targets, engine=_session_surface(engine),
                 driver=_session_surface(maybe(lambda: world.NetDriver)), spark=_spark_status(engine),
                 ui_instances={label: maybe(lambda: sum(1 for entry in self.sdk.find_all(label)
                             if not str(entry.Name).startswith("Default__")))
                             for label in ("WillowGame.LobbyGFxMovie",
                                           "OnlineSubsystemSteamworks.OnlineLobbyInterfaceSteamworks",
                                           "OnlineSubsystemSteamworks.SparkInterfaceSteamworks")})
        self.log(action="surface", hooks=sorted(self.hooked),
                 same_interface=maybe(lambda: world.Game.GameInterface == sub.GameInterface),
                 game=_session_surface(world.Game), sub=_session_surface(sub),
                 interface=_session_surface(interface), settings=_session_surface(obj),
                 initial=_online_code(maybe(lambda: obj.GameState)),
                 indicators=_session_indicators(interface, sub, key),
                 modes=[n for n in dir(obj) if n.startswith("b") and n.isidentifier()
                        and n.isascii() and len(n) < 70 and not n.startswith("bHas")][:50],
                 drivers={name: maybe(lambda: sum(1 for item in self.sdk.find_all(name)
                                                   if not str(item.Name).startswith("Default__")))
                          for name in ("OnlineSubsystemSteamworks.IpNetDriverSteamworks", "IpDrv.TcpNetDriver")})

    def log(self, **row):
        # configure_campaign also logs schema details. Keep its verdict only.
        if "campaign" in row:
            row["campaign"] = row["campaign"].get("verified") is True
        super().log(**row)

    def _ready(self, world, engine):
        seed, flow = globals().get("WORLD_SEED"), globals().get("JOIN_FLOW")
        mission, loader = globals().get("MISSION_TRACK"), globals().get("LOADER_TRIAL")
        return maybe(lambda: (
            self.campaign_level == 50 and loader.complete and loader.phase == "retained" and not loader.failed
            and flow.mode == "selection" and flow.done and not flow.closed
            and mission.complete and mission.ready and not mission.ended and seed.complete
            and jf_matches(world, 2) and jf_empty(world, engine, seed, self.sdk)
            and engine.DLCManager.bDlcEnumOutstanding is False
            and engine.DLCManager.bDlcOfferEnumOutstanding is False
            and engine.DLCManager.bDlcOfferEnumInstallPending is False
            and engine.DLCManager.HasCompatibilityData() is True
            and engine.DLCManager.NeedsCompatibilityPack() is False)) is True

    def release_menu(self, world, engine):
        """Never travel with a diagnostic user or a temporary controller."""
        if os.environ.get("BL2_LOCAL_MENU") == "1":
            trial = self.local_trial
            online = os.environ.get("BL2_SPARK_PROBE") == "1"
            if trial is not None and not trial.sent and (online or os.environ.get("BL2_SERVICE_INSPECT") == "1"):
                try:
                    sub = world.Game.OnlineSub
                    api = world.Game.GameInterface or sub.GameInterface
                    status, state, current = _private_session_state(api, "Game")
                    if (current is None and status in ("absent", "no_settings")
                            and _online_code(api.CurrentGameState) == 0 and not len(sub.Sessions)
                            and (not online or _private_login(sub.PlayerInterface) is True)):
                        trial.start(world, engine, online=online)
                except Exception:
                    trial.finish("menu_error")
            return False
        decision = self.menu_probe(world, engine)
        if os.environ.get("BL2_SPARK_CONTROLLER") == "1":
            return False
        return decision is not False

    def menu_probe(self, world, engine):
        """One comparison after DLC readiness. Never create a session in MenuMap."""
        if not self.create and "sp_tms_info" in globals() and not getattr(self, "menu_seen", False):
            self.menu_seen = True
            if os.environ.get("BL2_SERVICE_INSPECT") == "1":
                if os.environ.get("BL2_SURFACE_MODE"):
                    self.log(action="surface_scan", mode=os.environ["BL2_SURFACE_MODE"], stage="before_travel",
                             inventory=maybe(lambda: sp_surface_scan(self.sdk, world, engine)))
                self.log(action="sp_services", stage="before_travel",
                         inventory=maybe(lambda: sp_service_routes(self.sdk, world, engine)))
            self.log(action="sp_press_info", stage="before_travel", details=maybe(lambda: sp_tms_info(self.sdk)),
                     local=maybe(lambda: len(engine.GamePlayers)), tms=maybe(lambda: engine.SparkInterface.IsTmsComplete()))
        if self.create or os.environ.get("BL2_SPARK_PROBE") != "menu":
            return
        first = self.spark_test is None
        if not first:
            if os.environ.get("BL2_SPARK_FILES") != "1" or self.spark_test.phase != "waiting":
                return
            if time.monotonic() < self.next_files:
                return False
        else:
            self.spark_test = SparkTrial(self.sdk, self.log)
        self.next_files = time.monotonic() + 1
        try:
            game = world.Game
            sub = game.OnlineSub
            player = maybe(lambda: sub.PlayerInterface) or maybe(lambda: game.PlayerInterface)
            interface = maybe(lambda: game.GameInterface) or maybe(lambda: sub.GameInterface)
            login = _private_login(player)
            status, state, current = _private_session_state(interface, "Game")
            empty = (len(sub.Sessions) == 0 and current is None and
                     _online_code(interface.CurrentGameState) == 0 and
                     (status == "no_settings" or status == "absent" and state == 0))
            menu = str(world._path_name()).split(".")[0].lower() == "menumap"
            if first:
                self.log(action="sp_menu", menu=menu, login=login, free=empty, status=status)
            self.spark_test.tick(world, engine, approved=menu and login is True, free=empty)
            if self.spark_test.sent:
                self.log(action="sp_departure", health=maybe(lambda: sp_health(engine.SparkInterface)))
            elif self.spark_test.phase == "waiting" and getattr(self.spark_test, "startup", None) is not None:
                return False
            elif self.spark_test.phase == "waiting":
                self.spark_test.finish("menu_unavailable")
        except Exception:
            self.spark_test.finish("menu_error")

    def observe_local_user(self, world, engine):
        trial = self.local_trial
        if trial is None or not trial.sent or trial.done or trial.started is None:
            return
        try:
            if trial.view_only:
                return trial.poll_view(world, engine)
            trial.trace.mark("before_session", force=True)
            sub = world.Game.OnlineSub
            api = world.Game.GameInterface or sub.GameInterface
            status, state, current = _private_session_state(api, "Game")
            vacant = (current is None and status in ("absent", "no_settings")
                      and _online_code(api.CurrentGameState) == 0 and not len(sub.Sessions))
            trial.trace.mark("before_login")
            login = _private_login(sub.PlayerInterface)
            trial.trace.mark("after_login")
            trial.poll(world, engine, login, vacant)
        except Exception:
            trial.finish("inspection_error")

    def observe(self, world, engine):
        now = maybe(lambda: float(world.TimeSeconds))
        if (self.samples >= 180 or now is None or not math.isfinite(now) or now < 2 or now < self.last + 3
                or maybe(lambda: str(world._path_name()).split(".")[0].lower()) != self.target.lower()):
            return
        self.last = now
        self.samples += 1
        if self.samples == 1 and "spark_path" in globals():
            if not self.create and os.environ.get("BL2_SERVICE_INSPECT") == "1":
                if os.environ.get("BL2_SURFACE_MODE"):
                    self.log(action="surface_scan", mode=os.environ["BL2_SURFACE_MODE"], stage="arrival",
                             inventory=maybe(lambda: sp_surface_scan(self.sdk, world, engine)))
                self.log(action="sp_services", stage="arrival",
                         inventory=maybe(lambda: sp_service_routes(self.sdk, world, engine)))
            self.log(action="spark_path", declarations=maybe(lambda: spark_path(self.sdk, engine)))
            if not self.create and "sp_tms_info" in globals():
                self.log(action="sp_press_info", stage="arrival", details=maybe(lambda: sp_tms_info(self.sdk)),
                         local=maybe(lambda: len(engine.GamePlayers)), tms=maybe(lambda: engine.SparkInterface.IsTmsComplete()))
        game = maybe(lambda: world.Game)
        sub = maybe(lambda: game.OnlineSub)
        player = maybe(lambda: sub.PlayerInterface) or maybe(lambda: game.PlayerInterface)
        interface = maybe(lambda: game.GameInterface) or maybe(lambda: sub.GameInterface)
        key = maybe(lambda: str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName))
        # Match the standard BL2 session key also used by discovery and normal_lan.
        key = key if key in ("Game", "GameSession") else "Game"
        status, state, current = _private_session_state(interface, key)
        login = _private_login(player)
        flags = _private_flags(current)
        eligible = self._ready(world, engine)
        self.empty_checks = self.empty_checks + 1 if status == "no_settings" and eligible and login is True else 0
        vacant = (status == "absent" and state == 0) or self.empty_checks >= 2
        spark_mode = None if self.local_trial is not None else os.environ.get("BL2_SPARK_PROBE")
        if self.server_login is not None:
            approved = False
            try:
                approved = self.server_login.tick(world, engine, eligible=eligible and now >= 12,
                    vacant=vacant and current is None and _online_code(interface.CurrentGameState) == 0,
                    login=login)
            except Exception:
                self.server_login.finish("inspection_error")
            if approved is not True:
                spark_mode = None
        if spark_mode == "menu" and not self.create and self.samples == 1:
            self.log(action="sp_arrival", health=maybe(lambda: sp_health(engine.SparkInterface)))
        if ((spark_mode == "1" and not self.create) or spark_mode == "private" or
                (spark_mode == "menu" and not self.create and self.spark_test is not None
                 and self.spark_test.sent and eligible and (vacant or status not in ("no_settings", "absent")))):
            if self.spark_test is None:
                self.spark_test = (SparkTrial(self.sdk, self.log, capacity=4) if self.target.lower() == "caverns_p"
                                   else SparkTrial(self.sdk, self.log))
            try:
                self.spark_test.tick(world, engine, approved=eligible and login is True and now >= 12,
                                     free=(vacant and maybe(lambda: len(sub.Sessions)) == 0
                                           and _online_code(maybe(lambda: interface.CurrentGameState)) == 0)
                                     or (self.attempted and self.requested is not None
                                         and current == self.requested and self.bound == (interface, key)))
            except Exception:
                self.spark_test.finish("inspection_error")
        readback = (status == "active" and self.requested is not None and current == self.requested
                    and self.bound == (interface, key) and login is True and eligible
                    and flags == {**_PRIVATE_SETTINGS, **_PRIVATE_OPEN}
                    and maybe(lambda: lan_campaign_readback(current, 50)["verified"]) is True)
        self.readbacks = self.readbacks + 1 if readback else 0
        private_slot = (readback and _private_slot(interface, state)
                        and not any(v is False for v in self.results.values()))
        cached = maybe(lambda: current.GameState)
        cached_name = maybe(lambda: cached.name)
        native = _online_code(maybe(lambda: interface.CurrentGameState))
        info = _session_indicators(interface, sub, key, current)
        evidence = self.hooked, self.results, info, state, native, _online_code(cached)
        created = private_slot and _completion_ready("create", *evidence)
        self.pending_reads = self.pending_reads + 1 if created and state == 1 else 0
        verified = created and state == 3 and (not self.started_once or _completion_ready("start", *evidence))
        self.slot_reads = self.slot_reads + 1 if verified else 0
        self.campaign_readbacks = self.campaign_readbacks + 1 if verified else 0
        self.confirmed = self.campaign_readbacks >= 2
        self.log(action="sample", t=round(now, 3), wall=time.monotonic(), status=status, state=state,
                 cached_name=cached_name if cached_name in _ONLINE_STATES else None,
                 cached_state=_online_code(cached), interface_state=_online_code(maybe(lambda: interface.GameState)),
                 current_state=native, indicators=info,
                 uses_presence=maybe(lambda: current.bUsesPresence is True),
                 logged_in=login, eligible=eligible, flags=flags, verified=verified, key=key,
                 private_slot=self.slot_reads >= 2,
                 readback=self.requested is not None and current == self.requested,
                 confirmed=self.confirmed, create_available=callable(maybe(lambda: interface.CreateOnlineGame)),
                 invite_methods=_private_invites(interface, player, maybe(lambda: sub.PlayerInterfaceEx))
                 if self.samples == 1 else None)
        if self.target.lower() == "caverns_p":
            # This profile can measure prerequisites, never announce or invite.
            self.log(action="caverns_preflight", capacity=maybe(lambda: int(game.MaxPlayers)),
                     empty=maybe(lambda: game.NumPlayers == 0 and not len(engine.GamePlayers)
                                 and not len(world.GRI.PRIArray)),
                     login=login, eligible=eligible, vacant=vacant,
                     spark_ready=maybe(lambda: self.spark_test.private_probe_allowed(engine)) is True)
            if (self.local_trial is not None and eligible and now >= 12 and current is None
                    and status in ("no_settings", "absent") and native == 0):
                online = os.environ.get("BL2_SPARK_PROBE") == "1"
                if not online or login is True:
                    self.local_trial.start(world, engine, online=online)
            return
        if self.create and self.readbacks in (2, 6, 12, 30, 45):
            self.log(action="transport", resolved=_private_transport(interface, key),
                     post_start=self.started_once, state=state, spark=_spark_status(engine))
        if (self.create and self.pending_reads >= 4 and not self.started_once and state == 1
                and os.environ.get("BL2_PRIVATE_START") == "1"
                and not os.environ.get("BL2_INVITE_FRIEND")
                and _private_session_state(interface, key) == (status, state, current)
                and _private_flags(current) == {**_PRIVATE_SETTINGS, **_PRIVATE_OPEN}
                and self._ready(world, engine) and _private_login(player) is True):
            self.started_once = True
            result = maybe(lambda: interface.StartOnlineGame(key))
            if result is not True:
                self.results["start"] = False
            self.log(action="start_result", accepted=result if type(result) is bool else None)
        if "PrivateInvite" in globals() and login is True and eligible:
            if self.invite is None:
                self.invite = PrivateInvite(self)
                self.log(action="invite_api", **self.invite.diagnose(world))
            friend = os.environ.get("BL2_INVITE_FRIEND")
            signal = os.environ.get("BL2_INVITE_SIGNAL")
            if self.slot_reads >= 2 and friend and signal and not getattr(self, "_invite_consumed", False):
                if self.slot_reads == 2:
                    self.log(action="friends", **self.invite.refresh_once(world))
                if self.slot_reads in (3, 5) or self.slot_reads % 10 == 0:
                    self.log(action="directory", **self.invite.diagnose(world, friend))
                if Path(signal).is_file() and not Path(signal).is_symlink():
                    self.log(action="invite", **self.invite.request(world, friend, explicit=True))
        if (not self.create or self.attempted or now < 12 or not eligible or login is not True
                or not vacant or not callable(maybe(lambda: interface.CreateOnlineGame))):
            return
        if spark_mode and (spark_mode != "private" or maybe(lambda: self.spark_test.private_probe_allowed(engine)) is not True
                           or maybe(lambda: len(sub.Sessions)) != 0):
            return

        self.attempted = True
        stage = "construct"
        try:
            cls = self.sdk.find_class("WillowGame.WillowOnlineGameSettings")
            obj = self.sdk.construct_object(cls, interface)
            if str(obj.Class.Name) != "WillowOnlineGameSettings" or str(obj.Name).startswith("Default__"):
                raise ValueError
            self.log(action="defaults", flags=_private_flags(obj))
            stage = "settings"
            for name, value in _PRIVATE_SETTINGS.items():
                stage = "setting_" + name
                if type(getattr(obj, name)) is not type(value):
                    raise ValueError
                setattr(obj, name, value)
            stage = "campaign"
            self.configure_campaign(world, engine, obj)
            stage = "readback"
            flags = _private_flags(obj)
            if (any(flags.get(k) != v for k, v in _PRIVATE_SETTINGS.items())
                    or flags.get("NumOpenPublicConnections") != 0
                    or flags.get("NumOpenPrivateConnections") not in (0, 1)
                    or _private_session_state(interface, key)[:2] != (status, state)
                    or _private_login(player) is not True or not self._ready(world, engine)):
                raise ValueError
            self.log(action="request", flags=flags)
            stage = "create"
            self._diagnose(world, engine, sub, interface, key, obj)
            self.bound = (interface, key)
            accepted = interface.CreateOnlineGame(0, key, obj) is True
            if accepted:
                self.requested = obj
            self.log(action="returned", accepted=accepted)
        except Exception:
            self.log(action="failed", stage=stage)
