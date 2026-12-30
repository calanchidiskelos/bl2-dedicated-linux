"""Synthetic guest journeys, without the game, sockets or a save file."""

import unittest

from guest_travel_evidence import guest_legs


DUST = 'interlude_p'
AIR = 'sanctuaryair_p'


def tick(wall, world, seconds, **fields):
    row = dict(wall=wall, world=world, seconds=seconds, event='Engine.GameInfo:Timer',
               game='WillowCoopGameInfo', net=1, level=None, streaming=7, loading=0,
               limit=1, local=0, players=1, identities=1)
    row.update(fields)
    return row


def step(event, leg, world, wall, seconds=None):
    row = dict(event=event, leg=leg, wall=wall, world=world)
    if seconds is not None:
        row.update(verified=True, local=0, players=1, level=51, equipped=True,
                   seconds=seconds, stations=73, missions=287)
    return row


class GuestTravelEvidence(unittest.TestCase):
    def setUp(self):
        self.rows = [
            step('armed', 1, DUST, 9.5), step('queued', 1, DUST, 10),
            step('departure', 1, DUST, 11), step('confirmed', 1, AIR, 16, 5),
            step('confirmed', 1, AIR, 19, 8), step('queued', 2, AIR, 24),
            step('departure', 2, AIR, 25), step('confirmed', 2, DUST, 31, 6),
            step('confirmed', 2, DUST, 34, 9)]
        self.worlds = [
            tick(6, 'Interlude_P', 29, event='WillowGame.WillowCoopGameInfo:PostLogin'),
            tick(9, 'Interlude_P', 32), tick(14, 'SanctuaryAir_P', 3),
            tick(17, 'SanctuaryAir_P', 6), tick(23, 'SanctuaryAir_P', 12),
            tick(29, 'Interlude_P', 4), tick(33, 'Interlude_P', 8)]

    def test_counts_only_confirmed_trips(self):
        for size in range(len(self.rows) + 1):
            self.assertEqual(guest_legs(self.rows[:size], self.worlds),
                             2 if size == 9 else 1 if size >= 5 else 0)
        for i in range(len(self.rows)):
            self.assertEqual(guest_legs(self.rows[:i] + self.rows[i+1:], self.worlds),
                             int(i >= 5))

    def test_only_the_expected_transition_is_accepted(self):
        worlds=self.worlds[:2]+[tick(12,'Loader',0,streaming=0)]+self.worlds[2:]
        self.assertEqual(guest_legs(self.rows,worlds),0)
        self.assertEqual(guest_legs(self.rows,worlds,'loader'),2)
        self.assertEqual(guest_legs(self.rows,worlds,'other'),0)

    def test_sensor_startup_transit_and_final_exit(self):
        start = [dict(event='init'), dict(event='ready'), dict(event='server_travel_requested', wall=1),
                 tick(3, 'Loader', 1, players=0, identities=0),
                 tick(5, DUST, 28, players=0, identities=0, event='begin/Engine.GameInfo:PreLogin')]
        transit = [tick(12, 'ExampleEntry', 0, players=0, identities=0, streaming=0),
                   tick(13, AIR, 1, players=0, identities=None, streaming=0)]
        exit_row = tick(35, DUST, 10, event='begin/WillowGame.WillowCoopGameInfo:Logout')
        worlds = start + self.worlds[:2] + transit + self.worlds[2:] + [exit_row]
        self.assertEqual(guest_legs(self.rows, worlds), 2)

    def test_nested_postlogin_returns_at_one_game_time_are_one_arrival(self):
        names = ('Engine.GameInfo:PostLogin', 'WillowGame.WillowGameInfo:PostLogin',
                 'WillowGame.WillowCoopGameInfo:PostLogin')
        begin = [tick(5.3, DUST, 103.086, event='begin/' + name, players=0)
                 for name in reversed(names)]
        nested = [tick(wall, DUST, 103.086, event=name)
                  for wall, name in zip((6.399, 6.414, 6.424), names)]
        after = [tick(9, DUST, 105)] + self.worlds[2:]
        self.assertEqual(guest_legs(self.rows, begin + nested + after), 2)
        for change in (dict(seconds=103.087), dict(event=names[0]), dict(local=1)):
            invalid = [nested[0], dict(nested[1], **change), nested[2]]
            self.assertEqual(guest_legs(self.rows, begin + invalid + after), 0)
        interrupted = [nested[0], tick(6.41, DUST, 103.086)] + nested[1:]
        self.assertEqual(guest_legs(self.rows, interrupted + after), 0)

    def test_single_identity_during_transfer_does_not_count_as_a_live_guest(self):
        air = tick(13, AIR, 2, players=0, identities=1)
        dust = tick(28, DUST, 3, players=0, identities=1)
        worlds = self.worlds[:2] + [air] + self.worlds[2:5] + [dust] + self.worlds[5:]
        self.assertEqual(guest_legs(self.rows, worlds), 2)
        self.assertEqual(guest_legs(self.rows, worlds[:-1]), 1)
        self.assertEqual(guest_legs(self.rows, self.worlds[:2] + [air] + self.worlds[3:]), 0)
        self.assertEqual(guest_legs(self.rows, self.worlds[:2] + [dict(air, identities=2)]
                                    + self.worlds[2:]), 0)

    def test_extra_observations_and_delayed_clock(self):
        rows = self.rows[:1] + [dict(event='seen', wall=9.9)] + self.rows[1:5]
        worlds = self.worlds[:3] + [tick(20, AIR, 9)] + self.worlds[4:]
        self.assertEqual(guest_legs(rows, worlds), 0)
        rows += [step('confirmed', 1, AIR, 21, 10), step('confirmed', 1, AIR, 23, 12)]
        self.assertEqual(guest_legs(rows + self.rows[5:], worlds), 2)

    def test_failures_stop_progress_and_never_erase_a_prior_arrival(self):
        for i in (0, 3, 4, 5, 6, 8):
            rows = self.rows[:i] + [dict(event='failed')] + self.rows[i:]
            self.assertEqual(guest_legs(rows, self.worlds), int(i >= 5))

    def test_each_confirmation_must_prove_the_campaign_and_character(self):
        wrong = dict(leg=True, world='Loader', verified=1, local=False, players=True,
                     stations=72, missions=286, level=1, equipped=1, seconds=float('nan'),
                     wall=float('inf'))
        for i in (3, 4, 7, 8):
            for key, value in wrong.items():
                with self.subTest(i=i, key=key):
                    rows = self.rows.copy()
                    rows[i] = dict(rows[i], **{key: value})
                    self.assertEqual(guest_legs(rows, self.worlds), int(i > 4))

    def test_clocks_must_progress_independently_for_each_leg(self):
        for i in (4, 8):
            for change in (dict(seconds=2), dict(seconds=self.rows[i-1]['seconds']),
                           dict(wall=self.rows[i-1]['wall'] + 2.99)):
                rows = self.rows.copy()
                rows[i] = dict(rows[i], **change)
                self.assertEqual(guest_legs(rows, self.worlds), int(i == 8))
        for i in (3, 6):
            for seconds in (None, True, 0, self.worlds[i-1]['seconds'], float('inf')):
                worlds = self.worlds.copy()
                worlds[i] = dict(worlds[i], seconds=seconds)
                self.assertEqual(guest_legs(self.rows, worlds), int(i == 6))
        # Two pre-departure Dust samples cannot replace even one missing return tick.
        self.assertEqual(guest_legs(self.rows, self.worlds[:-1]), 1)

    def test_relogin_logout_or_no_initial_guest(self):
        self.assertEqual(guest_legs(self.rows, self.worlds[1:]), 0)
        for event in ('begin/Engine.GameInfo:PreLogin', 'Engine.GameInfo:Login',
                      'WillowGame.WillowCoopGameInfo:PostLogin', 'Engine.GameInfo:Logout'):
            for index, wall in ((1, 8), (2, 12), (4, 21), (5, 26)):
                worlds = self.worlds.copy()
                worlds.insert(index, tick(wall, DUST, 1, event=event))
                self.assertEqual(guest_legs(self.rows, worlds), int(index >= 4))

    def test_requires_matching_independent_world(self):
        wrong = dict(world='Loader', net=2, game='Other', local=1, identities=2,
                     players=0, limit=2, level='Loader', streaming=False, loading=1)
        for i in (0, 2, 3, 5, 6):
            for key, value in wrong.items():
                with self.subTest(i=i, key=key):
                    worlds = self.worlds.copy()
                    worlds[i] = dict(worlds[i], **{key: value})
                    self.assertEqual(guest_legs(self.rows, worlds), int(i > 4))

    def test_invalid_or_reordered_input(self):
        for bad in (None, {}, [None], [dict()]):
            self.assertEqual(guest_legs(bad, self.worlds), 0)
            self.assertEqual(guest_legs(self.rows, bad), 0)
        self.assertEqual(guest_legs(self.rows[::-1], self.worlds), 0)
        self.assertEqual(guest_legs(self.rows, self.worlds[::-1]), 0)
