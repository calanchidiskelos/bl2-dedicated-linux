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
        self.title = None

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
        sp_timeline(self.sdk, lambda **details: self.log(action="sp_timing", **details), lambda: spark)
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
        self.log(action="sp_structure", **(sp_read(lambda: sp_structure(self.sdk, spark)) or {}))
