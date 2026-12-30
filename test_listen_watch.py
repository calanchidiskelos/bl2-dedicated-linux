"""Synthetic listen-server lifecycle. No app, profile or network required."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from init_watch import InitWatch, iw_character, iw_remote_pri
from join_flow import JoinFlow


class Obj(SimpleNamespace):
    # Unreal objects are identified by reference, not by their field values.
    __eq__=object.__eq__
    __ne__=object.__ne__


class Opaque:
    def __getattribute__(self,name):
        raise AssertionError('Should not read arguments')


class ListenWatchTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'events'
        self.world=Obj(NetMode=2,Game=Obj(NumPlayers=2,MaxPlayers=4),
                       PreparingLevelNames=[],GRI=Obj(PRIArray=[]),
                       _path_name=lambda:'Interlude_P.TheWorld')
        self.host=self.player(50)
        self.remote=self.player(51)
        self.local=Obj(Actor=self.host)
        self.engine=Obj(GamePlayers=[self.local])
        self.sdk=Obj(find_object=lambda *args:self.engine)
        self.watch=InitWatch(self.path,self.sdk,guest=True,listen=True)

    def player(self,level):
        pri=Obj(ExpLevel=level,bSaveGameLoaded=True,bIsSaving=False,PlayerName='private-name')
        pc=Obj(Class=Obj(Name='WillowPlayerController'),PlayerReplicationInfo=pri,
               bDeleteMe=False,WorldInfo=self.world,GetExpLevelLoadedFromSavedGame=lambda:level,
               GetCurrentPlaythrough=lambda:2,MissionPlaythroughs=[1,2,3])
        pri.Owner=pc
        pc.Pawn=Obj(Controller=pc,WorldInfo=self.world,bDeleteMe=False,Weapon=Obj(),
                    GetExpLevel=lambda:level,InvManager=Obj(Backpack=['private-item']))
        self.world.GRI.PRIArray.append(pri)
        return pc

    def rows(self):
        raw=self.path.read_text()
        self.assertNotIn('private',raw)
        return [json.loads(line) for line in raw.splitlines()]

    def test_explicit_mode_and_pri_order(self):
        with self.assertRaises(ValueError):
            InitWatch(self.path,self.sdk,listen=True)
        self.assertIsNone(iw_character(self.world,self.engine))
        self.host.GetExpLevelLoadedFromSavedGame=Mock(side_effect=AssertionError)
        for _ in range(2):
            self.world.GRI.PRIArray.reverse()
            state=iw_character(self.world,self.engine,listen=True)
            self.assertEqual((state['save_level'],state['level'],state['pri_level']),(51,51,51))
            self.assertEqual(state['backpack'],1)
            self.assertTrue(state['weapon'])
        self.host.GetExpLevelLoadedFromSavedGame.assert_not_called()

    def test_normal_publication_observer_only_reads_remote_state(self):
        with self.assertRaises(ValueError):JoinFlow(self.path,self.watch,'selection')
        flow=JoinFlow(self.path,self.watch,'observe')
        self.world._path_name=lambda:'Loader.TheWorld'
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld')
        self.remote.GetStateName=lambda:'PlayerLobby'
        self.host.GetStateName=Mock(side_effect=AssertionError)
        event=flow.hook('ClientPublishCachedSaveGameToPRI','pre')
        for pc in (self.host,self.remote):event(pc,Opaque(),None,Opaque())
        self.world.CommittedPersistentLevel=None
        event(self.remote,Opaque(),None,Opaque())
        self.host.GetStateName.assert_not_called()
        line,=[r for r in self.rows() if 'join_event' in r]
        self.assertEqual(line['guest_state'],'PlayerLobby')
        self.assertEqual(line['players'],2)

    def test_fail_closed_on_stale_or_ambiguous_controller(self):
        first,second=self.world.GRI.PRIArray
        for obj,key,value in (
                (self.local,'Actor',None),(self.engine,'GamePlayers',[]),
                (self.engine,'GamePlayers',[self.local,self.local]),
                (self.world,'NetMode',1),(self.world,'NetMode',0),
                (self.world,'PreparingLevelNames',['private-level']),
                (self.world.Game,'NumPlayers',1),(self.world.Game,'NumPlayers',3),
                (self.world.GRI,'PRIArray',[first]),(self.world.GRI,'PRIArray',[second,second]),
                (self.world.GRI,'PRIArray',[first,second,second]),
                (self.host,'bDeleteMe',True),(self.remote,'WorldInfo',Obj()),
                (self.remote,'PlayerReplicationInfo',first),(first,'Owner',None),
                (second,'Owner',self.host),(second,'Owner',None)):
            with self.subTest(field=key),patch.object(obj,key,value):
                self.assertIsNone(iw_remote_pri(self.world,self.engine,listen=True))
                self.assertEqual(self.watch.listen_role(self.remote),'unknown')

    def test_only_confirmed_peer_enters_guest_counters(self):
        names=set().union(*self.watch.guest_events.values())
        self.assertEqual(len(names),29)
        for name in names:
            receiver=(Obj(Class=Obj(Name='MissionTracker')) if name in
                      self.watch.guest_events['WillowGame.MissionTracker'] else self.remote)
            hook=self.watch.guest_observer(name)
            self.assertIsNone(hook(receiver,Opaque(),True,Opaque()))
        check=self.watch.guest_observer('CanSaveGame')
        check(self.host,Opaque(),False,Opaque())
        with patch.object(self.remote,'PlayerReplicationInfo',None):
            check(self.remote,Opaque(),None,Opaque())
        self.assertEqual(len(self.watch.guest_counts),27)
        self.assertEqual(self.watch.host_counts,dict(CanSaveGame=1))
        self.assertEqual(self.watch.unknown_counts,
                         dict(CanSaveGame=1,SendMissionData=1,RemoteUpdateMissionData=1))
        self.assertEqual(self.watch.guest_checks['CanSaveGame'],dict(yes=1,no=0,unknown=0))
        self.assertEqual(self.watch.host_checks['CanSaveGame'],dict(yes=0,no=1,unknown=0))
        self.assertEqual(self.watch.unknown_checks['CanSaveGame'],dict(yes=0,no=0,unknown=1))
        self.assertEqual(sum('guest_event' in x for x in self.rows()),27)

    def test_normal_lifecycle_boundaries_and_new_world(self):
        saved=self.watch.guest_observer('SaveGame')
        saved(self.host,Opaque(),None,Opaque())
        with patch.object(self.world.Game,'NumPlayers',1):
            self.watch.guest_boundary('prelogin',self.world,self.engine)
            self.watch.character_tick(self.world,self.engine)
            self.assertEqual(self.watch.character_samples,0)
        with patch.object(self.world,'_path_name',lambda:'MenuMap.TheWorld'):
            self.watch.character_tick(self.world,self.engine)
        self.watch.character_deadline=0
        self.watch.character_tick(self.world,self.engine)
        saved(self.remote,Opaque(),None,Opaque())
        self.watch.before_logout(self.world,self.engine)
        with patch.object(self.world.Game,'NumPlayers',1):
            self.watch.guest_boundary('after_logout',self.world,self.engine)
        pre,post=[x for x in self.rows() if 'guest_boundary' in x]
        self.assertEqual(pre['observed_events'],{})
        self.assertEqual(pre['host_events'],dict(SaveGame=1))
        self.assertEqual(post['observed_events'],dict(SaveGame=1))
        self.assertEqual(post['players'],1)
        self.assertEqual([x['listen_world'] for x in self.rows() if 'character' in x],
                         ['menumap','interlude_p'])
        before,=[x['before_logout'] for x in self.rows() if 'before_logout' in x]
        self.assertEqual(before,dict(loaded=True,pri_level=51,saving=False))


if __name__=='__main__':
    unittest.main()
