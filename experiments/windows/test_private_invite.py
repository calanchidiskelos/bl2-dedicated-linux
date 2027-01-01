"""Synthetic bound functions and opaque placeholders. No platform or network access."""

import json
from pathlib import Path
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock, patch

from experiments.windows import private_invite as invite


def _param(name, kind, flags=128, **extra):
    return Record(Name=name, Class=Record(Name=kind), PropertyFlags=flags, **extra)


def _method(name, params, result):
    method = Mock(return_value=result)
    method._func = Record(_path_name=lambda: "Stub:" + name, _properties=lambda: params)
    return method


class PrivateInviteTests(unittest.TestCase):
    def setUp(self):
        self.label = "SYNTHETIC_TARGET"
        self.id_type = Record(Name="UniqueNetId")
        self.fields = [_param("NickName", "StrProperty"), _param("UniqueId", "StructProperty", Struct=self.id_type)]
        friend_type = Record(Name="OnlineFriend", _properties=lambda: self.fields)
        local = _param("LocalUserNum", "ByteProperty")
        self.lookup_args = [local, _param("Friends", "ArrayProperty", 384,
                                         Inner=_param("Inner", "StructProperty", Struct=friend_type)),
                            _param("Count", "IntProperty", 144), _param("StartingAt", "IntProperty", 144),
                            _param("ReturnValue", "ByteProperty", 1408, Enum=Record(Name="EOnlineEnumerationReadState"))]
        self.send_args = [local, _param("Friend", "StructProperty", Struct=self.id_type),
                          _param("Text", "StrProperty", 144), _param("ReturnValue", "BoolProperty", 1408)]
        self.target = Record(NickName=self.label, UniqueId=Record(_type=self.id_type))
        self.friends = [Record(NickName=self.label.lower(), UniqueId=object()), self.target]
        self.lookup = _method("GetFriendsList", self.lookup_args, (Record(name="OERS_Done"), self.friends))
        self.send = _method("SendGameInviteToFriend", self.send_args, True)
        self.extended = _method("SendGameInviteToFriend", self.send_args, True)
        self.player = Record(GetFriendsList=self.lookup, SendGameInviteToFriend=self.send,
                             ReadFriendsList=Mock(), GetLoginStatus=lambda user: Record(name="LS_LoggedIn"))
        online = Record(PlayerInterface=self.player, PlayerInterfaceEx=Record(SendGameInviteToFriend=self.extended))
        self.settings = Record(**invite._PRIVATE_SETTINGS, **invite._PRIVATE_OPEN)
        self.interface = Record(GetGameSettings=Mock(return_value=self.settings), GetGameSessionState=lambda k: 3)
        self.game = Record(OnlineSub=online, GameInterface=self.interface, NumPlayers=0, MaxPlayers=1)
        self.world = Record(Game=self.game, GRI=Record(PRIArray=[]), NetMode=1, TimeSeconds=41,
                            PreparingLevelNames=[], _path_name=lambda: "Interlude_P.TheWorld")
        self.session = Record(create=True, confirmed=True, requested=self.settings, last=40)
        self.probe = invite.PrivateInvite(self.session)

    def tearDown(self):
        self.player.ReadFriendsList.assert_not_called()
        self.extended.assert_not_called()

    def test_metadata_only_does_not_read_friends_or_invoke_any_invite(self):
        report = self.probe.diagnose(self.world)
        self.assertTrue(report["lookup_supported"] and report["invite_supported"])
        self.assertFalse(report["complete"])
        self.assertEqual(report["api"]["player"]["invite"][1][3], "UniqueNetId")
        self.lookup.assert_not_called()
        self.send.assert_not_called()

    def test_single_directory_refresh_requires_confirmed_in_progress_session(self):
        read = _method("ReadFriendsList", [self.lookup_args[0], *self.lookup_args[2:4], self.send_args[-1]], True)
        with patch.object(self.player, "ReadFriendsList", read):
            self.session.confirmed = False
            self.session.slot_reads = 2
            del self.interface.GetGameSessionState
            self.settings.GameState = 0
            self.assertFalse(self.probe.refresh_once(self.world)["attempted"])
            self.session.confirmed = True
            self.settings.GameState = 1
            self.assertFalse(self.probe.refresh_once(self.world)["attempted"])
            self.settings.GameState = 3
            self.assertTrue(self.probe.refresh_once(self.world)["accepted"])
            self.assertFalse(self.probe.refresh_once(self.world)["attempted"])
            read.assert_called_once_with(0)
            self.send.assert_not_called()

    def test_slot_readbacks_never_replace_confirmation_and_in_progress_state(self):
        for getter in ("GetGameSessionState", "GetGameState", None):
            for state in (None, 0, 1, 2, 3, 4, 5):
                for confirmed in (False, True):
                    if confirmed and state == 3:
                        continue
                    with self.subTest(getter=getter, state=state, confirmed=confirmed):
                        api = Record(GetGameSettings=self.interface.GetGameSettings)
                        if getter:
                            setattr(api, getter, Mock(return_value=state))
                        self.settings.GameState = 3 if getter else state
                        session = Record(**vars(self.session), slot_reads=20)
                        session.confirmed = confirmed
                        with patch.object(self.game, "GameInterface", api):
                            result = invite.PrivateInvite(session).request(self.world, self.label, explicit=True)
                        self.assertFalse(result["attempted"])
        self.lookup.assert_not_called()
        self.send.assert_not_called()

    def test_invite_rechecks_in_progress_state_after_lookup(self):
        self.interface.GetGameSessionState = Mock(side_effect=[3, 1])
        self.assertFalse(self.probe.request(self.world, self.label, explicit=True)["attempted"])
        self.lookup.assert_called_once()
        self.send.assert_not_called()

    def test_diagnose_returns_counts_not_contacts(self):
        result = self.probe.diagnose(self.world, self.label)
        self.assertEqual(result["matches"], 1)
        self.assertTrue(result["complete"])
        self.assertNotIn(self.label.lower(), json.dumps(result).lower())
        self.lookup.assert_called_once_with(0, [])
        self.send.assert_not_called()

    def test_native_call_is_explicit_single_and_uses_opaque_record_only(self):
        for value in (False, 1, "true", None):
            self.probe.request(self.world, self.label, explicit=value)
        self.lookup.assert_not_called()
        result = self.probe.request(self.world, self.label, explicit=True)
        self.assertTrue(result["attempted"] and result["accepted"])
        self.assertNotIn(self.label, json.dumps(result))
        self.interface.GetGameSettings.assert_called_with("Game")
        self.assertIs(self.send.call_args.args[1], self.target.UniqueId)
        invite.PrivateInvite(self.session).request(self.world, self.label, explicit=True)
        self.send.assert_called_once_with(0, self.target.UniqueId)

    def test_ambiguity_absence_or_incomplete_list_consumes_request(self):
        complete = self.lookup.return_value
        for result in ((Record(name="OERS_Done"), [self.target, self.target]),
                       ("OERS_Done", self.friends[:1]), ("OERS_InProgress", self.friends),
                       ("OERS_Done", [self.target, Record()]), (2, self.friends), None):
            self.lookup.return_value = result
            session = Record(**vars(self.session))
            probe = invite.PrivateInvite(session)
            self.assertFalse(probe.request(self.world, self.label, explicit=True)["attempted"])
            self.lookup.return_value = complete
            probe.request(self.world, self.label, explicit=True)
        self.send.assert_not_called()

    def test_missing_or_mismatched_runtime_type_is_not_used(self):
        for value in (None, {}, "SYNTHETIC", Record(_type=Record(Name="Other"))):
            with patch.object(self.target, "UniqueId", value):
                probe = invite.PrivateInvite(Record(**vars(self.session)))
                self.assertFalse(probe.request(self.world, self.label, explicit=True)["attempted"])
        self.send.assert_not_called()

    def test_stale_session_wrong_visibility_or_unverified_login(self):
        for obj, key, value in ((self.session, "confirmed", False), (self.session, "last", 35),
                                (self.session, "create", False), (self.settings, "bShouldAdvertise", True),
                                (self.settings, "NumOpenPrivateConnections", 0), (self.game, "NumPlayers", 1),
                                (self.player, "GetLoginStatus", lambda user: None)):
            with self.subTest(key=key), patch.object(obj, key, value):
                probe = invite.PrivateInvite(Record(**vars(self.session)))
                self.assertFalse(probe.request(self.world, self.label, explicit=True)["attempted"])
        self.lookup.assert_not_called()
        self.send.assert_not_called()

    def test_recheck_after_lookup_and_no_retry_on_uncertain_send(self):
        self.interface.GetGameSettings.side_effect = [self.settings, None]
        probe = invite.PrivateInvite(Record(**vars(self.session)))
        self.assertFalse(probe.request(self.world, self.label, explicit=True)["attempted"])
        self.interface.GetGameSettings.side_effect = None
        self.send.side_effect = RuntimeError(self.label)
        result = self.probe.request(self.world, self.label, explicit=True)
        self.assertTrue(result["attempted"])
        self.assertFalse(result["accepted"])
        self.assertNotIn(self.label, json.dumps(result))
        self.probe.request(self.world, self.label, explicit=True)
        self.send.assert_called_once()

    def test_unknown_signatures_are_sanitized_and_not_called(self):
        for obj, key, value in ((self.lookup_args[1], "PropertyFlags", 128),
                                (self.lookup_args[2], "PropertyFlags", 128),
                                (self.send_args[1], "Struct", Record(Name="Other")),
                                (self.send_args[2], "Name", self.label),
                                (self.send_args[2], "PropertyFlags", 128),
                                (self.send_args[-1].Class, "Name", "IntProperty")):
            with patch.object(obj, key, value):
                probe = invite.PrivateInvite(Record(**vars(self.session)))
                result = probe.request(self.world, self.label, explicit=True)
                self.assertFalse(result["attempted"])
                self.assertNotIn(self.label, json.dumps(result))
        self.lookup.assert_not_called()
        self.send.assert_not_called()

    def test_assembled_sdk_namespace(self):
        context = dict(PrivateSession=object, maybe=invite.maybe)
        exec(Path(invite.__file__).read_text(encoding="utf-8"), context)
        result = context["PrivateInvite"](self.session).diagnose(self.world, self.label)
        self.assertEqual(result["matches"], 1)
        self.send.assert_not_called()
