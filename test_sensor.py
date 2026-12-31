"""Synthetic game thread, no Steam or UnrealSDK required."""
import json
from pathlib import Path
from types import SimpleNamespace as Record
import tempfile
import unittest
from unittest.mock import Mock, patch
import sys


class TravelSafetyTests(unittest.TestCase):
    def simulate(self, *, mode=1, locals_count=0, remote_count=0, limit=1,
                 current='MenuMap', target='Glacial_P', fail=False, prelogin=False):
        hooks = Record(Type=Record(POST=1), add_hook=Mock())
        engine = Record(GamePlayers=[object()] * locals_count)
        sdk = Record(hooks=hooks, find_object=lambda *args: engine)
        travel = Mock(side_effect=RuntimeError if fail else None)
        world = Record(NetMode=mode, ServerTravel=travel,
                       Game=Record(NumPlayers=remote_count, MaxPlayers=limit),
                       _path_name=lambda: current + '.TheWorld')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {'unrealsdk': sdk}):
            scope = {'__file__': str(Path(tmp) / '__main__.py')}
            source = Path(__file__).with_name('sensor.py').read_text()
            exec(compile(source, 'sensor.py', 'exec'), scope)
            scope['TRAVEL_TARGET'] = target
            for event in ('Engine.GameInfo:StartMatch', 'Engine.GameInfo:Timer'):
                scope['sample'](Record(WorldInfo=world), event)
            if prelogin:
                scope['sample'](Record(WorldInfo=world),'Engine.GameInfo:PreLogin',
                                Record(ErrorMessage='test-private-value',FailCode=''))
            records = [json.loads(line) for line in scope['DEST'].read_text().splitlines()]
            if prelogin:
                self.assertNotIn('test-private-value',str(records))
                self.assertTrue(records[-1]['prelogin_error'])
                self.assertFalse(records[-1]['prelogin_code'])
        return travel, [record['event'] for record in records]

    def test_only_one_travel_with_fixed_lan_options(self):
        action, events = self.simulate()
        action.assert_called_once_with('Glacial_P?dedicated=true?bIsLanMatch=true?MaxPlayers=1',
                                       True, False)
        self.assertIn('server_travel_returned', events)

    def test_no_travel_from_wrong_or_occupied_world(self):
        for kwargs in (dict(mode=2), dict(mode=0), dict(locals_count=1), dict(remote_count=1),
                       dict(limit=4), dict(current='Loader'), dict(target=None)):
            with self.subTest(**kwargs):
                action, _ = self.simulate(**kwargs)
                action.assert_not_called()

    def test_no_automatic_retry_after_failure(self):
        action, events = self.simulate(fail=True)
        self.assertEqual(action.call_count, 1)
        self.assertIn('server_travel_failed', events)

    def test_prelogin_shows_flags_only(self):
        self.simulate(prelogin=True,current='Glacial_P')

    def test_round_trip_selection_precedes_actor_throttle_only_until_quick_start(self):
        hooks=Record(Type=Record(POST=1),add_hook=Mock())
        sdk=Record(hooks=hooks,find_object=lambda *args:object())
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules,{'unrealsdk':sdk}):
            scope={'__file__':str(Path(tmp)/'__main__.py')}
            exec(compile(Path(__file__).with_name('sensor.py').read_text(),'sensor.py','exec'),scope)
            travel=Record(phase='rejoining',round_trip=True,reconnect=True,shortened=False,poll=Mock())
            event='Engine.GameInfo:Timer'
            scope.update(GUEST_TRAVEL=travel,events={event},last=float('inf'))
            tick=scope['callback_for'](event)
            for enabled,shortened in ((True,False),(True,True),(False,False)):
                travel.round_trip=enabled
                travel.shortened=shortened
                tick(Record(WorldInfo=object()),None,None,None)
            travel.poll.assert_called_once()
