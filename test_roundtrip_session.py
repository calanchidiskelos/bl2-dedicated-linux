"""Local relay authorization and liveness checks. No external process needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab
from platform_lab import travel_purge_config
from steam_session import (process_stamp, reconnect_log_gate, recovery_ready, relay_verified,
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
    def test_recovery_requires_private_native_rejoins(self):
        for flags in ([],['--round-trip'],['--round-trip','--campaign-guest','--native-rejoin']):
            with patch('sys.argv',['lab','.','steam-travel','--recover-dust',*flags]):
                with self.assertRaisesRegex(SystemExit,'Dust recovery requires'):lab.main()

    def test_recovery_gate_requires_closed_relay_and_later_empty_world(self):
        config=dict(event='registered',guards=6,leg=1,world='interlude_p',seamless=True,
                    native_rejoin=True,recover_dust=True,empty=False,
                    reconnect=True,protected=False,round_trip=True)
        station=[dict(event='station',key=k,leg=1,ok=True) for k in ('interlude','sanctuary')]
        left=[dict(event='leaving',method=k,leg=2) for k in ('Destroyed','Logout')]
        marker=dict(event='recovery_ready',leg=2,world='interlude_p',wall=110,seconds=50,
                    verified=True,lan=True,missions=287,stations=73,level=51,local=0,players=0,
                    open_slots=1,game_state=4,gri_state=4)
        live=dict(net=1,players=0,local=0,limit=1,loading=0,identities=0,world='Interlude_P',
                  game='WillowCoopGameInfo',wall=112,seconds=52)
        log=[config,*station,*leg(1),*leg(2)[:-1],*left,marker]
        traffic=dict(eof=True,reopens=[(4,4),(20,21)],to_game=30,from_game=31)
        self.assertTrue(recovery_ready(log,[live],traffic))
        for bad in (log[:-1],log[1:],log+[marker],log[:-2]+[marker],
                    log+[dict(event='confirmed',leg=2)],log+[dict(event='failed',leg=2)]):
            self.assertFalse(recovery_ready(bad,[live],traffic))
        for k,v in dict(local=1,players=1,lan=False,stations=72,missions=286,verified=1,
                        level=1,open_slots=True,game_state=2,gri_state=2,seconds=float('nan')).items():
            self.assertFalse(recovery_ready(log[:-1]+[dict(marker,**{k:v})],[live],traffic))
        for k,v in dict(net=0,loading=1,local=1,players=1,identities=1,world='SanctuaryAir_P',
                        seconds=49,wall=124,limit=2).items():
            self.assertFalse(recovery_ready(log,[dict(live,**{k:v})],traffic))
        for change in (dict(eof=False),dict(from_game=21),dict(reopens=[])):
            self.assertFalse(recovery_ready(log,[live],dict(traffic,**change)))

    def test_native_timer_rejects_empty_or_combined_trials(self):
        for flags in ([],['--round-trip'],['--round-trip','--campaign-guest','--lan-ip'],
                      ['--round-trip','--campaign-guest','--travel-purge-window'],
                      ['--round-trip','--campaign-guest','--cleanup-before-departure']):
            with patch('sys.argv',['lab','.','steam-travel','--native-rejoin',*flags]):
                with self.assertRaisesRegex(SystemExit,'Native rejoin requires'):lab.main()

    def test_purge_window_is_an_exclusive_temporary_override(self):
        keys=b'TimeBetweenPurgingPendingKillObjects'
        data=b'\r\n[Engine.Engine]\r\nNetworkDevice=original\r\n'
        base=b'[Engine.Engine]\r\n'+keys+b'=60\r\n'
        changed=travel_purge_config(data,base)
        self.assertEqual(changed.replace(keys+b'=180\r\n',b''),data)
        for copy,original in ((data+data,base),(data,b''),(data+keys+b'=60',base),
                              (data,base+base),(data,base.replace(b'=60',b'=600'))):
            with self.assertRaises(ValueError):travel_purge_config(copy,original)
        for flags in ([],['--round-trip','--lan-ip'],['--round-trip','--cleanup-before-departure']):
            with patch('sys.argv',['lab','.','steam-travel','--travel-purge-window',*flags]):
                with self.assertRaisesRegex(SystemExit,'Purge window requires'):lab.main()

    def test_source_cleanup_requires_round_trip_with_default_driver(self):
        for flags in ([],['--round-trip','--lan-ip']):
            with patch('sys.argv',['lab','.','steam-travel','--cleanup-before-departure',*flags]):
                with self.assertRaisesRegex(SystemExit,'standard round-trip driver'):lab.main()

    def test_driver_comparison_limited_to_complete_round_trip_in_selection_mode(self):
        flags=('--lan-ip --via-loader --completed-world --guest-travel --terminal-reconnect '
               '--cleanup-before-rejoin --join-flow selection --refresh-before-travel --init-compatibility '
               '--world-seed --mission-track --early-journal --dlc-trace --discover --broadcast '
               '--reference-save sample.sav --private-audio --compare-init').split()
        for mode in ('--route-check --empty-lan-check',
                     '--campaign-guest --play-probe --shot-origin --instant-bullets'):
            with tempfile.TemporaryDirectory() as d:
                args=['lab',str(Path(d)/'missing'),'steam-travel',*flags,*mode.split()]
                with patch('sys.argv',args):
                    with self.assertRaisesRegex(SystemExit,'Join flow requires'):lab.main()
                with patch('sys.argv',args+['--round-trip']):
                    with self.assertRaises(FileNotFoundError):lab.main()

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
