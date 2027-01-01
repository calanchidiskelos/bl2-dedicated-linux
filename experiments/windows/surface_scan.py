"""Passive viewport factory inventory for the offline, empty four-slot trial."""
import json as _sf_json
import re as _sf_re
import time as _sf_time


_SF_BASES = ("Engine.Client", "Engine.GameViewportClient", "Engine.LocalPlayer")
_SF_PACKAGE = r"(?:Engine|WinDrv|WillowGame|GearboxFramework|GFxUI)"
_SF_CLASS = _sf_re.compile(_SF_PACKAGE + r"\.[A-Za-z][A-Za-z0-9_]{0,80}")
_SF_FUNCTION = _sf_re.compile(_SF_CLASS.pattern + r":[A-Za-z][A-Za-z0-9_]{0,80}")
_SF_SKIP = _sf_re.compile(r"password|secret|ticket|token|credential|auth|uniqueid|login|"
                          r"private|identity|friend|profile|account|email|address|pointer", _sf_re.I)
_SF_HINT = _sf_re.compile(r"viewport|headless|offscreen|windowless|render(?:ing)?target|"
                          r"render(?:ing)?surface|createsurface|createwindow|swapchain|"
                          r"nullrender|dummywindow|hiddenwindow|virtualdisplay", _sf_re.I)


def sp_surface_scan(sdk, world, engine):
    """Return bounded declaration metadata, never call a candidate or inspect a struct."""
    try:
        package = str(world._path_name()).partition(".")[0].lower()
        if (package not in ("menumap", "caverns_p") or int(world.NetMode) != 1
                or world.Game.MaxPlayers != 4 or world.Game.NumPlayers != 0
                or len(engine.GamePlayers) or len(world.GRI.PRIArray)
                or len(world.Game.OnlineSub.Sessions)):
            return None
    except Exception:
        return None

    buckets = ("classes", "objects", "surface")
    result = dict(world=package, errors=0, truncated=0, limited=False,
                  scanned=dict(classes=0, functions=0), instances={},
                  classes=[], objects=[], surface=[])
    start = _sf_time.monotonic()
    # Reserve room for metadata and keep the three categories independent.
    remaining = dict(classes=4600, objects=6250, surface=6250)

    def add(group, entry):
        size = len(_sf_json.dumps(entry)) + 2
        if size > remaining[group]:
            result["truncated"] += 1
            return
        remaining[group] -= size
        result[group].append(entry)

    def read(get):
        try:
            return get()
        except Exception:
            result["errors"] += 1
            return None

    def declarations(kind, key):
        try:
            for entry in sdk.find_all(kind):
                n = result["scanned"][key]
                if n >= 100000 or n % 256 == 0 and _sf_time.monotonic() - start > 3:
                    result["limited"] = True
                    break
                result["scanned"][key] += 1
                yield entry
        except Exception:
            result["errors"] += 1
            result["limited"] = True

    result["client"] = read(lambda: engine.Client is not None)
    result["viewport"] = read(lambda: engine.GameViewport is not None)
    bases = []
    for kind in _SF_BASES:
        base = read(lambda: sdk.find_class(kind))
        if base is not None:
            bases.append(base)
        result["instances"][kind] = read(lambda: sum(
            1 for obj in sdk.find_all(kind, exact=False)
            if obj != obj.Class.ClassDefaultObject and not str(obj.Name).startswith("Default__")))

    # Resolve subclasses once. Match return and out types even when the owner
    # and method names contain none of the usual viewport terms.
    targets = set(_SF_BASES)
    for cls in declarations("Core.Class", "classes"):
        try:
            path = str(cls._path_name())
            if not _SF_CLASS.fullmatch(path) or _SF_SKIP.search(path):
                continue
            if _SF_HINT.search(path) or any(cls._inherits(base) for base in bases):
                targets.add(path)
                add("classes", path)
        except Exception:
            result["errors"] += 1

    for fn in declarations("Core.Function", "functions"):
        try:
            path = str(fn._path_name())
            if not _SF_FUNCTION.fullmatch(path) or _SF_SKIP.search(path):
                continue
            name = path.partition(":")[2]
            if _SF_HINT.search(name):
                add("surface", dict(method=path, static=bool(int(fn.FunctionFlags) & 0x2000)))
            if not fn.NumParams:
                continue
            for prop in fn._properties():
                flags = int(prop.PropertyFlags)
                if not flags & 0x80 or not flags & 0x500:
                    continue
                kind = str(prop.Class.Name)
                if kind not in ("ClassProperty", "ObjectProperty"):
                    continue
                cls = prop.MetaClass if kind == "ClassProperty" else prop.PropertyClass
                target = str(cls._path_name())
                if target in targets:
                    add("objects", dict(method=path, static=bool(int(fn.FunctionFlags) & 0x2000),
                                        direction="return" if flags & 0x400 else "out",
                                        kind=kind, target=target))
        except Exception:
            result["errors"] += 1

    result["elapsed_ms"] = int(1000 * (_sf_time.monotonic() - start))
    # Bound even the default JSON serialization, including the summary.
    while len(_sf_json.dumps(result)) > 18000:
        result[max(buckets, key=lambda group: len(result[group]))].pop()
        result["truncated"] += 1
    return result
