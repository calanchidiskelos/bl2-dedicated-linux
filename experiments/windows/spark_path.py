"""Read the game's declarations and callback owners without touching identities."""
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


class SparkTrial:
    """One native request with no UI subscribers. Never set game or auth state."""

    def __init__(self, sdk, log):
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
        self.events = {}
        self.event_rows = 0

    def finish(self, reason):
        self.phase = reason
        self.log(action="sp_finish", phase=reason, sent=self.sent, streak=self.streak,
                 completed_reads=self.completed_reads, outcome=self.outcome)

    def private_probe_allowed(self, engine):
        # No local activation flag alone can authorize session creation.
        if (not self.sent or self.phase != "initialized" or self.completed_reads < 2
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
        return hooks.has_hook(path, hooks.Type.POST, "bl2_spark_observer") is True

    def tick(self, world, engine, *, approved, free):
        if self.phase not in ("waiting", "pending"):
            return
        if not (approved is True and free is True and int(world.NetMode) == 1
                and len(engine.GamePlayers) == 0 and int(world.Game.NumPlayers) == 0
                and int(world.Game.MaxPlayers) == 1):
            if self.phase == "pending":
                self.finish("context_changed")
            return
        spark = engine.SparkInterface
        enabled = sp_read(lambda: spark.IsSparkEnabled())
        shift = sp_read(lambda: spark.IsShiftEnabled())
        initialized = sp_read(lambda: spark.SparkInitialization is not None)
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
                self.finish("timeout")
            elif self.outcome and not self.outcome.lower().endswith("_success"):
                self.finish("callback_observed")
            elif self.completed_reads >= 2:
                self.finish("initialized")
            return
        if shift is not True or initialized is not False or enabled is not False:
            self.finish("busy_or_unknown")
            return
        fn = spark.StartSparkInitialization
        if sp_read(lambda: sp_matches(fn)) is not True or sp_read(lambda: self.listen(spark)) is not True:
            self.finish("unverified_api")
            return
        self.phase, self.since, self.sent = "pending", _sp_clock.monotonic(), True
        self.log(action="sp_setup", patchers=sp_read(lambda: sum(1 for obj in self.sdk.find_all("Engine.IniLocPatcher")
                                                                  if not str(obj.Name).startswith("Default__"))))
        self.log(action="sp_request", primary=True, local=0, subscribers=0)
        try:
            # Slot zero has a native online login. The UI delegate parameters
            # are unbound. Do not remove any existing native service listeners.
            fn(0, None, None, None)
        except Exception as exc:
            self.finish("arguments_rejected" if isinstance(exc, (ValueError, TypeError)) else "sdk_error")
            return
        self.log(action="sp_return")
