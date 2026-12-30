"""Synthetic, fully completed journal with no active mission or host."""
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from world_seed import WorldSeed


class CompletedWorldTests(unittest.TestCase):
    def setUp(self):
        names=['GD_Trial.M_'+str(i) for i in range(287)]
        rows=[dict(name=n,status=4,stage=50,progress=[512],index=2,heard=True,
                   subsets=[],dlc=0) for n in names]
        rows[0]['index']=-1
        rows[-1].update(subsets=[0,1],dlc=1)
        self.seed=dict(mode=2,level=50,active=None,complete=True,missions=rows)
        self.calls=[]
        sdk=Obj(make_struct=lambda kind:Obj(ActiveObjectiveSet=None,SubObjectiveSets=[]),
                find_object=Mock(side_effect=AssertionError))
        self.probe=WorldSeed(sdk,Obj(log=lambda **k:self.calls.append(k)),self.seed,'Interlude_P')
        self.table={}
        for n in reversed(names):
            mission=Obj(Class=Obj(Name='MissionDefinition'),_path_name=lambda n=n:n,
                        ObjectiveDefs=[object()],ObjectiveSetDefs=[object() for _ in range(3)],GameStage=0)
            self.table[n]=Obj(MissionDef=mission,Status=0,ObjectivesProgress=[],
                              ActiveObjectiveSet=None,SubObjectiveSets=[])
        self.tracker=Obj(ActiveMission=None,bDataValidated=False,
                         MissionList=list(self.table.values()),SetActiveMission=Mock(),
                         GetActiveMission=lambda:None,
                         GetMissionStatus=lambda m:self.table[m._path_name()].Status)
        group=Obj(_path_name=lambda:'WillowGame.MissionObjectiveSetDefinition')
        self.sub=Obj(Class=Obj(Name='ObjectProperty'),PropertyClass=group)
        active=Obj(Name='ActiveObjectiveSet',PropertyClass=group)
        subsets=Obj(Name='SubObjectiveSets',Inner=self.sub)
        arg=Obj(Name='InMissionList',Inner=Obj(Struct=Obj(_properties=lambda:[active,subsets])))
        fn=Obj(_path_name=lambda:'WillowGame.MissionTracker:InitializeWorldMissionState',
               _properties=lambda:[arg])
        self.tracker.InitializeWorldMissionState=Mock(_func=fn,side_effect=self.initialize)
        self.gri=Obj(mode=0,GetCurrPlaythrough=lambda:self.gri.mode,
                     SetCurrentPlaythrough=Mock(side_effect=lambda pc,n:setattr(self.gri,'mode',n)))

    def test_completed_campaign_rejects_lost_mission_levels(self):
        self.probe.apply(self.gri,self.tracker)
        self.table['GD_Trial.M_0'].MissionDef.GameStage=0
        self.probe.snapshot(self.gri,self.tracker)
        self.assertFalse(self.probe.verified)

    def initialize(self,entries,filtered,pc):
        self.assertIsNone(pc)
        self.assertEqual(filtered,[])
        self.assertEqual(len(entries),287)
        for entry in entries:
            self.assertFalse(entry.bNeedsRewards)
            self.assertEqual(entry.Status,4)
            item=self.table[entry.MissionDef._path_name()]
            item.Status=entry.Status
            item.ActiveObjectiveSet=entry.ActiveObjectiveSet
            item.ObjectivesProgress=list(entry.ObjectivesProgress)
            item.SubObjectiveSets=list(entry.SubObjectiveSets)
            item.MissionDef.GameStage=entry.GameStage
        self.tracker.bDataValidated=True
        return True

    def test_apply_and_retain_without_tracking_a_mission(self):
        self.probe.apply(self.gri,self.tracker)
        self.assertTrue(self.probe.verified)
        self.tracker.InitializeWorldMissionState.assert_called_once()
        self.tracker.SetActiveMission.assert_not_called()
        self.assertIsNone(self.table['GD_Trial.M_0'].ActiveObjectiveSet)
        last=self.table['GD_Trial.M_286']
        self.assertEqual(last.SubObjectiveSets,last.MissionDef.ObjectiveSetDefs[:2])
        self.assertEqual(last.ObjectivesProgress,[512])
        self.assertEqual(self.calls[-1]['subsets'],287)
        self.assertTrue(self.calls[-1]['no_active'])
        self.assertFalse(self.calls[-1]['selected'])
        self.assertNotIn('GD_Trial',str(self.calls))
        for obj,key,value in [(last,'SubObjectiveSets',[]),(last,'ObjectivesProgress',[0]),
                              (last,'ActiveObjectiveSet',None),(last,'Status',1),
                              (self.tracker,'ActiveMission',last.MissionDef),
                              (self.tracker,'GetActiveMission',lambda:last.MissionDef),
                              (self.tracker,'bDataValidated',False)]:
            with self.subTest(field=key),patch.object(obj,key,value):
                self.probe.snapshot(self.gri,self.tracker)
                self.assertFalse(self.probe.verified)

    def test_inherited_difficulty_without_overwriting_world(self):
        self.gri.mode=2
        self.probe.apply(self.gri,self.tracker,inherited_mode=True)
        self.assertTrue(self.probe.verified)
        self.probe.apply(self.gri,self.tracker,inherited_mode=True)
        self.assertFalse(self.probe.verified)
        self.gri.SetCurrentPlaythrough.assert_not_called()
        self.tracker.InitializeWorldMissionState.assert_called_once()

    def test_incomplete_or_unexpected_target_never_changes_mode(self):
        for obj,key,value in [(self.tracker,'MissionList',self.tracker.MissionList[:-1]),
                              (self.tracker,'ActiveMission',object()),
                              (self.tracker,'bDataValidated',True),
                              (self.tracker,'GetActiveMission',lambda:object()),
                              (self.sub.Class,'Name','IntProperty'),
                              (self.sub,'PropertyClass',None),
                              (self.tracker.MissionList[-1],'MissionDef',None)]:
            with self.subTest(field=key),patch.object(obj,key,value):
                self.probe.apply(self.gri,self.tracker)
                self.assertFalse(self.probe.verified)
        for invalid in [[-1],[0,0],[3]]:
            with patch.dict(self.seed['missions'][-1],subsets=invalid):
                self.probe.apply(self.gri,self.tracker)
                self.assertFalse(self.probe.verified)
        self.gri.SetCurrentPlaythrough.assert_not_called()
        self.tracker.InitializeWorldMissionState.assert_not_called()
        self.tracker.SetActiveMission.assert_not_called()
        self.assertTrue(any(x.get('missing_count')==1 for x in self.calls))
        self.assertNotIn('GD_Trial',str(self.calls))

    def test_reject_incomplete_journal_before_sdk_calls(self):
        rows=self.seed['missions']
        for data in [dict(active='selected'),dict(mode=1),dict(missions=rows[:-1]),
                     dict(missions=rows[:-1]+[rows[0]]),
                     dict(missions=rows[:-1]+[dict(rows[-1],status=1)])]:
            with self.subTest(keys=list(data)),self.assertRaises(ValueError):
                WorldSeed(None,None,dict(self.seed,**data),'Interlude_P')

    def test_engine_rejection_never_activates_or_retries(self):
        self.tracker.InitializeWorldMissionState.side_effect=lambda *args:False
        self.probe.apply(self.gri,self.tracker)
        self.assertFalse(self.probe.accepted)
        self.assertFalse(self.probe.verified)
        self.tracker.InitializeWorldMissionState.assert_called_once()
        self.tracker.SetActiveMission.assert_not_called()
