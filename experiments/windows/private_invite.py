"""Inspect cached friend data and gate one native invite. Never persist a recipient."""

if "PrivateSession" not in globals():
    from experiments.windows.private_session import (
        _PRIVATE_OPEN, _PRIVATE_SETTINGS, _private_flags, _private_login, _private_session_state, maybe,
    )


_INVITE_NAMES = ("LocalUserNum", "Friend", "Friends", "Count", "StartingAt", "ReturnValue",
                 "Text", "InviteText", "Message", "InviteMessage", "SessionName", "GameName")
_INVITE_KINDS = ("ByteProperty", "StructProperty", "ArrayProperty", "IntProperty", "BoolProperty",
                 "StrProperty", "NameProperty")
_INVITE_TYPES = ("OnlineFriend", "UniqueNetId", "EOnlineEnumerationReadState")


def _invite_signature(owner, key):
    """Expose only allowlisted declaration labels and parameter flags, never arguments."""
    method = maybe(lambda: getattr(owner, key))
    if not callable(method):
        return None, None, None
    try:
        fn = maybe(lambda: method._func) or maybe(lambda: method.func) or method
        if not str(fn._path_name()).endswith(":" + key):
            return None, None, []
        params = [p for p in fn._properties() if int(p.PropertyFlags) & 128]
        shape = []
        for p in params[:8]:
            name, kind = str(p.Name), str(p.Class.Name)
            nested = maybe(lambda: str(p.Inner.Struct.Name)) or maybe(lambda: str(p.Struct.Name))
            nested = nested or maybe(lambda: str(p.Enum.Name))
            shape.append([name if name in _INVITE_NAMES else "other",
                          kind if kind in _INVITE_KINDS else "other",
                          int(p.PropertyFlags) & (16 | 128 | 256 | 1024),
                          nested if nested in _INVITE_TYPES else None])
        return method, params, shape
    except Exception:
        return None, None, []


def _invite_lookup(params, shape):
    if not params or len(params) not in (3, 5):
        return None
    if (shape[0][:3] != ["LocalUserNum", "ByteProperty", 128]
            or shape[1] != ["Friends", "ArrayProperty", 384, "OnlineFriend"]
            or shape[-1][:2] != ["ReturnValue", "ByteProperty"] or not shape[-1][2] & 1024
            or shape[-1][3] != "EOnlineEnumerationReadState"
            or shape[2:-1] not in ([], [["Count", "IntProperty", 144, None],
                                       ["StartingAt", "IntProperty", 144, None]])):
        return None
    # Match the declared cached identifier type to the native invite parameter.
    inner = params[1].Inner
    if str(inner.Class.Name) != "StructProperty":
        return None
    fields = {str(p.Name): p for p in inner.Struct._properties()}
    if (str(fields["NickName"].Class.Name) == "StrProperty"
            and str(fields["UniqueId"].Class.Name) == "StructProperty"
            and str(fields["UniqueId"].Struct.Name) == "UniqueNetId"):
        return fields["UniqueId"].Struct
    return None


def _invite_sendable(params, shape, declared):
    return (declared is not None and params is not None and len(params) in (3, 4)
            and shape[0][:3] == ["LocalUserNum", "ByteProperty", 128]
            and shape[1] == ["Friend", "StructProperty", 128, "UniqueNetId"]
            and params[1].Struct == declared
            and shape[-1][:2] == ["ReturnValue", "BoolProperty"] and bool(shape[-1][2] & 1024)
            and (len(params) == 3 or (shape[2][0] in ("Text", "InviteText", "Message", "InviteMessage")
                                    and shape[2][1:3] == ["StrProperty", 144])))


def _invite_methods(world, report):
    game = world.Game
    player = maybe(lambda: game.OnlineSub.PlayerInterface) or maybe(lambda: game.PlayerInterface)
    extended = maybe(lambda: game.OnlineSub.PlayerInterfaceEx)
    methods = []
    for role, owner in (("player", player), ("extended", extended)):
        lookup, args, shape = _invite_signature(owner, "GetFriendsList")
        send, send_args, send_shape = _invite_signature(owner, "SendGameInviteToFriend")
        report["api"][role] = dict(lookup=shape, invite=send_shape)
        declared = maybe(lambda: _invite_lookup(args, shape))
        if declared is not None:
            supported = maybe(lambda: _invite_sendable(send_args, send_shape, declared)) is True
            methods.append((lookup, send if supported else None, declared))
    report["lookup_supported"] = bool(methods)
    report["invite_supported"] = any(method[1] is not None for method in methods)
    return next((m for m in methods if m[1] is not None), methods[0] if methods else (None, None, None))


def _invite_recipient(lookup, name, report):
    # GetFriendsList only reads the engine cache. Never refresh it or paginate
    # through filtered results. Fail closed if a partial list cannot be excluded.
    if (not lookup or type(name) is not str or not 1 <= len(name) <= 128
            or not name.isprintable() or not name.strip()):
        return None
    result = lookup(0, [])
    if not isinstance(result, tuple) or len(result) != 2:
        return None
    status, friends = result
    phase = getattr(status, "name", status)
    if phase in ("OERS_NotStarted", "OERS_InProgress", "OERS_Done", "OERS_Failed"):
        report["phase"] = phase
    if phase != "OERS_Done" or not 0 <= len(friends) <= 4096:
        return None
    count = 0
    match = None
    for i in range(len(friends)):
        candidate = friends[i]
        if type(candidate.NickName) is not str:
            return None
        if candidate.NickName == name:
            count += 1
            match = candidate
    report.update(complete=True, matches=min(2, count))
    if count == 1:
        # Keep the original wrapped struct alive for the native call.
        return result, match
    return None


class PrivateInvite:
    """Supply the authorised name in memory only. Neither method writes any files."""

    def __init__(self, session):
        self.session = session

    def _verified(self, world):
        session, game = self.session, world.Game
        if (session.confirmed is not True or session.create is not True or session.requested is None
                or not 0 <= world.TimeSeconds - session.last <= 3
                or str(world._path_name()).split(".")[0].lower() != "interlude_p"
                or int(world.NetMode) != 1 or game.NumPlayers != 0 or game.MaxPlayers != 1
                or len(world.GRI.PRIArray) or len(world.PreparingLevelNames)):
            return False
        player = maybe(lambda: game.OnlineSub.PlayerInterface) or maybe(lambda: game.PlayerInterface)
        interface = maybe(lambda: game.GameInterface) or game.OnlineSub.GameInterface
        key = maybe(lambda: str(game.PlayerReplicationInfoClass.ClassDefaultObject.SessionName))
        key = key if key in ("Game", "GameSession") else "Game"
        status, state, current = _private_session_state(interface, key)
        # A private slot can be visible while creation or startup is still pending.
        return (status == "active" and state == 3 and current == session.requested
                and _private_flags(current) == {**_PRIVATE_SETTINGS, **_PRIVATE_OPEN}
                and _private_login(player) is True)

    def refresh_once(self, world):
        """One native read for the invite dialog. Do not retain the list."""
        report = dict(attempted=False, accepted=False)
        if getattr(self.session, "_friends_read", False):
            return report
        try:
            if not self._verified(world):
                return report
            self.session._friends_read = True
            owner = maybe(lambda: world.Game.OnlineSub.PlayerInterface) or world.Game.PlayerInterface
            read, params, shape = _invite_signature(owner, "ReadFriendsList")
            report["shape"] = shape
            if (not params or len(params) not in (2, 4)
                    or shape[0][:3] != ["LocalUserNum", "ByteProperty", 128]
                    or shape[1:-1] not in ([], [["Count", "IntProperty", 144, None],
                                                ["StartingAt", "IntProperty", 144, None]])
                    or shape[-1][:2] != ["ReturnValue", "BoolProperty"] or not shape[-1][2] & 1024):
                return report
            report["attempted"] = True
            report["accepted"] = read(0) is True
        except Exception:
            report["unavailable"] = True
        return report

    def diagnose(self, world, authorized_name=None):
        report = dict(api={}, lookup_supported=False, invite_supported=False, complete=False)
        try:
            lookup, _, declared = _invite_methods(world, report)
            if authorized_name is not None:
                recipient = _invite_recipient(lookup, authorized_name, report)
                if recipient is not None:
                    report["recipient_type"] = maybe(lambda: recipient[1].UniqueId._type) == declared
        except Exception:
            report["unavailable"] = True
        return report

    def request(self, world, authorized_name, *, explicit=False):
        report = dict(attempted=False, accepted=False)
        if explicit is not True or getattr(self.session, "_invite_consumed", False):
            return report
        # Consume the operator's one-shot request before any SDK call, even on
        # a failure or an ambiguous return. Never retry using another interface.
        self.session._invite_consumed = True
        try:
            if not self._verified(world):
                return report
            report.update(api={}, complete=False)
            lookup, send, declared = _invite_methods(world, report)
            if send is None:
                return report
            recipient = _invite_recipient(lookup, authorized_name, report)
            if recipient is None or not self._verified(world):
                return report
            value = recipient[1].UniqueId
            if maybe(lambda: value._type) != declared:
                return report
            report["attempted"] = True
            report["accepted"] = send(0, value) is True
        except Exception:
            report["unavailable"] = True
        return report
