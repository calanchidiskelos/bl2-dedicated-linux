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

    def upstream_setup(self):
        prefix='Interlude_Dynamic.TheWorld:PersistentLevel.Main_Sequence'
        root=self.items['Engine.SeqAct_Interp'][0]
        root._path_name=lambda:prefix+'.SeqAct_Interp_3'
        def link(to):
            return [Obj(bDisabled=False,LinkDesc='private',Links=[Obj(LinkedOp=to,InputLinkIdx=1)])]
        gate=Obj(_path_name=lambda:prefix+'.SeqAct_Gate_4',bOpen=False,OutputLinks=link(root))
        custom=Obj(_path_name=lambda:prefix+'.SeqAct_private_9',ObjComment='private',
                   OutputLinks=link(gate))
        self.event.OutputLinks=link(custom)
        outside=Obj(_path_name=lambda:'Interlude_Audio.TheWorld:PersistentLevel.SeqAct_Log_42',
                    OutputLinks=link(root))
        parent=Obj(_path_name=lambda:prefix,SequenceObjects=[root,gate,custom,self.event,outside])
        self.items['Engine.Sequence']=[parent]
        return root,gate,parent

    def test_upstream_only_in_the_same_sequence_without_user_labels(self):
        root,gate,parent=self.upstream_setup()
        first=self.sample()['upstream']
        self.assertEqual(first['root'],0)
        self.assertEqual([x['id'] for x in first['nodes']],[0,1,2,3])
        self.assertEqual([x['kind'] for x in first['nodes']],
                         ['SeqAct_Interp_3','SeqAct_Gate_4','other','SeqEvent_LevelLoaded_10'])
        self.assertTrue(first['nodes'][3]['condition']['roland'])
        self.assertTrue(first['nodes'][3]['condition']['prison_objective'])
        self.assertFalse(first['nodes'][1]['bOpen'])
        self.assertEqual(first['edges'][0],dict(src=1,dst=0,output=0,input=1,bDisabled=False))
        self.assertNotIn('private',json.dumps(first,allow_nan=False))
        root.ParentSequence=parent
        del self.items['Engine.Sequence']
        self.assertEqual(first,self.sample()['upstream'])
        gate.bOpen=True
        self.assertTrue(self.sample()['upstream']['nodes'][1]['bOpen'])

    def test_upstream_bounds_and_cycles_preserve_the_door_probe(self):
        root,gate,parent=self.upstream_setup()
        gate.OutputLinks[0].Links.append(Obj(LinkedOp=gate))
        parent.SequenceObjects.extend([None]*400)
        result=self.sample()['upstream']
        self.assertTrue(result['limited'])
        self.assertEqual(len(result['nodes']),4)
        self.assertEqual(len(result['edges']),4)
        del self.items['Engine.Sequence']
        result=self.sample()
        self.assertTrue(result['upstream']['unavailable'])
        self.assertIn('SeqAct_Interp_3',result['bindings'])
