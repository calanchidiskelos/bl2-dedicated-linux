"""Supervised dedicated server trials in a disposable, isolated Windows VM."""
import argparse
from contextlib import contextmanager, ExitStack, nullcontext
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.windows import check_empty, lab_windows as lab

LAB_HOME = Path(r"C:\Users\BL2Test")

# No addresses, command lines or account identifiers in the returned state.
# The hypervisor must disconnect the VM or isolate its private lab adapter.
SNAPSHOT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$adapters = @([System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces())
$up = @($adapters | Where-Object { $_.OperationalStatus -eq 'Up' })
$other = @($up | Where-Object { $_.NetworkInterfaceType -ne 'Loopback' })
$privateLab = $false
if ($other.Count -eq 1 -and $other[0].NetworkInterfaceType -eq 'Ethernet' -and
    $other[0].GetPhysicalAddress().ToString() -eq '0215B10250DD') {
    $settings = $other[0].GetIPProperties()
    $v4 = @($settings.UnicastAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' })
    $invalid = @($settings.UnicastAddresses | Where-Object {
        $_.Address.AddressFamily -ne 'InterNetwork' -and !$_.Address.IsIPv6LinkLocal
    })
    $privateLab = ($v4.Count -eq 1 -and $v4[0].Address.ToString() -eq '192.0.2.50' -and
        $v4[0].IPv4Mask.ToString() -eq '255.255.255.252' -and $settings.GatewayAddresses.Count -eq 0 -and
        $invalid.Count -eq 0 -and @($up | Where-Object NetworkInterfaceType -EQ 'Loopback').Count -eq 1)
}
$identity = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
$processes = @(Get-Process)
$servers = @($processes | Where-Object { $_.ProcessName -eq 'Borderlands2' })
$steam = @($processes | Where-Object { $_.ProcessName -eq 'steam' })
$udp = @(Get-NetUDPEndpoint | Where-Object { $_.LocalPort -in 7777,14001 })
[ordered]@{
  isolated = ($up.Count -gt 0 -and $other.Count -eq 0)
  private_lab = $privateLab
  admin = $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  desktop = [Environment]::UserInteractive
  docs = [Environment]::GetFolderPath('MyDocuments')
  steam = ($steam.Count -eq 1 -and $steam[0].SessionId -eq (Get-Process -Id $PID).SessionId)
  steam_pid = $(if ($steam.Count -eq 1) { $steam[0].Id })
  steam_path = $(if ($steam.Count -eq 1) { $steam[0].Path })
  servers = @($servers | ForEach-Object { $_.Id })
  game = @($udp | Where-Object { $_.LocalPort -eq 7777 } | ForEach-Object { $_.OwningProcess })
  beacon = @($udp | Where-Object { $_.LocalPort -eq 14001 } | ForEach-Object { $_.OwningProcess })
} | ConvertTo-Json -Compress
"""


def snapshot():
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        raise ValueError("Requires 64-bit Windows and 64-bit Python")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", SNAPSHOT],
                            check=True, capture_output=True, timeout=12,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(result.stdout.decode("utf-8-sig"))


def profile_root(state):
    docs = Path(state["docs"])
    lab.local_disk(docs)
    if (not docs.is_absolute() or not docs.is_dir() or docs.resolve() != docs
            or not docs.is_relative_to(Path.home().resolve())):
        raise ValueError("Requires local Documents in a disposable Windows profile")
    return docs / "My Games/Borderlands 2"


def offline(state, private):
    if private:
        return state.get("private_lab") is True and state["isolated"] is False
    return state["isolated"] is True


def blockers(state, *, reuse=False, private=False, first_caverns=False, trial=None):
    result = []
    if not offline(state, private) or (private and not (reuse or first_caverns)):
        result.append("network_connected")
    for key, expected in (("admin", False), ("desktop", True), ("steam", True)):
        if state[key] is not expected:
            result.append({"isolated": "network_connected", "admin": "elevated",
                           "desktop": "no_desktop", "steam": "no_unique_steam_in_session"}[key])
    if (state["servers"], state["game"], state["beacon"]) != ([], [], []):
        result.append("existing_game_or_busy_ports")
    folder = profile_root(state)
    if (reuse or private) and (Path.home() != LAB_HOME or Path(state["docs"]) != LAB_HOME / "Documents"):
        result.append("unexpected_lab_profile")
    elif reuse:
        if not folder.is_dir() or folder.resolve() != folder or not no_local_slots(state):
            result.append("unexpected_lab_profile")
    elif private and first_caverns:
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        if (local != LAB_HOME / "AppData/Local" or not local.is_dir() or local.resolve() != local
                or list(local.glob("bl2-empty-*")) != ([] if trial is None else [trial])
                or (trial is not None and (not trial.is_dir() or trial.resolve() != trial))):
            result.append("unexpected_lab_storage")
    if not reuse and (folder.exists() or folder.is_symlink() or folder.parent.resolve() != folder.parent):
        result.append("existing_or_redirected_BL2_profile")
    result.extend(lab.runtime_missing())
    return result


def zero_length_index(data, profile, *, generated_sha=None):
    """All slots must be empty. Only a verified offline test profile may have content."""
    root = re.fullmatch(rb'\s*"49520"\s*\{(.*)\}\s*', data, re.S)
    if not root or not re.fullmatch(r"[1-9][0-9]{0,9}", profile.name) or int(profile.name) >= 2**32:
        return False
    expected_account = str(76561197960265728 + int(profile.name)).encode("ascii")
    expected_names = {b"profile.bin"}
    expected_names.update(f"save{i:04}.sav".encode("ascii") for i in range(1, 8))
    expected_names.update(f"save{i:04}.sav.bak".encode("ascii") for i in range(1, 7))
    expected = {b"root": b"2", b"size": b"0", b"localtime": b"0", b"time": b"0",
                b"remotetime": b"0", b"syncstate": b"2", b"persiststate": b"0", b"platformstosync2": b"1"}
    headers = set()
    rest = root[1].strip()
    while rest:
        header = re.match(rb'"(ChangeNumber|OSType)"\s+"[0-9]{1,20}"(?=\s|$)', rest, re.I)
        if header:
            if header[1].lower() in headers:
                return False
            headers.add(header[1].lower())
            rest = rest[header.end():].lstrip()
            continue
        record = re.match(rb'"my games/borderlands 2/willowgame/savedata/([0-9]+)/([^"/\\]+)"\s*\{([^{}]*)\}',
                          rest, re.I)
        if not record or record[1] != expected_account or record[2].lower() not in expected_names:
            return False
        expected_names.remove(record[2].lower())
        fields = {}
        body = record[3].strip()
        while body:
            pair = re.match(rb'"([a-z0-9]+)"\s+"([a-f0-9]{0,40})"(?=\s|$)', body, re.I)
            if not pair or pair[1].lower() in fields:
                return False
            fields[pair[1].lower()] = pair[2]
            body = body[pair.end():].lstrip()
        digest = fields.pop(b"sha", b"?")
        if generated_sha is not None and record[2].lower() == b"profile.bin":
            if (not re.fullmatch(rb"[0-9a-f]{40}", generated_sha) or digest.lower() != generated_sha
                    or fields.pop(b"size", None) != b"357" or fields.pop(b"syncstate", None) != b"4"
                    or not all(re.fullmatch(rb"[1-9][0-9]{0,10}", fields.pop(key, b""))
                               for key in (b"time", b"localtime"))
                    or fields != {k: expected[k] for k in (b"root", b"remotetime", b"persiststate", b"platformstosync2")}):
                return False
        elif len(digest) not in (0, 40) or fields != expected:
            return False
        rest = rest[record.end():].lstrip()
    return headers == {b"changenumber", b"ostype"} and not expected_names


def cache_has_no_files(profile, *, generated_sha=None):
    """A fresh Steam install may create an app index before the first launch."""
    cache = profile / "49520"
    if not any(item.name == cache.name for item in profile.iterdir()):
        return generated_sha is None
    try:
        if (not cache.is_dir() or cache.resolve(strict=True) != cache
                or getattr(cache.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return False
        index = cache / "remotecache.vdf"
        if list(cache.iterdir()) != [index]:
            return False
        info = index.lstat()
        if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or info.st_nlink != 1 or info.st_size > 4096):
            return False
        with lab.stock(index).open("rb") as stream:
            data = stream.read(4097)
    except (OSError, ValueError, RuntimeError):
        return False
    if len(data) != info.st_size:
        return False
    # Distinguish the exact zero-length inventory from an index with actual files.
    root = re.fullmatch(rb'\s*"49520"\s*\{([^{}]*)\}\s*', data)
    if not root or generated_sha is not None:
        return zero_length_index(data, profile, generated_sha=generated_sha)
    remaining = root[1].strip()
    seen = set()
    while remaining:
        field = re.match(rb'"(ChangeNumber|ostype|syncstate)"\s+"([0-9]{1,20})"(?=\s|$)', remaining, re.I)
        if not field or field[1].lower() in seen:
            return False
        seen.add(field[1].lower())
        remaining = remaining[field.end():].lstrip()
    return True


def cloud_disabled(game, state, *, reuse=False):
    """Require one Steam profile, explicit Cloud off and no cached BL2 files."""
    home = lab.local_disk(game).parent.parent.parent
    if (not state.get("steam_path") or Path(state["steam_path"]) != home / "steam.exe"
            or home != home.resolve(strict=True)):
        return False
    userdata = home / "userdata"
    if userdata.resolve(strict=True) != userdata:
        return False
    profiles = [entry for entry in userdata.iterdir() if entry.is_dir()]
    if len(profiles) != 1 or profiles[0].resolve() != profiles[0]:
        return False
    generated_sha = None
    if reuse:
        user = profiles[0].name
        if not re.fullmatch(r"[1-9][0-9]{0,9}", user) or not no_local_slots(state):
            return False
        data = profile_root(state) / "WillowGame/SaveData"
        account = data / str(76561197960265728 + int(user))
        file = account / "profile.bin"
        if (not data.is_dir() or list(data.iterdir()) != [account] or not file.is_file()
                or file.stat().st_size != 357):
            return False
        # Match the Steam index to the small profile generated offline in this lab.
        with lab.stock(file).open("rb") as stream:
            generated_sha = file_digest(stream, "sha1").hexdigest().encode("ascii")
    if not cache_has_no_files(profiles[0], generated_sha=generated_sha):
        return False
    with lab.stock(profiles[0] / "7/remote/sharedconfig.vdf").open("rb") as stream:
        data = stream.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        return False
    entries = re.findall(rb'"49520"\s*\{([^{}]*)\}', data)
    return len(entries) == 1 and re.findall(rb'"cloudenabled"\s*"([^"]*)"', entries[0], re.I) == [b"0"]


def no_local_slots(state):
    """Only a newly created default profile.bin may appear in the disposable guest."""
    data = profile_root(state) / "WillowGame/SaveData"
    if data.resolve() != data or data.is_symlink():
        return False
    if not data.exists():
        return True
    for folder in data.iterdir():
        if not (folder.name.isdecimal() and folder.is_dir() and folder.resolve(strict=True) == folder):
            return False
        for item in folder.iterdir():
            if (item.name.lower() not in ("profile.bin", "profile.bin.bak")
                    or not item.is_file() or item.resolve(strict=True) != item or item.stat().st_nlink != 1):
                return False
    return True


def copy_game(game, trial, files):
    """No hard links, junctions or writes into the installed game."""
    def copy(relative):
        source = game / relative
        target = trial / relative
        if source.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Unexpected redirect in game directory")
        if source.is_dir():
            target.mkdir()
            for item in source.iterdir():
                copy(relative / item.name)
        elif relative not in files:
            if source.suffix.lower() in (".sav", ".bak", ".log") or not source.is_file():
                raise ValueError("Unexpected private data in stock game")
            with source.open("rb") as original, target.open("xb") as dest:
                shutil.copyfileobj(original, dest, length=1024 * 1024)

    (trial / "Binaries").mkdir()
    for name in ("WillowGame", "DLC", "Engine", "Gearbox", "Documents", "changelist.txt", "Binaries/Win32"):
        copy(Path(name))
    for relative, content in files.items():
        dest = trial / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(content)
    with (trial / lab.WIN / "Borderlands2.exe").open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != lab.EXE_SHA:
            raise ValueError("Game changed during the copy")


def reuse_copy(local, files, control, log):
    """Reuse only the private trial, archiving previous telemetry outside the game."""
    trials = list(local.glob("bl2-empty-*"))
    if (len(trials) != 1 or not re.fullmatch("bl2-empty-[a-z0-9_]{8}", trials[0].name)
            or not trials[0].is_dir() or trials[0].resolve() != trials[0]):
        raise ValueError("Expected one private trial")
    trial = trials[0]
    with lab.stock(trial / lab.WIN / "Borderlands2.exe").open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != lab.EXE_SHA:
            raise ValueError("Unexpected private game executable")
    for relative, content in files.items():
        path = lab.stock(trial / relative)
        if path.stat().st_nlink != 1 or path.stat().st_size != len(content) or path.read_bytes() != content:
            raise ValueError("Private overlay changed " + path.name)
    archive = control.path / "previous"
    archive.mkdir()
    logs = [trial / "sdk_mods" / (key + ".jsonl") for key in (*check_empty.STREAMS, "map_start", "fixed_travel")]
    for path in [*logs, trial / "sdk_mods/community_status.json", trial / "sdk_mods/community_play.json", log]:
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("Redirected diagnostic file")
        if path.exists():
            if lab.stock(path).stat().st_nlink != 1:
                raise ValueError("Linked diagnostic file")
            path.rename(archive / path.name)
    return trial


@contextmanager
def temporary_sensor(trial, control, original, fixed):
    """Keep original files and metadata intact for subsequent The Dust trials."""
    relative = Path("sdk_mods/__main__.py")
    changes = {p for p in fixed if fixed.get(p) != original.get(p)}
    if original.keys() != fixed.keys() or changes not in ({relative}, {relative, lab.CONFIG}):
        raise ValueError("Unexpected Caverns overlay")
    if lab.CONFIG in changes:
        old = b"LocalOptions=" + lab.compose.OPTIONS.encode()
        new = b"LocalOptions=" + lab.compose.options("caverns4").encode()
        if original[lab.CONFIG].count(old) != 1 or original[lab.CONFIG].replace(old, new) != fixed[lab.CONFIG]:
            raise ValueError("Unexpected configuration change")
    with ExitStack() as stack:
        for item in sorted(changes):
            stack.enter_context(_replacement(trial, control, original, fixed, item))
        yield


@contextmanager
def _replacement(trial, control, original, fixed, relative):
    path = lab.stock(trial / relative)
    if path.stat().st_nlink != 1 or path.read_bytes() != original[relative]:
        raise ValueError("Unexpected base sensor")
    backup = control.path / ("original" + path.suffix)
    if backup.exists() or backup.is_symlink():
        raise ValueError("Backup already exists")
    path.rename(backup)
    try:
        with path.open("xb") as stream:
            stream.write(fixed[relative])
        yield
    finally:
        if (lab.stock(backup).stat().st_nlink != 1 or backup.read_bytes() != original[relative]
                or lab.stock(path).stat().st_nlink != 1 or path.read_bytes() != fixed[relative]):
            raise ValueError("Sensor changed, original retained separately")
        backup.replace(path)


def community_sample(observer, pid):
    """Keep live occupancy distinct from initial proof that the server started empty."""
    from experiments.windows.community_status import read_status
    live = read_status(observer / "community_status.json", pid=pid)
    if live is None:
        return dict(heartbeat=False, empty=False, accepting=False, occupancy="unknown")
    return dict(heartbeat=True, occupancy=live["state"], players=live["players"],
                identities=live["identities"], capacity=4, available=live["available"],
                open_slots=live["open_slots"], accepting=live["state"] == "open",
                empty=live["ready"] and live["players"] == 0)


class ServerControl:
    """Local supervision of a single run. Only publish fixed labels and measurements."""
    def __init__(self, path):
        root = lab.local_disk(Path(os.environ["LOCALAPPDATA"]))
        if (not path.is_absolute() or path.parent != root or path.resolve() != path
                or not root.is_relative_to(Path.home().resolve()) or root.resolve(strict=True) != root):
            raise ValueError("Choose a new directory directly under local app data")
        path.mkdir()
        self.path = path
        self.pid = None
        self.write("checking")

    def stopping(self):
        return (self.path.resolve(strict=True) != self.path
                or any(item.name.casefold() == "stop" for item in self.path.iterdir()))

    def write(self, phase, sample=None):
        if self.path.resolve(strict=True) != self.path:
            raise ValueError("Server control directory changed")
        state = {key: value for key, value in (sample or {}).items()
                 if type(value) is bool or (key in ("exit_code", "winerror") and type(value) is int)}
        ready = phase == "serving"
        if ready and sample and sample.get("capacity_four") is True:
            for key in ("players", "identities", "capacity", "available", "open_slots"):
                value = sample.get(key)
                if type(value) is int and 0 <= value <= 4:
                    state[key] = value
            mode = sample.get("occupancy")
            state["occupancy"] = mode if mode in ("open", "full", "transition", "unavailable") else "unknown"
            ready = state.get("heartbeat") is True and mode in ("open", "full")
        state.update(phase=phase, ready=ready, pid=self.pid, checked_at=int(time.time()))
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path, delete=False, encoding="ascii") as output:
            json.dump(state, output, sort_keys=True)
        # A concurrent Windows reader may briefly hold the previous file open.
        for attempt in range(5):
            try:
                os.replace(output.name, self.path / "status.json")
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.1)


def failure_details(log, observer):
    """Report only fixed diagnostic flags from this trial, never raw log content."""
    data = {"launch_log": False}
    for key in check_empty.STREAMS:
        data[key + "_records"] = (observer / (key + ".jsonl")).is_file()
    try:
        with lab.stock(log).open("rb") as stream:
            raw = stream.read(16 * 1024 * 1024)
    except (OSError, ValueError):
        return data
    data["launch_log"] = True
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig",
                      errors="replace").lower()
    data["crash_marker"] = bool(re.search(r"fatal error|assertion failed|unhandled exception|critical:|"
                                          r"shutdownaftererror|access violation", text))
    data["dust_world"] = "bringing world interlude_p.theworld up for play" in text
    for flag, tokens in (("graphics_error", r"direct3d|directx|d3d|graphics|shader|video card|adapter"),
                         ("steam_error", r"steam|online subsystem"),
                         ("audio_error", r"audio|xaudio|sound device"),
                         ("sdk_error", r"unrealsdk|python|sdk_mods|ddraw")):
        data[flag] = any(re.search(tokens, line) and re.search(
            r"error|fail|fatal|critical|cannot|could not|unsupported|not supported|not found|unable", line
        ) for line in text.splitlines())
    return data


def observe(process, log, observer, steam_pid, timeout=205, *, control=None, game=None, reuse=False, private=False,
            fixed=False, capacity=1):
    """Only credit consecutive endpoint observations owned by our child."""
    end = time.monotonic() + timeout
    since = {}
    last = None
    status = {"ready": False}
    serving = False
    while (serving or time.monotonic() < end) and process.poll() is None:
        if control and control.stopping():
            return {"ready": False, "stop_requested": True}
        sample = snapshot()
        now = time.monotonic()
        if (not offline(sample, private) or sample["servers"] != [process.pid]
                or sample["steam"] is not True or sample["steam_pid"] != steam_pid or process.poll() is not None):
            return {"ready": False, "isolation_or_process_lost": True}
        if last is not None and now - last > 5:
            since.clear()
        last = now
        for key in ("game", "beacon"):
            if sample[key] and set(sample[key]) != {process.pid}:
                return {"ready": False, "unexpected_udp_owner": True}
            if sample[key]:
                since.setdefault(key, now)
            else:
                since.pop(key, None)
        if control and not cloud_disabled(game, sample, reuse=reuse):
            # Steam can index the newly created default profile during the first run.
            # Accept only the same verified empty profile required for every restart.
            if not (private and fixed and capacity == 4 and not reuse and cloud_disabled(game, sample, reuse=True)):
                return {"ready": False, "cloud_unconfirmed": True}
            reuse = True
        if control and not no_local_slots(sample):
            return {"ready": False, "unexpected_save_data": True}
        if serving and len(since) != 2:
            return {"ready": False, "endpoint_lost": True}
        if serving and fixed:
            try:
                guards = check_empty._rows(observer / "fixed_travel.jsonl")
                if (guards[0].get("event") != "registered"
                        or any(row.get("event") != "blocked" for row in guards[1:])):
                    return {"ready": False, "guard_lost": True}
            except (OSError, ValueError, IndexError, TypeError, RecursionError):
                return {"ready": False, "guard_lost": True}
        if not serving and "game" in since and ("beacon" in since or private):
            status = check_empty.check_empty(observer, log, now - since["game"], now - since.get("beacon", now),
                                             fixed=fixed, capacity=capacity)
            if status["ready"] and "beacon" in since and process.poll() is None and time.monotonic() < end:
                if not control:
                    return status
                serving = True
        if control:
            current = community_sample(observer, process.pid) if serving and fixed and capacity == 4 else {}
            control.write("serving" if serving else "starting",
                          dict(status, game_udp=bool(sample["game"]), beacon_udp=bool(sample["beacon"]),
                               capacity_four=capacity == 4, fixed_map=fixed, **current))
        time.sleep(2 if serving else 0.5)
    if control:
        return dict(status, ready=False, child_exited=process.poll() is not None, timed_out=not serving and time.monotonic() >= end)
    return dict(status, ready=False)


def launch(game, save, sdk, *, control_dir=None, reuse=False, private=False, fixed=False, capacity=1):
    """Run only the empty trial. Never start Steam or manage the user's network."""
    control = ServerControl(control_dir) if control_dir is not None else None
    try:
        result = _launch(game, save, sdk, control, reuse, private, fixed, capacity)
    except BaseException as exc:
        if control:
            control.write("failed", {"exception": True, "winerror": getattr(exc, "winerror", None)})
        raise
    if control:
        control.write("stopped" if result.get("stop_requested") else "failed", result)
    return result


def _launch(game, save, sdk, control, reuse, private, fixed=False, capacity=1):
    if type(fixed) is not bool or type(capacity) is not int or capacity not in ((1, 4) if fixed else (1,)):
        raise ValueError("Invalid map or capacity")
    if (reuse or private) and not control:
        raise ValueError("Reuse and private adapter trials require supervision")
    first_caverns = private and not reuse
    if first_caverns and not (fixed and capacity == 4):
        raise ValueError("A fresh private adapter trial requires --caverns --capacity 4")
    checks = dict(reuse=reuse, private=private, first_caverns=first_caverns)
    first = snapshot()
    reasons = blockers(first, **checks)
    if reasons:
        return {"ready": False, "launched": False, "blockers": reasons}
    if not cloud_disabled(game, first, reuse=reuse):
        raise ValueError("BL2 Cloud off not confirmed in one isolated test account")
    profile = ("caverns4" if capacity == 4 else "caverns") if fixed else "empty"
    files, plan = lab.build(game, save, sdk, profile)
    if (game / lab.WIN / "Plugins").exists() or (game / lab.WIN / "ddraw.dll").exists() or (game / "sdk_mods").exists():
        raise ValueError("Requires a clean stock game")
    local = lab.local_disk(Path(os.environ["LOCALAPPDATA"]))
    if not local.is_relative_to(Path.home().resolve()) or local.resolve() != local:
        raise ValueError("Expected private local storage")
    if (reuse or private) and local != LAB_HOME / "AppData/Local":
        raise ValueError("Unexpected lab directory")
    # Keep one reusable base. Only the selected profile's arguments and
    # observer are active when the child starts, including on the first run.
    swap = fixed and (reuse or private)
    original = lab.build(game, save, sdk, "empty")[0] if swap else files
    if reuse:
        trial = reuse_copy(local, original, control, profile_root(first) / "WillowGame/Logs/Launch.log")
    else:
        trial = Path(tempfile.mkdtemp(prefix="bl2-empty-", dir=local))
        if control:
            control.write("copying")
        copy_game(game, trial, original)
    final = snapshot()
    if (blockers(final, **checks, trial=trial) or first["docs"] != final["docs"] or first["steam_pid"] != final["steam_pid"]
            or not cloud_disabled(game, final, reuse=reuse)):
        raise ValueError("Isolation changed during preparation")
    log = profile_root(final) / "WillowGame/Logs/Launch.log"
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("BL2_", "PYTHON"))}
    exe = trial / lab.WIN / "Borderlands2.exe"
    if control and control.stopping():
        return {"ready": False, "launched": False, "stop_requested": True}
    with temporary_sensor(trial, control, original, files) if swap else nullcontext():
        result = supervise(exe, plan["args"], env, log, trial, final, control, game, reuse, private, fixed, capacity)
    return dict(result, launched=True, trial=trial.name)


def supervise(exe, args, env, log, trial, final, control, game, reuse, private, fixed, capacity):
    child = subprocess.Popen([str(exe), *args], cwd=exe.parent, env=env)
    try:
        if control:
            control.pid = child.pid
            control.write("starting")
        result = observe(child, log, trial / "sdk_mods", final["steam_pid"], control=control, game=game,
                         reuse=reuse, private=private, fixed=fixed, capacity=capacity)
        if control and child.poll() is not None:
            result.update(child_exited=True, exit_code=child.returncode)
    finally:
        # Only the BL2 instance just created in this disposable VM. Never
        # terminate Steam, an existing game, a PID from a file, or other users.
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
    if control and not result.get("stop_requested"):
        result.update(failure_details(log, trial / "sdk_mods"))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="action", required=True)
    check = modes.add_parser("check-host", help="Read-only checks, without Steam account settings")
    run = modes.add_parser("run-in-disconnected-vm", help="One disposable copy, no guest, no public network")
    lab.inputs(run)
    run.add_argument("--serve", action="store_true", help="Keep the verified offline child running under supervision")
    run.add_argument("--caverns", action="store_true", help="Fixed Caustic Caverns, with server-side travel guards")
    run.add_argument("--capacity", type=int, choices=(1, 4), default=1, help="Four live slots only in Caverns")
    for mode in (check, run):
        mode.add_argument("--reuse-trial", action="store_true", help="Use an existing BL2Test offline trial")
        mode.add_argument("--private-adapter", action="store_true", help="Require the isolated BL2Test Hyper-V adapter")
    run.add_argument("--control-dir", type=Path, help="New directory under LOCALAPPDATA for status.json and STOP")
    args = cli.parse_args()
    try:
        if args.action == "check-host":
            reasons = blockers(snapshot(), private=args.private_adapter, reuse=args.reuse_trial,
                               first_caverns=args.private_adapter and not args.reuse_trial)
            result = {"launched": False, "blockers": reasons, "cloud_checked": False}
            code = 2 if reasons else 0
        else:
            if args.serve != (args.control_dir is not None):
                cli.error("--serve and --control-dir must be supplied together")
            if args.reuse_trial and not args.serve:
                cli.error("--reuse-trial requires --serve")
            if args.private_adapter and not args.serve:
                cli.error("--private-adapter requires --serve")
            if args.private_adapter and not args.reuse_trial and not (args.caverns and args.capacity == 4):
                cli.error("A fresh --private-adapter trial requires --caverns --capacity 4")
            result = launch(args.game, args.save, args.sdk, control_dir=args.control_dir,
                            reuse=args.reuse_trial, private=args.private_adapter, fixed=args.caverns,
                            capacity=args.capacity)
            code = 0 if result["ready"] or result.get("stop_requested") else 3
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        message = str(error) if type(error) is ValueError else type(error).__name__
        cli.exit(1, f"Trial stopped: {message}\n")
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
