"""Local relay authorization and liveness checks. No external process needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab
from steam_session import (process_stamp, reconnect_log_gate, relay_verified,
                           retained_announcement, roundtrip_gate, terminal_ready)


def leg(number, empty=False):
    a,b=('interlude_p','SanctuaryAir_P') if number==1 else ('sanctuaryair_p','Interlude_P')
    def item(event,**values):return dict(event=event,leg=number,**values)
    good=dict(verified=True,missions=287,stations=73,local=0,world=b.lower())
    return [
        item('lan_check',world=a,stage='departure',seconds=88,verified=True)
        if empty else item('armed',world=a),
        item('departure',world=a,destination=b),
        item('cleanup_requested',world=b.lower(),local=0,players=0),
        *([item('lan_check',world=b.lower(),stage='reopen',seconds=11,verified=True)] if empty else []),
        item('reopen',**good,players=0),
        *([item('lan_check',world=b.lower(),stage='retained',seconds=82,verified=True)] if empty else []),
        item('empty_stable',**good,seconds=82,players=0)
        if empty else item('stable',**good,players=1,equipped=True,level=51,seconds=120)
    ]


class RoundTripTests(unittest.TestCase):
    def test_explicit_option_needs_cleanup_and_empty_lan_check(self):
        for args in ([],['--terminal-reconnect'],
                     ['--terminal-reconnect','--cleanup-before-rejoin','--route-check']):
            with patch('sys.argv',['lab','.','steam-travel','--round-trip',*args]):
                with self.assertRaisesRegex(SystemExit,'Round trip requires'):lab.main()

    def test_one_log_for_both_trips_and_no_third_departure(self):
        headers=[dict(event='registered',guards=6,leg=1,world='interlude_p',seamless=True,
                      reconnect=True,protected=False,round_trip=True)]
        headers.extend(dict(event='station',key=key,leg=1,ok=True) for key in ('sanctuary','interlude'))
        self.assertFalse(terminal_ready(headers,reconnect=True))
        self.assertTrue(terminal_ready(headers,reconnect=True,round_trip=True))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'travel.jsonl'
            p.write_text(''.join(json.dumps(r)+'\n' for r in headers))
            gate=reconnect_log_gate(p,round_trip=True)
            self.assertEqual(gate(),'open')
            phases=['open','pause','pause','reopen','reopen',
                    'reopen','pause2','pause2','reopen2','reopen2','failed']
            for row,expected in zip(leg(1)+leg(2)+[leg(2)[1]],phases):
                with p.open('a') as f:f.write(json.dumps(row)+'\n')
                self.assertEqual(gate(),expected)

    def test_requires_each_cleanup_and_prior_stability(self):
        for empty in (True,False):
            rows=leg(1,empty)+leg(2,empty)
            self.assertEqual(roundtrip_gate(rows,empty=empty),'reopen2')
            for n,row in enumerate(rows):
                if row['event'] in ('departure','cleanup_requested','reopen','armed') or n==len(rows)//2-1:
                    self.assertEqual(roundtrip_gate(rows[:n]+rows[n+1:],empty=empty),'failed')
            self.assertEqual(roundtrip_gate(rows,empty=not empty),'failed')

    def test_rejects_bad_return_destination_and_busy_reopen(self):
        for i,k,v in [(0,'world','interlude_p'),(1,'destination','SanctuaryAir_P'),
                      (2,'players',1),(3,'verified',False),(3,'missions',286),(3,'stations',72),
                      (3,'world','sanctuaryair_p'),(3,'leg',1),(4,'level',1)]:
            rows=leg(2)
            rows[i][k]=v
            self.assertEqual(roundtrip_gate(leg(1)+rows),'failed')

    def test_followup_cleanup_required_on_both_empty_maps_before_opening(self):
        for empty in (True,False):
            for number in (1,2):
                rows=leg(number,empty)
                index=next(i for i,row in enumerate(rows) if row['event']=='cleanup_requested')
                rows[index]['requests']=2
                initial=[] if number==1 else leg(1,empty)
                def check(*extra):
                    return roundtrip_gate(initial+rows[:index+1]+list(extra)+rows[index+1:],empty=empty)
                follow=dict(rows[index],event='cleanup_followup')
                self.assertEqual(check(),'failed')
                self.assertEqual(check(follow,follow),'failed')
                self.assertEqual(check(dict(follow,players=1)),'failed')
                self.assertEqual(check(follow),'reopen' if number==1 else 'reopen2')

    def test_retention_before_and_after_each_change(self):
        rows=leg(1,True)+leg(2,True)
        self.assertTrue(retained_announcement(rows,round_trip=True))
        self.assertFalse(retained_announcement(rows))
        for i,r in enumerate(rows):
            if r['event']=='lan_check':
                self.assertFalse(retained_announcement(rows[:i]+rows[i+1:],round_trip=True))
        rows[-2]['seconds']=79
        self.assertFalse(retained_announcement(rows,round_trip=True))

    def test_each_of_three_port_pairs_has_two_way_traffic(self):
        ok=dict(reopens=[(2,2),(4,4)],to_game=5,from_game=5)
        self.assertTrue(relay_verified(ok,2))
        self.assertFalse(relay_verified(ok,1))
        for patch_data in [dict(to_game=4),dict(from_game=4),dict(reopens=[(2,2)]),
                           dict(reopens=[(2,2),(2,4)]),dict(reopens=[(0,0),(4,4)])]:
            self.assertFalse(relay_verified({**ok,**patch_data},2))

    def test_process_identity_includes_start_time(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'123'
            p.mkdir()
            (p/'stat').write_text('123 (app) name) S '+'0 '*18+'500 1')
            self.assertEqual(process_stamp(p),('123',500))
            (p/'stat').write_text('123 (app) name) S '+'0 '*18+'501 1')
            self.assertNotEqual(process_stamp(p),('123',500))
