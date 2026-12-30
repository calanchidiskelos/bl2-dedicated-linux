import json
import unittest
from types import SimpleNamespace as Obj
from compare_garage import CompareGarage


class CompareGarageTests(unittest.TestCase):
    def setUp(self):
        self.sdk=Obj(find_all=lambda key:self.items[key])
        self.world=Obj(_path_name=lambda:'Interlude_P.TheWorld:PersistentLevel.WorldInfo_0')
        self.probe=CompareGarage(self.sdk,None)
        def actor(name,**kwargs):
            return Obj(_path_name=lambda:'Interlude_Dynamic.TheWorld:PersistentLevel.'+name,**kwargs)
        self.door=actor('InterpActor_12',Tag='GarageDoor',WorldInfo=self.world,bDeleteMe=False,
                        Location=Obj(X=3,Y=2,Z=5),bBlockActors=True)
        link=Obj(LinkedVariables=[Obj(ObjValue=self.door)])
        action=actor('Main_Sequence.SeqAct_Interp_7',VariableLinks=[link],Position=.5)
        cond=Obj(LinkedMission=Obj(Name='M_Ep6_RescueRoland'),LinkedObjective=Obj(Name='GetToThePrisonBot'))
        self.event=actor('Main_Sequence.SeqEvent_LevelLoaded_10',CustomEnableCondition=cond,
                         ActivateCount=0,bEnabled=True,OutputLinks=[Obj(Links=[Obj(LinkedOp=action)])])
        self.items={'Engine.InterpActor':[self.door],'Engine.SeqEvent_LevelLoaded':[self.event],
                    'Engine.SeqAct_Interp':[action]}

    def sample(self):
        return self.probe.sample(self.world,None,Obj(Name='private'))

    def test_compare_committed_map(self):
        first=self.sample()
        self.world._path_name=lambda:'Loader.TheWorld:PersistentLevel.WorldInfo_1'
        self.assertTrue(self.sample()['skipped'])
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld:PersistentLevel')
        self.assertEqual(self.sample(),first)
        self.door.Location.Z=600
        self.event.ActivateCount=1
        second=self.sample()
        self.assertEqual(first['doors']['InterpActor_12']['xyz'],[3,2,5])
        self.assertEqual(second['doors']['InterpActor_12']['xyz'],[3,2,600])
        row=second['events']['SeqEvent_LevelLoaded_10']
        self.assertEqual(row['count'],1)
        self.assertEqual(second['bindings'][row['outputs'][0]]['doors'],['InterpActor_12'])
        self.assertNotIn('private',json.dumps(second))

    def test_bound_and_filter(self):
        self.items['Engine.SeqEvent_LevelLoaded']=[None]*601
        del self.items['Engine.SeqAct_Interp']
        self.door.Location.Z=float('nan')
        result=self.sample()
        self.assertEqual(result['limits'],['SeqEvent_LevelLoaded'])
        self.assertEqual(result['unavailable'],['SeqAct_Interp'])
        self.assertIsNone(result['doors']['InterpActor_12']['xyz'])
        json.dumps(result,allow_nan=False)
        self.door.WorldInfo=None
        self.assertEqual(self.sample()['doors'],{})
