from pathlib import Path
import unittest
from unittest.mock import patch

import steam_session
from init_watch import InitWatch


class ListenSessionTests(unittest.TestCase):
    def test_first_origin_row_must_be_ready(self):
        ready=dict(origin_ready=True)
        for rows in ([],[None],[{}],[True],[dict(origin_ready=1)],[dict(origin_ready=False),ready]):
            self.assertFalse(steam_session.origin_ready(rows))
        self.assertTrue(steam_session.origin_ready([ready,dict(shot=1)]))
        self.assertTrue(steam_session.origin_ready([dict(origin_pending=True),ready]))
        self.assertFalse(steam_session.origin_ready([dict(origin_pending=True)]))
        self.assertFalse(steam_session.origin_ready([ready,dict(origin_disabled='depth')]))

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
