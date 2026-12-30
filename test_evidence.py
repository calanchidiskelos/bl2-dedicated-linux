"""Offline evidence checks using synthetic log lines and game observations."""
import unittest

from evidence import assess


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


if __name__ == "__main__":
    unittest.main()
