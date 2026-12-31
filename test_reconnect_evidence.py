"""Synthetic interrupted and rejoined sessions. No game, saves or network."""

import contextlib
import io
import json
import runpy
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reconnect_evidence import (_SAVE_EVENTS, _admissions, _selection_wait, rejoined,
                                roundtrip_timeline, sustained, timeline)
from test_guest_travel_evidence import AIR, DUST, step, tick


def login(wall, world, seconds):
    classes = ('Engine.GameInfo', 'WillowGame.WillowGameInfo', 'WillowGame.WillowCoopGameInfo')
    return [tick(wall + i / 100, world, seconds, event=name + ':PostLogin')
            for i, name in enumerate(classes)]


class ReconnectEvidence(unittest.TestCase):
    def setUp(self):
        reopen = dict(step('reopen', 1, AIR, 16), verified=True, stations=73,
                      missions=287, local=0, players=0)
        self.travel = [step('armed', 1, DUST, 7), step('queued', 1, DUST, 9),
                       step('departure', 1, DUST, 10), reopen,
                       step('confirmed', 1, AIR, 24, 11), step('confirmed', 1, AIR, 27, 14)]
        self.start = [dict(event='init'), dict(event='ready'),
                      tick(1, 'Loader', 0, players=0, identities=None, streaming=0)]
        self.dust = login(4, 'Interlude_P', 41) + [tick(8, DUST, 45)]
        self.drop = [tick(11, DUST, 48, event='begin/WillowGame.WillowCoopGameInfo:Logout'),
                     tick(11.1, DUST, 48, event='Engine.GameInfo:Logout', players=0),
                     tick(14, 'SanctuaryAir_P', 1, players=0, identities=0)]
        self.join = [tick(17, AIR, 4, event='begin/Engine.GameInfo:PreLogin', players=0, identities=0),
                     tick(18, AIR, 5, event='Engine.GameInfo:Login', players=0)]
        self.air = login(19, AIR, 6) + [tick(22, AIR, 9), tick(25, AIR, 12)]
        self.worlds = self.start + self.dust + self.drop + self.join + self.air
        self.stable = self.travel + [step('settled', 1, AIR, 27.01), step('stable', 1, AIR, 102, 89)]
        self.watch = self.worlds + [tick(27+t, AIR, 14+t) for t in range(3, 76, 3)]

    def test_two_nested_logins_are_distinct_from_seamless_travel(self):
        self.assertTrue(rejoined(self.travel, self.worlds))
        self.assertTrue(rejoined(self.travel, self.dust + self.air))
        self.assertTrue(rejoined(self.travel, self.dust[:1] + self.air[:1] + self.air[3:]))
        self.assertTrue(rejoined(self.travel, self.dust[:1] + self.air[1:]))
        self.assertFalse(rejoined(self.travel, self.dust + self.air[3:]))
        self.assertFalse(rejoined(self.travel, self.air))
        later = tick(28, AIR, 15, event='WillowGame.WillowCoopGameInfo:Logout')
        self.assertTrue(rejoined(self.travel, self.worlds + [later]))

    def test_timeline_uses_last_nested_login_and_completed_logout(self):
        end = tick(73.123, AIR, 60.155, event='WillowGame.WillowCoopGameInfo:Logout', players=0)
        result = timeline(self.travel, self.worlds + [dict(end, private='ignored')])
        self.assertEqual(result, dict(rejoined=True, sustained=False, reopen_after=6, equipped_after=14,
                                      login_after=9.02, map_at_logout=60.155, connected_for=54.103))
        self.assertEqual(timeline(self.travel, []), dict(rejoined=False, sustained=False))
        self.assertTrue(timeline(self.stable, self.watch)['sustained'])
        self.assertNotIn('connected_for', timeline(self.stable, self.watch))
        self.assertNotIn('connected_for', timeline(self.travel, self.worlds + [dict(end, world=DUST)]))

    def test_confirmations_and_reopening_are_mandatory(self):
        for i in range(len(self.travel)):
            self.assertFalse(rejoined(self.travel[:i] + self.travel[i+1:], self.worlds))
        for i in (3, 4, 5):
            bad = dict(local=False, verified=1, stations=72, missions=286, players=i == 3,
                       world=DUST, leg=True)
            if i != 3:
                bad.update(level=1, equipped=1, seconds=float('nan'))
            for key, value in bad.items():
                with self.subTest(i=i, key=key):
                    rows = self.travel.copy()
                    rows[i] = dict(rows[i], **{key: value})
                    self.assertFalse(rejoined(rows, self.worlds))
        self.assertFalse(rejoined(self.travel + [dict(event='failed')], self.worlds))
        self.assertTrue(rejoined([dict(event='seen')] + self.travel, self.worlds))

    def test_confirmations_need_time_and_an_independent_clock(self):
        for change in (dict(wall=26.99), dict(wall=float('inf')), dict(seconds=10)):
            rows = self.travel[:-1] + [dict(self.travel[-1], **change)]
            self.assertFalse(rejoined(rows, self.worlds))
        rows = self.travel[:-1] + [dict(self.travel[-1], seconds=11)]
        self.assertTrue(rejoined(rows, self.worlds))
        self.assertFalse(rejoined(rows, self.worlds[:-1]))
        for change in (dict(wall=28), dict(wall=22), dict(seconds=9),
                       dict(seconds=8), dict(seconds=True), dict(event='Engine.Actor:PostBeginPlay')):
            worlds = self.worlds[:-1] + [dict(self.worlds[-1], **change)]
            self.assertFalse(rejoined(rows, worlds))

    def test_reject_departure_without_original_guest_or_premature_rejoin(self):
        for at in (8, 9, 10):
            self.assertFalse(rejoined(self.travel, login(at, DUST, 45) + self.air))
        for at in (15, 16, 24.5):
            worlds = self.dust + login(at, AIR, 5) + [tick(25, AIR, 12), tick(26, AIR, 13)]
            self.assertFalse(rejoined(self.travel, worlds))
        self.assertFalse(rejoined(self.travel, self.dust + login(19, DUST, 6) + self.air[3:]))

    def test_no_extra_arrivals_or_unexpected_departures(self):
        for event in ('Engine.GameInfo:PostLogin', 'begin/Engine.GameInfo:Login',
                      'Engine.GameInfo:PreLogin', 'WillowGame.WillowCoopGameInfo:Logout'):
            self.assertFalse(rejoined(self.travel, self.dust + [tick(9, DUST, 46, event=event)] + self.air))
            self.assertFalse(rejoined(self.travel, self.worlds[:-1] + [tick(23, AIR, 10, event=event)]
                                      + self.worlds[-1:]))
        for change in (dict(seconds=7), dict(event='Engine.GameInfo:PostLogin')):
            air = self.air.copy()
            air[1] = dict(air[1], **change)
            self.assertFalse(rejoined(self.travel, self.dust + air))

    def test_reject_local_host_and_multiple_guests_even_during_transition(self):
        for i in range(len(self.start), len(self.worlds)):
            for field, value in dict(local=1, net=2, players=2, identities=2, limit=2).items():
                with self.subTest(i=i, field=field):
                    worlds = self.worlds.copy()
                    worlds[i] = dict(worlds[i], **{field: value})
                    self.assertFalse(rejoined(self.travel, worlds))

    def test_wrong_world_or_incomplete_loaded_state(self):
        for key, value in dict(world=DUST, game='Other', level='Loader', identities=0,
                               players=0, loading=1, streaming=0).items():
            worlds = self.worlds[:-1] + [dict(self.worlds[-1], **{key: value})]
            self.assertFalse(rejoined(self.travel, worlds))

    def test_invalid_or_mixed_sessions(self):
        for bad in (None, {}, [None], [dict()]):
            self.assertFalse(rejoined(bad, self.worlds))
            self.assertFalse(rejoined(self.travel, bad))
        self.assertFalse(rejoined(self.travel[::-1], self.worlds))
        self.assertFalse(rejoined(self.travel, self.worlds[::-1]))
        self.assertFalse(rejoined(self.travel, self.dust + [dict(event='init', wall=12)] + self.air))

    def test_sustained_requires_rejoin_and_accepts_a_later_logout(self):
        self.assertTrue(sustained(self.stable, self.watch))
        later = tick(103, AIR, 90, players=0, event='WillowGame.WillowCoopGameInfo:Logout')
        self.assertTrue(sustained(self.stable, self.watch + [later]))
        self.assertFalse(sustained(self.stable, self.watch[len(self.start + self.dust):]))
        self.assertFalse(sustained(self.travel, self.watch))
        self.assertFalse(sustained(self.stable, self.worlds))
        self.assertFalse(sustained(self.stable, self.watch[:-1]))
        self.assertFalse(sustained(self.stable + self.stable[-1:], self.watch))
        self.assertFalse(sustained(self.stable[-1:] + self.travel, self.watch))

    def test_drop_nineteen_seconds_after_confirmed_is_not_sustained(self):
        # A rejoin can be real even if the player subsequently times out.
        interrupted = self.worlds + [tick(27+t, AIR, 14+t) for t in range(3, 19, 3)]
        interrupted.append(tick(46.126, AIR, 33, event='begin/WillowGame.WillowCoopGameInfo:Logout'))
        self.assertTrue(rejoined(self.travel, interrupted))
        self.assertFalse(sustained(self.travel, interrupted))
        self.assertFalse(sustained(self.stable, interrupted + self.watch[-19:]))
        self.assertFalse(sustained(self.stable, interrupted[:-1] + self.watch[-1:]))

    def test_sustained_verifies_final_character_campaign_and_both_clocks(self):
        fields = dict(leg=2, verified=1, stations=72, missions=286, world=DUST, level=1,
                      local=False, players=0, equipped=1, seconds=88.999, wall=101.999)
        for key, value in fields.items():
            with self.subTest(key=key):
                stable = self.stable[:-1] + [dict(self.stable[-1], **{key: value})]
                self.assertFalse(sustained(stable, self.watch))
        for duration in (0, -1, True, None, '75', float('nan'), float('inf'), 76):
            self.assertFalse(sustained(self.stable, self.watch, seconds=duration))
        self.assertTrue(sustained(self.stable, self.watch, seconds=74))

    def test_sustained_requires_continuous_world_and_identity(self):
        fields = dict(local=1, net=2, players=0, limit=2, identities=2, game='Other',
                      streaming=0, loading=1, world=DUST, wall=29, seconds=16,
                      error='aborted', level='Loader')
        for key, value in fields.items():
            with self.subTest(key=key):
                worlds = self.watch.copy()
                worlds[-12] = dict(worlds[-12], **{key: value})
                self.assertFalse(sustained(self.stable, worlds))
        for name in ('PreLogin', 'Login', 'PostLogin', 'Logout', 'RestartPlayer', 'InitGame'):
            worlds = self.watch.copy()
            worlds[-2] = dict(worlds[-2], event='begin/Engine.GameInfo:' + name)
            self.assertFalse(sustained(self.stable, worlds))
        self.assertFalse(sustained(self.stable, self.watch[:-15] + self.watch[-8:]))
        reset = self.worlds + [dict(event='init', wall=28)] + self.watch[len(self.worlds):]
        self.assertFalse(sustained(self.stable, reset))

    def test_session_sampling_precedes_sdk_validation_on_the_same_tick(self):
        before = self.watch[:-1] + [dict(self.watch[-1], wall=101.943)]
        self.assertTrue(sustained(self.stable, before))
        for changes in (dict(seconds=88.99), dict(wall=100), dict(event='Engine.Actor:PostBeginPlay')):
            self.assertFalse(sustained(self.stable, before[:-1] + [dict(before[-1], **changes)]))

    def test_stability_cannot_reuse_stale_or_failed_evidence(self):
        for invalid in (None, {}, [None], [dict()]):
            self.assertFalse(sustained(self.stable, invalid))
            self.assertFalse(sustained(invalid, self.watch))
        for changed in (dict(wall=26), dict(seconds=1), dict(players=0), dict(local=1),
                        dict(event='failed'), dict(error='aborted')):
            rows = self.stable[:-1] + [dict(step('state', 1, AIR, 50), **changed)] + self.stable[-1:]
            self.assertFalse(sustained(rows, self.watch))

    def test_monitor_must_stay_in_the_started_game(self):
        monitor = dict(event='monitor', world=AIR, wall=44, seconds=31, local=0, players=1,
                       ended=False, waiting=False, game_state=4, gri_state=4, leg=1)
        def verify(row):
            return sustained(self.stable[:-1] + [row] + self.stable[-1:], self.watch)
        self.assertTrue(verify(monitor))
        for change in (dict(ended=True), dict(waiting=True), dict(game_state=2), dict(gri_state=0)):
            self.assertFalse(verify(dict(monitor, **change)))

    def roundtrip(self):
        returning = [
            step('armed', 2, AIR, 107), step('queued', 2, AIR, 109),
            step('departure', 2, AIR, 110),
            dict(step('reopen', 2, DUST, 116), verified=True, stations=73,
                 missions=287, local=0, players=0),
            step('confirmed', 2, DUST, 124, 11), step('confirmed', 2, DUST, 127, 14),
            step('settled', 2, DUST, 127.01), step('stable', 2, DUST, 202, 89)]
        worlds = self.watch + [
            tick(105, AIR, 92), tick(108, AIR, 95),
            tick(111, AIR, 98, players=0, event='WillowGame.WillowCoopGameInfo:Logout'),
            tick(114, 'Interlude_P', 1, players=0, identities=0),
            tick(117, DUST, 4, players=0, identities=0, event='begin/Engine.GameInfo:PreLogin'),
            tick(118, DUST, 5, players=0, event='Engine.GameInfo:Login')]
        worlds += login(119, DUST, 6) + [tick(122, DUST, 9), tick(125, DUST, 12)]
        worlds += [tick(127+t, DUST, 14+t) for t in range(3, 76, 3)]
        return self.stable + returning, worlds

    def test_roundtrip_reuses_only_one_shared_login_and_allows_final_logout(self):
        rows, worlds = self.roundtrip()
        worlds.append(tick(203, DUST, 90, players=0, event='WillowGame.WillowCoopGameInfo:Logout'))
        result = roundtrip_timeline(tuple(rows), tuple(worlds))
        self.assertTrue(result['rejoined'])
        self.assertTrue(result['sustained'])
        self.assertEqual(result['outbound'], timeline(self.stable, worlds))
        self.assertEqual(result['outbound']['connected_for'], 91.98)
        self.assertEqual(result['inbound'], dict(rejoined=True, sustained=True, reopen_after=6,
                                                equipped_after=14, login_after=9.02,
                                                map_at_logout=90, connected_for=83.98))
        self.assertFalse(rejoined(rows, worlds))

    def test_roundtrip_same_tick_activation_and_cli_partial_results(self):
        rows, worlds = self.roundtrip()
        rows[-8] = dict(rows[-8], wall=rows[-9]['wall'])
        def cli(travel, *args):
            logs = {'world': worlds, 'guest_travel': travel, 'startup': []}
            observer = SimpleNamespace(observations=lambda path: logs[path.stem])
            output = io.StringIO()
            with patch.dict(sys.modules, steam_session=observer), contextlib.redirect_stdout(output), \
                    patch.object(sys, 'argv', ['reconnect_evidence', *args, 'observer']):
                runpy.run_module('reconnect_evidence', run_name='__main__')
            return json.loads(output.getvalue())

        self.assertTrue(cli(rows)['inbound']['sustained'])
        self.assertTrue(cli(self.stable)['sustained'])
        self.assertNotIn('selection_wait', cli(self.stable))
        self.assertNotIn('selection_wait', roundtrip_timeline(rows, worlds)['outbound'])
        partial = cli(self.stable, '--roundtrip')
        self.assertTrue(partial['outbound']['sustained'])
        self.assertFalse(partial['rejoined'])
        self.assertFalse(partial['sustained'])
        self.assertEqual(partial['inbound']['selection_wait'],
                         dict(verified=False, waited=None, simulated=None, timer=None))
        failed = rows[:-4] + [
            dict(step('selection_ready', 2, DUST, 122), seconds=9),
            dict(step('quick_start', 2, DUST, 132.1), seconds=19.05,
                 waited=10.1, simulated=10.05, timer=5),
            step('failed', 2, DUST, 135)]
        report = cli(failed)
        self.assertTrue(report['outbound']['sustained'])
        self.assertFalse(report['inbound']['rejoined'])
        self.assertFalse(report['outbound']['selection_wait']['verified'])
        self.assertEqual(report['inbound']['selection_wait'],
                         dict(verified=True, waited=10.1, simulated=10.05, timer=5))

    def test_admissions_do_not_credit_an_earlier_spawn_to_a_failed_return(self):
        startup = [dict(guest_registered=k) for k in _SAVE_EVENTS]
        worlds = []
        for i, world in enumerate((DUST, AIR, DUST)):
            startup.append(dict(guest_boundary='prelogin', players=0, t=i,
                                observed_events={k: i for k in _SAVE_EVENTS}))
            worlds.extend([tick(i*10, world, 1, event='begin/Engine.GameInfo:PreLogin', players=0),
                           *login(i*10+1, world, 2)])
        self.assertEqual(len(_admissions(startup, worlds)), 2)
        counts = {k: 3 if k in _SAVE_EVENTS[:3] else 2 for k in _SAVE_EVENTS}
        counts['private'] = 9999
        startup.append(dict(before_logout={}, t=3, observed_events=counts))
        result = _admissions(startup, worlds)
        self.assertEqual([x['applied'] for x in result], [True, True, False])
        self.assertEqual(result[-1]['callbacks']['ClientApplySaveGame'], 1)
        self.assertEqual(result[-1]['callbacks']['ServerSetSaveGameData'], 0)
        self.assertNotIn('private', repr(result))
        self.assertFalse(_admissions(startup, worlds[:-1]))
        self.assertFalse(_admissions(startup[1:], worlds))
        self.assertFalse(_admissions(startup + [startup[-1]], worlds))
        for value in (True, 1, -1, None):
            counts['ServerSetSaveGameData'] = value
            self.assertFalse(_admissions(startup, worlds))

    def test_selection_wait_uses_latest_eligibility_and_checks_both_clocks(self):
        reopen = self.travel[3]
        ready = dict(step('selection_ready', 1, AIR, 22), seconds=9)
        retry = dict(ready, wall=23, seconds=10)
        quick = dict(step('quick_start', 1, AIR, 33.002), seconds=20,
                     waited=10, simulated=10, timer=5)
        valid = [reopen, ready, retry, quick]
        self.assertTrue(_selection_wait(valid, 1)['verified'])
        self.assertFalse(_selection_wait(valid, 2)['verified'])
        for field, value in dict(seconds=19.999, wall=32.999, timer=6, simulated=9.999,
                                 waited=9.999, leg=True, world=DUST, error='invalid').items():
            with self.subTest(field=field):
                bad = valid[:-1] + [dict(quick, **{field: value})]
                self.assertFalse(_selection_wait(bad, 1)['verified'])
        for field in ('seconds', 'wall', 'timer', 'waited', 'simulated'):
            for value in (None, float('inf'), float('nan'), True, '10'):
                bad = valid[:-1] + [dict(quick, **{field: value})]
                self.assertFalse(_selection_wait(bad, 1)['verified'])
        for bad in (valid[:-1], valid[1:], valid + [quick], valid + [retry],
                    [reopen, quick], [reopen, ready, quick], [ready, reopen, retry, quick],
                    [reopen, retry, ready, quick], [reopen, retry, reopen, quick],
                    [reopen, dict(retry, world=DUST), quick],
                    [reopen, dict(retry, seconds=9.5), quick],
                    [reopen, retry, self.travel[4], quick],
                    [reopen, retry, dict(event='failed', leg=1), quick],
                    [dict(reopen, verified=False), retry, quick]):
            self.assertFalse(_selection_wait(bad, 1)['verified'])

    def test_roundtrip_reports_partial_without_reusing_first_stable(self):
        rows, worlds = self.roundtrip()
        for travel in (self.stable, rows[:-4], rows[:-4] + [dict(event='failed', leg=2)]):
            result = roundtrip_timeline(travel, worlds)
            self.assertTrue(result['outbound']['sustained'])
            self.assertEqual(result['inbound'], dict(rejoined=False, sustained=False))
            self.assertFalse(result['rejoined'])
            self.assertFalse(result['sustained'])
        for travel, samples in ((rows[:-1], worlds), (rows, worlds[:-1]),
                                (rows[:-1] + [dict(rows[-1], seconds=88.99)], worlds),
                                (rows[:-1] + [dict(rows[-1], wall=201.99)], worlds)):
            result = roundtrip_timeline(travel, samples)
            self.assertTrue(result['rejoined'])
            self.assertTrue(result['outbound']['sustained'])
            self.assertFalse(result['inbound']['sustained'])
            self.assertFalse(result['sustained'])

    def test_roundtrip_requires_stable_before_return_and_its_own_character(self):
        rows, worlds = self.roundtrip()
        for index, fields in ((-9, dict(seconds=88.9)), (-8, dict(wall=101.99)),
                              (-7, dict(leg=1)), (-6, dict(world=DUST)), (-5, dict(players=1)),
                              (-4, dict(level=1)), (-3, dict(equipped=False))):
            with self.subTest(index=index, fields=fields):
                bad = rows.copy()
                bad[index] = dict(rows[index], **fields)
                self.assertFalse(roundtrip_timeline(bad, worlds)['rejoined'])
        for i in (0, len(self.stable) - 1, len(self.stable)):
            self.assertFalse(roundtrip_timeline(rows[:i] + rows[i+1:], worlds)['rejoined'])
        for bad in (None, {}, [None], [dict()]):
            self.assertFalse(roundtrip_timeline(bad, worlds)['rejoined'])
            self.assertFalse(roundtrip_timeline(rows, bad)['rejoined'])

    def test_roundtrip_rejects_replacement_and_interruption_between_legs(self):
        rows, worlds = self.roundtrip()
        for gap in (login(104, AIR, 91), [tick(104, AIR, 91, event='Engine.GameInfo:Logout')],
                    [tick(104, AIR, 91, event='Engine.GameInfo:RestartPlayer')],
                    [tick(104, AIR, 91, players=2)], [tick(104, AIR, 91, local=1)],
                    [tick(104, AIR, 2)], [dict(event='init')]):
            with self.subTest(gap=gap):
                result = roundtrip_timeline(rows, self.watch + gap + worlds[len(self.watch):])
                self.assertFalse(result['rejoined'])
                self.assertFalse(result['inbound']['rejoined'])
        for event in ('PreLogin', 'Login', 'PostLogin'):
            late = tick(116, DUST, 3, players=0, event='Engine.GameInfo:' + event)
            at = next(i for i, row in enumerate(worlds) if row.get('wall') == 117)
            self.assertFalse(roundtrip_timeline(rows, worlds[:at] + [late] + worlds[at:])['rejoined'])

    def test_roundtrip_requires_continuous_second_world(self):
        rows, worlds = self.roundtrip()
        for change in (dict(event='Engine.GameInfo:Logout'), dict(local=1), dict(identities=2),
                       dict(world=AIR), dict(seconds=3), dict(players=0)):
            with self.subTest(change=change):
                samples = worlds.copy()
                samples[-12] = dict(worlds[-12], **change)
                result = roundtrip_timeline(rows, samples)
                self.assertTrue(result['rejoined'])
                self.assertTrue(result['outbound']['sustained'])
                self.assertFalse(result['sustained'])
