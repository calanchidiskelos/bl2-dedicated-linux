"""Private Steamworks trial. Build from the verified empty profile without changing it."""
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.windows import compose, lab_windows as lab
from experiments.windows.export_server import export_server

PRIVATE_OPTIONS = ("?dedicated=true?bIsLanMatch=false?MaxPlayers=1?bShouldAdvertise=false"
                   "?NumPublicConnections=0?NumPrivateConnections=1?bAllowInvites=true"
                   "?bAllowJoinViaPresence=false")
MAIN = Path("sdk_mods/__main__.py")
LAN_BINDING = ("LAN = LanSession(unrealsdk, TRAVEL_TARGET, DEST.with_name('lan.jsonl'), "
               "refresh=False, campaign_level=50)")


_POLL = """
    # Keep the exported shot observers, omit the selection timer and mission code.
    def poll(self, world, engine, seed):
        if self.ended:
            return
        if not self.registered:
            self.register(complete=True)
        if not self.origin.ready:
            self.origin.confirm()
        pc = private_guest(world, engine) if seed.verified and seed.recheck is None else None
        if pc is None:
            self.motion = None
            return
        pawn = pc.Pawn
        key, point = iw_route(pawn), gp_xyz(pawn.Location)
        if not key or point is None:
            self.motion = None
            return
        old = getattr(self, 'motion', None)
        if old is None or old[0] != key or world.TimeSeconds < self.last:
            old = (key, point, None)
        elif world.TimeSeconds < self.last + 2:
            return
        self.last = world.TimeSeconds
        self.motion = (key, old[1], point)
        self.log(snapshot=True, level=pc.PlayerReplicationInfo.ExpLevel,
                 class_match=str(iw_get(iw_get(pc, 'CharacterClass'), 'Name')) == 'CharClass_Mechromancer',
                 weapon=pawn.Weapon is not None, manager=iw_get(pawn, 'LightProjMgr') is not None,
                 pawn_movement=gp_gap(point, old[2]), from_start=gp_gap(point, old[1]),
                 origin_ready=self.origin.ready, origin_used=self.origin.total,
                 origin_errors=self.origin.errors, counts=self.counts)


PLAY_PROBE = PlayProbe(DEST.with_name('play.jsonl'), INIT_WATCH, fix_origin=True, instant=False)
PLAY_PROBE.tracking = True
"""

_LOADED = """
    if (iw_start_state(world.Game) != 4 or iw_start_state(world.GRI) != 4
            or not INIT_WATCH.guest_counts.get('ApplyInventorySaveGameData')
            or pri.bSaveGameLoaded is not True or pc.Pawn is None
            or pc.Pawn.Controller != pc or pc.Pawn.WorldInfo != world or pc.Pawn.bDeleteMe
            or pc.GetExpLevelLoadedFromSavedGame() != 80 or pc.Pawn.GetExpLevel() != 80):
        return None
    return pc
"""


def _play_probe():
    """Adapt only verified level-50 sources. Preserve the campaign's own guest reader."""
    with TemporaryDirectory(prefix="bl2-play-") as temp:
        server = Path(temp) / "server"
        export_server(server)
        play, origin, throws = ((server / (name + ".py")).read_text(encoding="utf-8")
                                for name in ("play_probe", "shot_origin", "throw_probe"))
    guest = compose._guest_reader(play).replace("def gp_guest(", "def private_guest(")
    if (guest.count("pri.ExpLevel!=50") != 1 or not guest.endswith("    return pc\n")
            or play.count("    def journal(") != 1 or play.count("class PlayProbe:") != 1):
        raise ValueError("Unexpected level-50 observer")
    guest = guest.removesuffix("    return pc\n").replace("pri.ExpLevel!=50", "pri.ExpLevel!=80") + _LOADED
    play = (play[:play.index("def gp_stations(")]
            + play[play.index("class PlayProbe:"):play.index("    def journal(")])
    play = play.replace("pri.ExpLevel!=50", "pri.ExpLevel!=80")
    play = play.replace("pc=world.GRI.PRIArray[0].Owner",
                        "pc=private_guest(world, self.watch.sdk.find_object("
                        "'WillowGame.WillowGameEngine','Transient.WillowGameEngine_0'))")
    # Do not include the experimental hitscan implementation even as a dormant option.
    origin = origin[:origin.index("    def instant_bullet(")] + origin[origin.index("    def boundary("):]
    origin = origin.replace("                        if method==self.scopes[1]:return self.instant_bullet(frame,_args,_fn)\n", "")
    origin = origin.replace("pc=gp_guest(world,engine)", "pc=private_guest(world,engine)")
    # Unknown class, different weapon or unverified guest leaves native fire untouched.
    origin = origin.replace("        pawn=pc.Pawn\n",
                            "        if str(iw_get(iw_get(pc,'CharacterClass'),'Name'))"
                            "!='CharClass_Mechromancer':return\n        pawn=pc.Pawn\n")
    throws = throws.replace("gp_guest", "private_guest")
    if ("instant_bullet" in origin or "CharClass_Mechromancer" not in origin
            or "pc=private_guest(world,engine)" not in origin or "pri.ExpLevel!=80" not in play):
        raise ValueError("Unexpected shot observer")
    return "\n".join((guest, origin, throws, play, _POLL))


def prepare(files, plan, *, create=False, preflight=False):
    """Require the original, compiled empty observer and each expected travel URL."""
    source = "caverns4" if preflight else "empty"
    options = compose.options(source)
    target = compose.CAVERNS if preflight else compose.TARGET
    private_options = PRIVATE_OPTIONS.replace("MaxPlayers=1", "MaxPlayers=4") if preflight else PRIVATE_OPTIONS
    if (type(create) is not bool or type(preflight) is not bool or (preflight and create)
            or plan.get("profile") != source
            or plan.get("args") != compose.arguments(source) or plan.get("environment") != {}
            or any(plan.get(k) != v for k, v in dict(app=49520, build=9218157, level=50,
                                                      mode=2, missions=287, stations=73).items())):
        raise ValueError("Invalid source profile")
    ini = files[lab.CONFIG]
    text = files[MAIN].decode("utf-8")
    if (ini.count(b"LocalOptions=" + options.encode()) != 1
            or text.count(options) != 3 or text.count(LAN_BINDING) != 1
            or preflight and text.count("if FIXED_TRAVEL.ready(world,engine):") != 1
            or text.count("before=True, compatibility=True") != 1 or text.count("PLAY_PROBE = None") != 1):
        raise ValueError("Unknown empty profile template")
    private = Path(__file__).with_name("spark_path.py").read_text(encoding="utf-8") + "\n"
    if preflight:
        for module in ("surface_scan.py", "spark_decision.py"):
            private += Path(__file__).with_name(module).read_text(encoding="utf-8") + "\n"
    private += Path(__file__).with_name("private_session.py").read_text(encoding="utf-8")
    private += "\n" + Path(__file__).with_name("private_invite.py").read_text(encoding="utf-8")
    binding = ("LAN = PrivateSession(unrealsdk, TRAVEL_TARGET, DEST.with_name('private_session.jsonl'), "
               f"campaign_level=50, create={create})")
    changed = text.replace(options, private_options).replace(LAN_BINDING, private + "\n" + binding)
    if preflight:
        # A registered LocalPlayer closes the normal empty-server gate. Keep
        # the diagnostic observer separate from session and travel approval.
        gate = "        if FIXED_TRAVEL.ready(world,engine):"
        if changed.count(gate) != 1:
            raise ValueError("Missing dedicated gate")
        changed = changed.replace(gate, "        LAN.observe_local_user(world,engine)\n" + gate)
        menu_gate = "    if (TRAVEL_TARGET is not None and not travel_attempted"
        if changed.count(menu_gate) != 1:
            raise ValueError("Missing menu boundary")
        changed = changed.replace(menu_gate,
            "    if not travel_attempted and event.endswith((':Timer', ':PlayerTick')) and LAN is not None:\n"
            "        LAN.observe_local_user(world,engine)\n" + menu_gate)
    travel = "        if MAP_START is not None:MAP_START.register()\n        travel_attempted=True"
    if changed.count(travel) != 1 or changed.index(travel) < changed.index("not TRACE.travel_ready(world,engine)"):
        raise ValueError("Unexpected travel boundary")
    # Wait *after* all native DLC checks and the six-second settling period.
    # The diagnostic marker must still be written exactly once on release.
    ready = "        self.log(travel_ready=True)"
    if changed.count(ready) != 1 or changed.index(ready) <= changed.index("def travel_ready(self,world,engine)"):
        raise ValueError("Unexpected DLC readiness marker")
    changed = changed.replace(ready, "        if self is TRACE and not LAN.release_menu(world,engine):\n"
                                      "            return False\n" + ready)
    if create:
        changed = changed.replace("PLAY_PROBE = None", _play_probe())
    modified = ini.replace(options.encode(), private_options.encode())
    if create:
        # UE3 merges these with the engine defaults. Limit the detail to online
        # sessions in the disposable VM. Do not copy the raw log off the VM.
        section = b"[Core.System]"
        if modified.count(section) != 1:
            raise ValueError("Unexpected diagnostic INI")
        modified = modified.replace(section, section + b"\r\n-Suppress=DevOnline\r\n-Suppress=DevOnlineGame")
    if "?bislanmatch=true" in changed.lower() or b"?bislanmatch=true" in modified.lower():
        raise ValueError("Residual LAN destination")
    compile(changed, "sdk_mods/__main__.py", "exec")
    args = ["server", target + private_options, *compose.ARGS[2:]]
    return {lab.CONFIG: modified, MAIN: changed.encode("utf-8")}, args
