"""Synthetic dedicated save-transfer observations, without a game or save files."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as Record
import unittest
from unittest.mock import patch

from init_watch import InitWatch


class AdmissionTimings(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'startup.jsonl'
        self.engine=Record(GamePlayers=[])
        self.world=Record(NetMode=1,Game=Record(MaxPlayers=1,NumPlayers=0),GRI=Record())
        self.watch=InitWatch(self.path,Record(),guest=True)

    def rows(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_three_admissions_without_intermediate_logout(self):
        names=('CreateSaveGameReplicationChannel','NotifyReceivedSaveGameChannel',
               'ClientPublishCachedSaveGameToPRI','ServerUpdatePRIWithSaveGame',
               'ClientApplySaveGame','ServerSetSaveGameData','ServerSetItemSaveGameData',
               'ServerSetWeaponSaveGameData','ServerSetInventorySlotSaveGameData',
               'ServerItemSaveGameDataCompleted','ServerSkillSaveGameDataCompleted',
               'ApplyPlayerSaveGameData','ApplyWeaponSaveGameData','ApplyInventorySaveGameData',
               'NotifyClosedSaveGameChannel')
        hooks=[self.watch.guest_observer(name) for name in names]
        with patch('init_watch.time.monotonic') as clock:
            for admission in (1,2,3):
                start=self.watch.start+100*admission
                clock.return_value=start
                self.watch.guest_boundary('prelogin',self.world,self.engine)
                for i,callback in enumerate(hooks,1):
                    for offset in (0,0.5):
                        clock.return_value=start+i+offset
                        callback('private-object','private-argument','private-return','private-function')
        rows=self.rows()
        self.assertEqual([r['guest_event'] for r in rows if 'guest_event' in r],list(names))
        self.assertEqual([(r['admission'],r['save_first'],r['since_prelogin']) for r in rows
                          if 'save_first' in r],
                         [(n,name,i) for n in (1,2,3) for i,name in enumerate(names,1)])
        self.assertEqual(self.watch.guest_counts,{name:6 for name in names})
        self.assertEqual([r['observed_events'] for r in rows if 'guest_boundary' in r],
                         [{},{name:2 for name in names},{name:4 for name in names}])
        self.assertNotIn('private',self.path.read_text())

    def test_only_dedicated_single_slot_intervals(self):
        callback=self.watch.guest_observer('ClientApplySaveGame')
        callback(None,None,None,None)
        for obj,key,value in ((self.world,'NetMode',2),(self.engine,'GamePlayers',[1]),
                              (self.world.Game,'MaxPlayers',2),(self.world.Game,'NumPlayers',1)):
            with patch.object(obj,key,value):
                self.watch.guest_boundary('prelogin',self.world,self.engine)
                callback(None,None,None,None)
        self.watch.guest_boundary('prelogin',self.world,self.engine)
        callback(None,None,None,None)
        self.watch.guest_boundary('after_logout',self.world,self.engine)
        self.watch.guest_observer('NotifyClosedSaveGameChannel')(None,None,None,None)
        self.assertEqual([(r['admission'],r['save_first']) for r in self.rows() if 'save_first' in r],
                         [(1,'ClientApplySaveGame')])
        self.assertEqual(sum('guest_event' in r for r in self.rows()),2)

    def test_listen_session_keeps_only_its_original_events(self):
        watch=InitWatch(self.path,Record(),guest=True,listen=True)
        self.world.Game.NumPlayers=1
        with patch('init_watch.iw_listen_host',return_value=object()), \
                patch.object(watch,'listen_role',return_value='guest'):
            watch.guest_boundary('prelogin',self.world,self.engine)
            watch.guest_observer('ServerSetSaveGameData')(None,None,None,None)
        self.assertFalse(any('save_first' in row for row in self.rows()))
        self.assertEqual(watch.guest_counts,{'ServerSetSaveGameData':1})

    def test_log_cap_preserves_counts(self):
        self.watch.guest_boundary('prelogin',self.world,self.engine)
        self.watch.n=499
        for name in ('ClientApplySaveGame','ServerSetSaveGameData','CanSaveGame'):
            self.watch.guest_observer(name)(None,None,False,None)
        self.assertEqual(self.watch.n,500)
        self.assertEqual([r['save_first'] for r in self.rows() if 'save_first' in r],
                         ['ClientApplySaveGame'])
        self.assertEqual(self.watch.guest_counts['ServerSetSaveGameData'],1)
        self.assertEqual(self.watch.guest_checks['CanSaveGame']['no'],1)
