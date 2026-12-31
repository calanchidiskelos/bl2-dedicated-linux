"""Local BL2 guest for lan_peer.py. Run only inside the second Steam netns.

The server controls map changes. Keep one stream for the two automatic
rejoins. If the server *subsequently* announces a fresh recovery listener,
run again with --recovery for a single manual search without map changes.
Alternatively, --resume-trial keeps the same stream and enables one fresh
manual search per leg, strictly on the isolated server's verified signal.
Only --selection-recovery accepts the verified selection state (2/2).
"""
import argparse
from collections import deque
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import select
import socket
import stat
import struct
import time


LOOP = '127.0.0.1'
GAME = (LOOP, 7777)
SEARCH = ('255.255.255.255', 14001)
READY = b'BL2LAN01'
LAN = 0x8000
MAX_PACKET = 4096


def emit(event, **fields):
    print(json.dumps(dict(event=event, **fields)), flush=True)


def guest_ips(host_net, guest_net):
    current = os.stat('/proc/self/ns/net').st_ino
    names = {name for _, name in socket.if_nameindex()}
    if (os.getuid() != 1000 or os.geteuid() != 1000 or host_net <= 0
            or current == host_net or current != guest_net
            or names not in ({'lo'}, {'lo', 'tap0'})):
        raise ValueError('namespace')
    ips = {LOOP}
    if 'tap0' in names:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            data = fcntl.ioctl(probe, 0x8915, struct.pack('256s', b'tap0'))  # SIOCGIFADDR
        ip = socket.inet_ntoa(data[20:24])
        if ip != '10.0.2.100':
            raise ValueError('tap')
        ips.add(ip)
    return ips


def connect(conn, path):
    if not path.is_absolute() or path.name != 'guest.sock':
        raise ValueError('path')
    # Pin the private directory and support workspace paths longer than sun_path.
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(directory)
        node = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        if (parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700
                or node.st_uid != os.getuid() or not stat.S_ISSOCK(node.st_mode)):
            raise ValueError('socket')
        conn.settimeout(3)
        conn.connect(f'/proc/self/fd/{directory}/guest.sock')
    finally:
        os.close(directory)
    _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise ValueError('peer')
    marker = bytearray()
    while len(marker) < len(READY):
        data = conn.recv(len(READY) - len(marker))
        if not data:
            raise ValueError('eof_ready')
        marker.extend(data)
    if marker != READY:
        raise ValueError('marker')


def local_ports(*ports, sample=None):
    """Only candidate guest ports. Never inspect a process, account or payload."""
    found = {}
    stats = None
    with open('/proc/net/udp', encoding='ascii') as table:
        next(table, None)
        for line in table:
            cols = line.split()
            addr, value = cols[1].split(':')
            port = int(value, 16)
            if port not in ports or addr not in ('00000000', '0100007F'):
                continue
            # An ambiguous port is neither a valid candidate nor absent.
            found[port] = int(cols[9]) if port not in found and int(cols[7]) == os.getuid() else 0
            if sample and sample.peer == (port, found[port]) and len(cols) >= 13:
                stats = int(cols[4].split(':')[1], 16), int(cols[12])
    if stats and found.get(sample.peer[0]) == sample.peer[1]:
        sample.rx_level = stats[0]
        sample.rx_peak = max(sample.rx_peak, stats[0])
        inode = sample.peer[1]
        previous = sample.udp_drops.get(inode)
        sample.udp_drops[inode] = stats[1]
        # Same monotonic clock as guest_travel.jsonl. The first reading
        # includes any losses before the first poll of this socket.
        if sample.trial and stats[1] != previous:
            emit('udp_sample', wall=round(time.monotonic(), 3),
                 leg=sample.changes, manual=sample.changes in sample.used,
                 queue_bytes=stats[0], total=stats[1],
                 delta=None if previous is None or previous > stats[1] else stats[1]-previous)
    return found


class Trial:
    """Use only fresh events appended to this run's private travel record."""
    def __init__(self, path, *, selection_recovery=False):
        if type(selection_recovery) is not bool:
            raise ValueError('selection_recovery')
        self.selection_recovery = selection_recovery
        if not path.is_absolute() or path.parts[-2:] != ('observer', 'guest_travel.jsonl'):
            raise ValueError('observer_path')
        self.path = path
        self.identity = None
        self.snapshot = b''
        self.ready = set()
        self.stable = set()
        self.read(0)

    def valid_state(self, row):
        fields = ('game_state', 'gri_state')
        if row.get('selection_verified', False) is not self.selection_recovery:
            return False
        # Older observers omit both state fields. Never accept these records
        # for selection recovery, nor accept only half of a state pair.
        if not self.selection_recovery and not any(k in row for k in fields):
            return True
        expected = 2 if self.selection_recovery else 4
        return all(type(row.get(k)) is int and row[k] == expected for k in fields)

    def read(self, leg):
        parent = self.path.parent.lstat()
        if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid()
                or stat.S_IMODE(parent.st_mode) != 0o700):
            raise ValueError('observer_directory')
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as fp:
            info = os.fstat(fp.fileno())
            identity = (info.st_dev, info.st_ino)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o022 or not 0 < info.st_size <= 524288
                    or self.identity not in (None, identity)):
                raise ValueError('observer_file')
            data = fp.read(524289)
        if len(data) > 524288 or not data.startswith(self.snapshot) or not data.endswith(b'\n'):
            raise ValueError('observer_changed')
        for line in data[len(self.snapshot):].splitlines():
            row = json.loads(line)
            if (type(row) is not dict or type(row.get('event')) is not str
                    or row['event'] == 'failed' or 'error' in row):
                raise ValueError('observer_event')
            if row['event'] not in ('manual_ready', 'stable'):
                continue
            n = row.get('leg')
            if type(n) is not int or n not in (1, 2) or n > leg:
                raise ValueError('observer_leg')
            if row['event'] == 'stable':
                self.stable.add(n)
                continue
            if (n != leg or n in self.ready or n in self.stable
                    or row.get('verified') is not True
                    or not self.valid_state(row)
                    or any(type(row.get(k)) is not int or row[k] != 0 for k in ('local', 'players'))
                    or str(row.get('world')).lower() != ('sanctuaryair_p', 'interlude_p')[n-1]):
                raise ValueError('manual_ready')
            self.ready.add(n)
        self.snapshot, self.identity = data, identity
        if leg in self.stable:
            return 'stable'
        return 'ready' if leg in self.ready else 'wait'


def frame(channel, data):
    if not 0 < len(data) <= MAX_PACKET:
        raise ValueError('size')
    return (len(data) | channel).to_bytes(2, 'big') + data


def frames(buf):
    while len(buf) >= 2:
        header = int.from_bytes(buf[:2], 'big')
        length = header & ~LAN
        if not 0 < length <= MAX_PACKET:
            raise ValueError('size')
        if len(buf) < length+2:
            break
        payload = bytes(buf[2:length+2])
        del buf[:length+2]
        yield header & LAN, payload


class GuestPacer:
    """A bounded queue for only the current game's inbound UDP. No retries."""
    LIMIT = 512
    INTERVAL = .005
    TTL = 3
    HIGH = 96 * 1024

    def __init__(self, session):
        self.session = session
        self.queue = deque()
        self.due = 0
        self.peak = self.forwarded = self.queued = self.pressure = 0
        self.max_wait = 0

    def clear(self, reason):
        while self.queue:
            self.queue.popleft()
            self.session.discard(reason)
        self.due = 0

    def append(self, data, now):
        if len(self.queue) >= self.LIMIT:
            self.session.discard('pace_full')
            return
        self.queue.append((self.session.peer, now, data))
        self.queued += 1
        self.peak = max(self.peak, len(self.queue))

    def wait(self, now):
        return min(.25, max(0, self.due-now)) if self.queue else .25

    def pump(self, game, deadline):
        now = time.monotonic()
        if not self.queue or now < self.due:
            return
        s = self.session
        if now >= deadline or s.absent or self.queue[0][0] != s.peer:
            self.clear('pace_stop' if now >= deadline else 'pace_stale')
            return
        port, inode = s.peer
        s.rx_level = 0
        if local_ports(port, sample=s).get(port) != inode:
            self.clear('pace_stale')
            s.next_check = 0
            return
        now = time.monotonic()
        if now >= deadline:
            self.clear('pace_stop')
            return
        while self.queue and now-self.queue[0][1] >= self.TTL:
            self.queue.popleft()
            s.discard('pace_expired')
        if not self.queue:
            return
        if s.rx_level >= self.HIGH:
            self.pressure += 1
            self.due = now + self.INTERVAL
            return
        peer, arrival, data = self.queue.popleft()
        if peer != s.peer:
            s.discard('pace_stale')
            self.clear('pace_stale')
            return
        try:
            game.sendto(data, (LOOP, port))
        except BlockingIOError:
            s.discard('pace_blocked')
        else:
            s.received += 1
            self.forwarded += 1
            self.max_wait = max(self.max_wait, now-arrival)
        # No accrued credit or catch-up burst after a scheduler pause.
        self.due = time.monotonic() + self.INTERVAL

    def close(self):
        self.clear('pace_stop')
        emit('paced_summary', queued=self.queued, sent=self.forwarded, peak=self.peak,
             max_wait_ms=round(self.max_wait*1000), pressure_checks=self.pressure)


class Session:
    def __init__(self, recovery, slow_load=False, trial=None, *, paced_guest=False):
        if trial and recovery:
            raise ValueError('incompatible_recovery')
        if paced_guest and getattr(trial, 'selection_recovery', False) is not True:
            raise ValueError('paced_guest')
        self.pacer = GuestPacer(self) if paced_guest else None
        self.trial = trial
        self.used = set()
        self.wait_until = None
        self.manual = False
        self.rx_peak = 0
        self.rx_level = 0
        self.udp_drops = {}
        self.limit = 0 if recovery else 2
        self.window = 120 if slow_load else 40
        self.changes = self.sent = self.received = self.dropped = 0
        self.discards = {}
        self.before = (0, 0)
        self.peer = None
        self.absent = False
        self.last_send = self.next_check = 0

    def discard(self, reason):
        self.dropped += 1
        if self.trial:
            stage = 'gap' if self.absent else 'manual' if self.changes in self.used else 'automatic'
            key = f'{self.changes}/{stage}/{reason}'
            self.discards[key] = self.discards.get(key, 0) + 1

    def can_change(self, now):
        return (self.changes < self.limit and now < self.last_send + self.window
                and self.exchanged())

    def exchanged(self):
        return self.sent > self.before[0] and self.received > self.before[1]

    def active(self, now):
        if self.peer and now >= self.next_check and not self.absent:
            self.next_check = now + .25
            port, inode = self.peer
            if local_ports(port, sample=self).get(port) != inode:
                self.absent = True
                if self.pacer:
                    self.pacer.clear('pace_stale')
                emit('port_closed', changes=self.changes)
                if self.trial and self.changes in (1, 2) and self.changes not in self.used and self.exchanged():
                    self.wait_until = now + 75
                    self.next_check = now
        if self.wait_until is not None:
            if now >= self.wait_until:
                return False
            if now >= self.next_check:
                self.next_check = now + .25
                status = self.trial.read(self.changes)
                if status == 'stable':
                    self.wait_until = None
                elif status == 'ready':
                    self.manual = True
                    self.used.add(self.changes)
                    self.wait_until = None
            if self.wait_until is not None:
                return True
        if self.manual:
            return True
        return not self.absent or self.can_change(now)

    def accept(self, addr, now):
        ip, port = addr
        if ip != LOOP or not 1 <= port <= 65535 or port in (GAME[1], SEARCH[1]):
            return False
        if self.peer and port == self.peer[0] and not self.absent:
            return True
        if self.wait_until is not None or (self.peer and not self.manual and not self.can_change(now)):
            return False
        found = local_ports(port, self.peer[0] if self.peer else port)
        inode = found.get(port)
        if not inode:
            return False
        if self.peer:
            old, previous = self.peer
            if (old != port and old in found) or inode == previous or (self.manual and old == port):
                return False
            if self.pacer:
                self.pacer.clear('pace_stale')
            self.wait_until = None
            self.before = self.sent, self.received
            if self.manual:
                self.manual = False
                emit('manual_game', leg=self.changes)
            else:
                self.changes += 1
                emit('handoff', changes=self.changes)
        else:
            emit('game')
        self.absent = False
        self.peer = (port, inode)
        self.next_check = now + .25
        return True


def relay(conn, beacon, game, ips, session, seconds):
    with ExitStack() as extra:
        if session.pacer:
            game.setblocking(False)
            extra.callback(session.pacer.close)
            emit('paced_guest', pps=round(1/session.pacer.INTERVAL), capacity=session.pacer.LIMIT,
                 ttl=session.pacer.TTL, high_bytes=session.pacer.HIGH)
        return _relay(conn, beacon, game, ips, session, seconds, extra)


def bind_search(beacon):
    beacon.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    beacon.bind(SEARCH)
    beacon.settimeout(1)


def _relay(conn, beacon, game, ips, session, seconds, extra):
    start = last = time.monotonic()
    deadline = start + seconds
    query = None
    searches = 0
    answered = discard_first = False
    buf = bytearray()
    emit('ready', recovery=session.limit == 0)
    while (now := time.monotonic()) < deadline:
        if not session.active(now):
            return 'client_closed'
        if session.manual and searches != session.changes:
            beacon = extra.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            bind_search(beacon)
            searches = session.changes
            query, answered, discard_first = None, False, bool(buf)
            last = now
            emit('manual_ready', leg=searches)
        if session.wait_until is None and now-last >= (max(90,session.window) if answered else 180):
            return 'idle'
        readers = [conn, game] if query else [conn, beacon, game]
        wait = session.pacer.wait(now) if session.pacer else .25
        ready, _, _ = select.select(readers, [], [], wait)
        now = time.monotonic()
        if session.pacer and now >= deadline:
            return 'deadline'
        # A datagram already waiting at the time of discovery cannot belong
        # to a client joining *after* that reply, even in the same select batch.
        eligible = answered
        if conn in ready:
            block = conn.recv(16384)
            if not block:
                if buf:
                    raise ValueError('truncated')
                return 'server_closed'
            buf.extend(block)
            for channel, data in frames(buf):
                if discard_first:
                    discard_first = False
                    session.discard('old_frame')
                elif channel and query and not answered:
                    port, inode = query
                    if local_ports(port).get(port) != inode:
                        return 'search_closed'
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reply:
                        reply.bind((LOOP, 0))
                        reply.sendto(data, (LOOP, port))
                    answered = True
                    last = now
                    emit('answer')
                elif not channel and session.peer and not session.absent:
                    if session.pacer:
                        session.pacer.append(data, now)
                    else:
                        game.sendto(data, (LOOP, session.peer[0]))
                        session.received += 1
                    last = now
                else:
                    session.discard('no_recipient')
        if beacon in ready:
            data, (ip, port) = beacon.recvfrom(MAX_PACKET+1)
            if ip in ips and 0 < len(data) <= MAX_PACKET and 0 < port <= 65535 and port != GAME[1]:
                inode = local_ports(port).get(port)
                if inode:
                    query = (port, inode)
                    beacon.close()
                    conn.sendall(frame(LAN, data))
                    emit('query')
        if game in ready:
            try:
                data, addr = game.recvfrom(MAX_PACKET+1)
            except BlockingIOError:
                if not session.pacer:
                    raise
                continue
            previous = session.peer
            if not eligible or not 0 < len(data) <= MAX_PACKET or not session.accept(addr, now):
                session.discard('rejected_datagram')
                continue
            if session.peer != previous:
                # Never complete an old split frame into a new guest socket.
                discard_first = bool(buf)
            conn.sendall(frame(0, data))
            if session.sent and now-session.last_send>=5:
                # Socket replacement includes menu/travel time. Neither kind
                # of silence imposes a delay or changes the traffic deadline.
                event = 'client_gap'
                if (previous != session.peer and session.trial
                        and getattr(session.trial, 'selection_recovery', False) is True):
                    event = 'client_transition_gap'
                emit(event, seconds=round(now-session.last_send,2), changes=session.changes,
                     wall=round(now,3), manual=session.changes in session.used)
            session.sent += 1
            session.last_send = last = now
        if session.pacer:
            session.pacer.pump(game, deadline)
    return 'deadline'


def run(args):
    ips = guest_ips(args.host_net, args.guest_net)
    local_ports(SEARCH[1])  # Fail before consuming a single-use server session.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as game, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as beacon, \
            socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        # Wine's menu already has a wildcard listener. Match only local join traffic.
        game.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        game.bind(GAME)
        bind_search(beacon)
        game.settimeout(1)
        if args.check:
            emit('check_ok')
            return
        trial = Trial(args.resume_trial, selection_recovery=args.selection_recovery) if args.resume_trial else None
        session = Session(args.recovery, args.slow_load, trial, paced_guest=args.paced_guest)
        connect(conn, args.socket)
        reason = 'error'
        try:
            reason = relay(conn, beacon, game, ips, session, args.seconds)
        finally:
            if session.trial and session.discards:
                emit('relay_discards', counts=session.discards)
            emit('closed', reason=reason, changes=session.changes, sent=session.sent,
                 received=session.received, dropped=session.dropped,
                 rx_queue_peak=session.rx_peak, udp_drops=sum(session.udp_drops.values()))


def parse_options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--host-net', type=int, required=True)
    parser.add_argument('--guest-net', type=int, required=True)
    parser.add_argument('--socket', type=Path, default=Path('/run/bl2-peer/guest.sock'))
    parser.add_argument('--seconds', default=1200, type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--recovery', action='store_true')
    mode.add_argument('--resume-trial', type=Path, help='Private observer/guest_travel.jsonl')
    parser.add_argument('--selection-recovery', action='store_true',
                        help='Require verified selection state 2/2 for --resume-trial')
    parser.add_argument('--paced-guest', action='store_true',
                        help='Pace only game replies to this selection-recovery guest')
    parser.add_argument('--slow-load', action='store_true')
    parser.add_argument('--check', action='store_true', help='Check namespace and binds only')
    options = parser.parse_args(argv)
    if options.selection_recovery and not options.resume_trial:
        parser.error('--selection-recovery requires --resume-trial')
    if options.paced_guest and (not options.selection_recovery or options.check):
        parser.error('--paced-guest requires a live --selection-recovery trial')
    maximum = 1600 if options.resume_trial else 1290
    if not 1 <= options.seconds <= maximum:
        parser.error(f'seconds must be between 1 and {maximum}')
    return options


if __name__ == '__main__':
    options = parse_options()
    try:
        run(options)
    except (ValueError, OSError) as exc:
        emit('error', kind=type(exc).__name__, errno=getattr(exc, 'errno', None),
             reason=str(exc) if type(exc) is ValueError else None)
        raise SystemExit(1)
