import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

import lab
import steam_session
from init_watch import InitWatch
from menu_view import MenuView

class ListenSessionTests(unittest.TestCase):
    def test_shot_origin_requires_explicit_probe(self):
        for extra in ([],['--campaign-guest','--join-flow=selection'],['--listen-guest']):
            with patch.object(sys,'argv',['lab.py','.','steam-travel','--shot-origin',*extra]):
                with self.assertRaisesRegex(SystemExit,'Shot origin requires --play-probe'):lab.main()

    def test_first_origin_row_must_be_ready(self):
        with patch.object(sys,'argv',['lab.py','.','steam-travel','--instant-bullets']):
            with self.assertRaisesRegex(SystemExit,'Instant bullets require'):lab.main()
        ready=dict(origin_ready=True)
        for rows in ([],[None],[{}],[True],[dict(origin_ready=1)],[dict(origin_ready=False),ready]):
            self.assertFalse(steam_session.origin_ready(rows))
        self.assertTrue(steam_session.origin_ready([ready,dict(shot=1)]))
        self.assertTrue(steam_session.origin_ready([dict(origin_pending=True),ready]))
        self.assertFalse(steam_session.origin_ready([dict(origin_pending=True)]))
        self.assertFalse(steam_session.origin_ready([ready,dict(origin_disabled='depth')]))

    def test_isolated_normal_guest_requires_all_flags(self):
        opts=['--discover','--broadcast','--menu-view','--reference-save=Save0001.sav','--dlc-trace']
        for flags in ([a for a in opts if a!=b] for b in opts):
            with patch.object(sys,'argv',['lab.py','.','steam-menu','--listen-guest',*flags]):
                with self.assertRaisesRegex(SystemExit,'Normal LAN'):lab.main()
        for extra in ('--campaign-guest','--world-seed','--init-compatibility','--lan-ip','--refresh-content','--guest'):
            with patch.object(sys,'argv',['lab.py','.','steam-menu','--listen-guest',*opts,extra]):
                with self.assertRaisesRegex(SystemExit,'Normal LAN'):lab.main()

    def test_gate_requires_ready_observer_and_staged_file(self):
        rows=[dict(guest_registered=n) for group in InitWatch.guest_events.values() for n in group]
        with patch('normal_lan.normal_ready',return_value=True) as ready:
            gate=steam_session.normal_peer_allowed
            self.assertTrue(gate(Path(__file__),[],rows,15,12))
            self.assertFalse(gate(None,[],rows,15,12))
            self.assertFalse(gate(Path(__file__),[],rows[:-1],15,12))
            self.assertFalse(gate(Path(__file__),[],rows+[{'guest_unavailable':'SaveGame'}],15,12))
            ready.return_value=False
            self.assertFalse(gate(Path(__file__),[],rows,15,12))

    def test_local_login_is_not_an_inbound_connection(self):
        def rec(event,n):
            return dict(net=2,local=1,players=n,event='WillowGame.WillowCoopGameInfo:'+event)
        out=steam_session.normal_outcome
        self.assertFalse(out([rec('PostLogin',1),rec('Logout',0)]))
        self.assertFalse(out([rec('Logout',1),rec('PostLogin',2)]))
        self.assertTrue(out([rec('PostLogin',1),rec('PostLogin',2),rec('Logout',1)]))

    def test_navigation_one_key_per_snapshot_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            view=MenuView.__new__(MenuView)
            view.root=Path(tmp)
            view.listen=True
            view.actions=0
            view.last='8'
            view.game=Mock(return_value='8')
            view.xdo=Mock()
            for key in ('tab','down','right','enter'):
                (view.root/'next').write_text(key)
                view.check(Mock())
            view.xdo.assert_called_once_with('key','--delay','150','Down')
            self.assertIsNone(view.last)

    def test_broadcast_keeps_normal_menu(self):
        from test_broadcast import IsolationTests
        case=IsolationTests()
        try:
            case.setUp()
            with patch.dict(os.environ,{'BL2_LISTEN_GUEST':'1'}):
                import broadcast
                broadcast.setup('1','2','4')
            self.assertEqual(case.exec.call_args.args[1][-3:],['/inside.py','steam-menu','1'])
        finally:
            case.doCleanups()
