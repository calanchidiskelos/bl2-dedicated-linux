from pathlib import Path
from types import SimpleNamespace as Record
from unittest.mock import Mock, patch
import json
import tempfile
import unittest
from dlc_trace import DlcTrace, dlc_label, dlc_collections


class DlcTraceTests(unittest.TestCase):
    def test_require_compatibility_and_no_rejects_for_explicit_trial(self):
        manager=Record(Class=Record(Name='WillowDownloadableContentManager'),Name='Manager_0',
                       InstalledContent=[],RejectedContent=[],AllContent=[],RefreshDLC=Mock(return_value=True),
                       bCanInstallCompatibilityContent=False,bDlcEnumOutstanding=False,bDlcOfferEnumOutstanding=False)
        engine=Record(DLCManager=manager,GamePlayers=[])
        world=Record(_path_name=lambda:'MenuMap.TheWorld',NetMode=1,TimeSeconds=4,
                     PreparingLevelNames=[],Game=Record(NumPlayers=1,MaxPlayers=1))
        hooks=Record(add_hook=Mock(),Type=Record(PRE=0,POST=1))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events'
            with self.assertRaises(ValueError):
                DlcTrace(path,hooks,compatibility=True)
            probe=DlcTrace(path,hooks,before=True,compatibility=True)
            self.assertFalse(probe.travel_ready(world,engine))
            manager.RefreshDLC.assert_not_called()
            world.Game.NumPlayers=0
            self.assertFalse(probe.travel_ready(world,engine))
            manager.InstalledContent=list(range(36))
            self.assertFalse(probe.travel_ready(world,engine))
            manager.bCanInstallCompatibilityContent=True
            manager.RejectedContent=[1]
            self.assertFalse(probe.travel_ready(world,engine))
            self.assertIsNone(probe.complete_at)
            manager.RejectedContent=[]
            with patch('dlc_trace.time.monotonic',side_effect=[12,19,19]):
                self.assertFalse(probe.travel_ready(world,engine))
                self.assertTrue(probe.travel_ready(world,engine))
            manager.RefreshDLC.assert_called_once_with(True,False)

    def test_request_in_empty_dedicated_menu_and_wait_for_enumeration(self):
        manager=Record(Class=Record(Name='WillowDownloadableContentManager'),Name='Manager_0',
                       InstalledContent=[],RejectedContent=[],AllContent=[],RefreshDLC=Mock(),
                       bDlcEnumOutstanding=False,bDlcOfferEnumOutstanding=False)
        engine=Record(DLCManager=manager,GamePlayers=[1])
        world=Record(_path_name=lambda:'MenuMap.TheWorld',NetMode=1,TimeSeconds=4,
                     PreparingLevelNames=[],Game=Record(NumPlayers=0,MaxPlayers=1))
        hooks=Record(add_hook=Mock(),Type=Record(PRE=0,POST=1))
        with tempfile.TemporaryDirectory() as tmp:
            probe=DlcTrace(Path(tmp)/'events',hooks,before=True)
            self.assertFalse(probe.travel_ready(world,engine))
            engine.GamePlayers=[]
            world.NetMode=0
            self.assertFalse(probe.travel_ready(world,engine))
            manager.RefreshDLC.assert_not_called()
            world.NetMode=1
            self.assertFalse(probe.travel_ready(world,engine))
            self.assertFalse(probe.travel_ready(world,engine))
            manager.bDlcEnumOutstanding=True
            manager.InstalledContent=[1]
            self.assertFalse(probe.travel_ready(world,engine))
            manager.bDlcEnumOutstanding=False
            with patch('dlc_trace.time.monotonic',return_value=10):
                self.assertFalse(probe.travel_ready(world,engine))
            with patch('dlc_trace.time.monotonic',return_value=17):
                self.assertTrue(probe.travel_ready(world,engine))
            manager.RefreshDLC.assert_called_once_with()

    def test_do_not_change_travel_without_extra_option(self):
        probe=DlcTrace.__new__(DlcTrace)
        probe.before=False
        self.assertTrue(probe.travel_ready(None,None))

    def test_require_menu_isolation_for_controls(self):
        from menu_view import MenuView
        for mode,display in [('0',':71'),('1',':192'),('1',':0')]:
            with patch.dict('os.environ',{'BL2_LAB_MENU':mode,'DISPLAY':display}):
                with self.assertRaises(RuntimeError):
                    MenuView()

    def test_reject_other_windows_or_stale_snapshot(self):
        from menu_view import MenuView
        with tempfile.TemporaryDirectory() as tmp:
            view=MenuView.__new__(MenuView)
            view.root=Path(tmp)
            view.last=None
            view.actions=0
            view.xdo=Mock(side_effect=['6','Other application'])
            self.assertIsNone(view.game())
            view.xdo=Mock()
            view.game=Mock(return_value='7')
            for command in ('enter','escape','tab','invalid'):
                (view.root/'next').write_text(command)
                view.check(Mock())
            view.xdo.assert_not_called()
            view.last='9'
            (view.root/'next').write_text('enter')
            view.check(Mock())
            view.xdo.assert_not_called()

    def test_only_known_folder_labels(self):
        self.assertEqual(dlc_label('X:/private/folder/ASTER/Compat/Content'),'Aster/compat')
        self.assertIsNone(dlc_label('Aster_test/private'))
        self.assertIsNone(dlc_label(12))

    def test_groups_skip_identity_and_unknown_text(self):
        entry=Record(Name='PRIVATE', Path='PRIVATE/Aster/LIC', FailureReason='PRIVATE',Result=Record(name='TestRejectCode'),
                     bCorrupt=False, UserKey='PRIVATE')
        data=dlc_collections(Record(InstalledContent=[entry],RejectedContent=[]))
        self.assertNotIn('PRIVATE',json.dumps(data))
        self.assertNotIn('UserKey',json.dumps(data))
        self.assertEqual(data['InstalledContent']['groups'][0]['labels'],['Aster/lic'])
        self.assertEqual(data['InstalledContent']['groups'][0]['flags']['Result'],'TestRejectCode')

    def test_only_poll_active_manager_and_deduplicate(self):
        hooks=Record(add_hook=Mock(),Type=Record(PRE=0,POST=1))
        manager=Record(InstalledContent=[], RejectedContent=[],RefreshDLC=Mock())
        world=Record(_path_name=lambda:'MenuMap.TheWorld', NetMode=0)
        engine=Record(DLCManager=manager,DLCEnumerator=Record(),GamePlayers=[1])
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'trace.jsonl'
            probe=DlcTrace(out,hooks)
            probe.poll(world,engine,'Tick')
            probe.poll(world,engine,'Tick')
            manager.RejectedContent=[Record(ContentName='PRIVATE')]
            probe.poll(world,engine,'Tick')
            manager.RefreshDLC.assert_not_called()
            self.assertNotIn('PRIVATE',out.read_text())
            rows=[json.loads(line) for line in out.read_text().splitlines()]
            self.assertEqual(len(rows),3)
            self.assertIsNone(rows[-1]['NamedDLCBundles'])
            self.assertEqual(rows[-1]['RejectedContent'],1)
            self.assertEqual(rows[-1]['world'],'menumap')

    def test_loader_commit_is_reported_without_raw_paths(self):
        hooks=Record(add_hook=Mock(),Type=Record(PRE=0,POST=1))
        engine=Record(DLCManager=Record(),DLCEnumerator=Record(),GamePlayers=[])
        world=Record(_path_name=lambda:'Loader.TheWorld',NetMode=1)
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'trace.jsonl'
            probe=DlcTrace(out,hooks)
            probe.poll(world,engine,'Tick')
            world.CommittedPersistentLevel=Record(_path_name=lambda:'Interlude_P.TheWorld:PRIVATE')
            probe.poll(world,engine,'Tick')
            world.CommittedPersistentLevel=Record(_path_name=lambda:'PRIVATE.TheWorld')
            probe.poll(world,engine,'Tick')
            data=out.read_text()
            self.assertNotIn('private',data.lower())
            rows=list(map(json.loads,data.splitlines()))
            self.assertEqual([x['level'] for x in rows if x.get('world')=='loader'],
                             [None,'interlude_p',None])

    def test_menu_arguments_are_independent(self):
        import runpy
        path=Path(__file__).with_name('options.py')
        args=['proton','/game/Launcher.exe','-BL2LabMenu','-NoLauncher','-some-old-flag']
        with patch.dict('os.environ',{'SteamAppId':'49520'}),patch('sys.argv',args):
            result=runpy.run_path(str(path))
        self.assertTrue(result['user_settings'])
        self.assertEqual(args[2:],['-NoLauncher','-log','-forcelogflush','-NoStartupMovies','-Windowed','-ResX=640','-ResY=360'])
