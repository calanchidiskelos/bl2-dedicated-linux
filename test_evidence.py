"""Offline evidence checks using synthetic log lines and game observations."""
import unittest

from evidence import assess, content_enumerated, exit_status, lan_ready


class DiscoveryEvidence(unittest.TestCase):
    def setUp(self):
        self.row=dict(status='active',lan_state=1,lan_port=14001,settings_type='WillowOnlineGameSettings',
                      flags=dict(bIsLanMatch=1,bIsDedicated=1,bShouldAdvertise=1,bAllowJoinInProgress=1,
                      NumPublicConnections=1, NumPrivateConnections=0, NumOpenPublicConnections=1))

    def test_live_session(self):
        self.assertTrue(lan_ready([self.row],3.1))
        for seconds in (0,2.9,float('nan')):
            self.assertFalse(lan_ready([self.row],seconds))
        for invalid in (None,{},dict(action='returned',accepted=True),dict(self.row,lan_state=0),
                        dict(self.row,lan_port=7777),dict(self.row,settings_type=None)):
            self.assertFalse(lan_ready([self.row,invalid],4))
        for k in self.row['flags']:
            self.assertFalse(lan_ready([dict(self.row,flags=dict(self.row['flags'],**{k:2}))],4))

    def test_missing_beacon_never_counts_as_success(self):
        self.assertEqual(exit_status(dict(dedicated=True,lan_ready=False,one_peer=False),True),6)
        self.assertEqual(exit_status(dict(dedicated=True,lan_ready=True,one_peer=False),True),5)

    def test_require_complete_enumeration_with_active_session(self):
        manager={'bDlcEnumOutstanding':False}
        bundles={'count':21}
        row=dict(status='active',content=dict(
            WillowDownloadableContentManager=dict(fields=manager),
            DownloadableContentEnumerator=dict(fields=dict(NamedDLCCompatibilityBundles=bundles))))
        self.assertTrue(content_enumerated([row, self.row]))
        for invalid in [[],[None],[dict(content=None)],[self.row],
                        [row,dict(row,status='absent')],[row,dict(content={})]]:
            self.assertFalse(content_enumerated(invalid))
        for count in (0,20,22):
            bundles['count']=count
            self.assertFalse(content_enumerated([row]))
        bundles['count']=21
        manager['bDlcEnumOutstanding']=True
        self.assertFalse(content_enumerated([row]))


MENU = "[0008.31] Log: Bringing World menumap.TheWorld up for play (30)\n"
MAP = "[0020.02] Log: Bringing World Interlude_P.TheWorld up for play (30)\n"
LOGIN = "WillowGame.WillowCoopGameInfo:PostLogin"


def sample(seconds, **updates):
    row = dict(net=1, local=0, players=0, level="Interlude_P", world="Interlude_P",
               game="WillowCoopGameInfo", seconds=seconds, limit=1,
               event="Engine.GameInfo:Timer")
    row.update(updates)
    return row


def idle():
    return [sample(1.5), sample(13.5)]


def connected():
    return idle() + [sample(15.0, players=1, event=LOGIN), sample(16.0, players=1)]


class EvidenceTests(unittest.TestCase):
    def check_result(self, log, rows, udp_seconds, world, dedicated, one_peer):
        result = assess(log, rows, udp_seconds)
        self.assertEqual(result["world"], world)
        self.assertIs(result["dedicated"], dedicated)
        self.assertIs(result["one_peer"], one_peer)

    def test_idle_dedicated_at_udp_threshold(self):
        self.check_result(MENU + MAP, idle(), 10.0, "interlude_p", True, False)

    def test_guest_required_prelogin_without_error_is_not_an_entry(self):
        rows = idle() + [sample(16.0, event='Engine.GameInfo:PreLogin', prelogin_error=False)]
        result = assess(MAP, rows, 130)
        self.assertEqual(exit_status(result, True), 5)
        self.assertEqual(exit_status(result, False), 0)
        self.assertEqual(exit_status(assess(MENU, rows, 130), True), 3)
        self.assertEqual(exit_status(assess(MAP, connected(), 130), True), 0)

    def test_one_peer_after_empty_server_and_postlogin(self):
        self.check_result(MAP, connected(), 20.0, "interlude_p", True, True)

    def test_menu_is_last_playable_world(self):
        self.check_result(MAP + MENU, connected(), 20.0, "menumap", False, False)

    def test_launch_arguments_and_load_request_are_not_world_start(self):
        request = ("[0000.05] Log: Command line: server Interlude_P?dedicated=true\n"
                   "[0000.10] Log: LoadMap: Interlude_P\n")
        for log in ("", request):
            with self.subTest(log=log):
                self.check_result(log, connected(), 20.0, None, False, False)

    def test_short_lived_socket_cannot_confirm_either_claim(self):
        for duration in (0, 9.99):
            with self.subTest(duration=duration):
                self.check_result(MAP, connected(), duration, "interlude_p", False, False)

    def test_no_live_progress(self):
        for times in ((), (3.0,), (3.0, 3.0), (3.0, 1.0)):
            with self.subTest(times=times):
                self.check_result(MAP, [sample(t) for t in times], 20.0,
                                  "interlude_p", False, False)

    def test_incompatible_game_observations(self):
        for changes in ({"net": 0}, {"net": 2}, {"net": 3}, {"local": 1},
                        {"limit": 4}, {"level": "MenuMap"}, {"world": "MenuMap"}):
            with self.subTest(changes=changes):
                rows = [dict(row, **changes) for row in connected()]
                self.check_result(MAP, rows, 20.0, "interlude_p", False, False)

    def test_only_one_matching_observation(self):
        rows = [sample(1.5, net=2), sample(13.5)]
        self.check_result(MAP, rows, 20.0, "interlude_p", False, False)

    def test_never_observed_empty(self):
        rows = [sample(1.5, players=1, event=LOGIN), sample(13.5, players=1)]
        self.check_result(MAP, rows, 20.0, "interlude_p", False, False)

    def test_player_count_alone_does_not_confirm_peer(self):
        rows = idle() + [sample(15.0, players=1), sample(16.0, players=1)]
        self.check_result(MAP, rows, 20.0, "interlude_p", True, False)

    def test_postlogin_without_player_is_not_a_peer(self):
        rows = idle() + [sample(15.0, event=LOGIN)]
        self.check_result(MAP, rows, 20.0, "interlude_p", True, False)

    def test_postlogin_before_empty_state_is_not_a_join(self):
        rows = [sample(0.5, players=1, event=LOGIN)] + idle()
        self.check_result(MAP, rows, 20.0, "interlude_p", True, False)


LOADER = "[0025.12] Log: Bringing World Loader.TheWorld up for play (30)\n"
SHUTDOWN = "[0045.12] Log: appShutdownAfterError\n"


def loader_rows(rows, level="Glacial_P"):
    return [dict(row, world="Loader", level=level) for row in rows]


class LoaderEvidenceTests(unittest.TestCase):
    def check_flags(self, rows, dedicated, one_peer, *, log=LOADER, target="Glacial_P"):
        result = assess(log, rows, 20.0, target=target)
        self.assertIs(result["dedicated"], dedicated)
        self.assertIs(result["one_peer"], one_peer)

    def test_committed_target_after_loader_initialization(self):
        start = sample(0.5, world="Loader", level=None)
        self.check_flags([start] + loader_rows(connected()), True, True, log=MENU + LOADER)

    def test_default_target_can_load_under_loader(self):
        result = assess(LOADER, loader_rows(idle(), "Interlude_P"), 20.0)
        self.assertIs(result["dedicated"], True)
        self.assertIs(result["one_peer"], False)

    def test_loader_without_a_committed_map(self):
        for rows in ([], loader_rows(connected(), None), loader_rows(connected(), "Loader")):
            with self.subTest(rows=rows):
                self.check_flags(rows, False, False)

    def test_placeholders_cannot_be_targets(self):
        for target in ("Loader", "MenuMap"):
            with self.subTest(target=target):
                self.check_flags(loader_rows(connected(), target), False, False, target=target)

    def test_loader_requires_matching_world_level_and_netmode(self):
        for changes in ({"world": "MenuMap"}, {"level": "Interlude_P"}, {"net": 2}):
            with self.subTest(changes=changes):
                rows = [dict(row, **changes) for row in loader_rows(connected())]
                self.check_flags(rows, False, False)

    def test_pending_level_at_end_invalidates_earlier_play(self):
        final = sample(17.0, world="Loader", level=None)
        self.check_flags(loader_rows(connected()) + [final], False, False)

    def test_map_change_in_progress_cannot_confirm_play(self):
        rows = loader_rows(connected())
        rows[-1]["loading"] = 1
        self.check_flags(rows, False, False)

    def test_shutdown_invalidates_play_and_login(self):
        self.check_flags(loader_rows(connected()), False, False, log=LOADER + SHUTDOWN)
        self.check_flags(connected(), False, False, log=MAP + SHUTDOWN, target="Interlude_P")

    def test_previous_level_cannot_supply_second_sample(self):
        rows = loader_rows(connected()) + loader_rows([sample(17.0)], "Interlude_P")
        self.check_flags(rows + loader_rows([sample(18.0)]), False, False)

    def test_previous_level_cannot_supply_login(self):
        rows = loader_rows(connected(), "Interlude_P")
        rows += loader_rows([sample(17.0), sample(18.0, players=1)])
        self.check_flags(rows, True, False)

    def test_direct_server_travel_reaches_the_world_without_loader(self):
        log = MENU + "[0009.49] Log: Bringing World Glacial_P.TheWorld up for play (30)\n"
        rows = [sample(s, world="Glacial_P", level=None, streaming=7, loading=0)
                for s in (1.163, 15.142)]
        self.check_flags(rows, True, False, log=log)
        for change in (dict(level="MenuMap"), dict(world="Loader"), dict(loading=1),
                       dict(streaming=0), dict(streaming=None), dict(local=1)):
            self.check_flags([dict(row, **change) for row in rows], False, False, log=log)
        self.check_flags(rows, False, False, log=MENU)
        self.check_flags(rows, False, False, log=LOADER)


if __name__ == "__main__":
    unittest.main()
