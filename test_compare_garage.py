import json
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch
from compare_garage import CompareGarage, cg_receiver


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

    def test_upstream_class_and_related_behavior_never_expose_event_labels(self):
        root,gate,parent=self.upstream_setup()
        def cls(name):return Obj(_path_name=lambda:name)
        root.Class=cls('Engine.SeqAct_Interp')
        gate.Class=cls('Engine.SeqEvent_RemoteEvent')
        gate.EventName='private'
        gate.Behavior=Obj(Class=cls('WillowGame.Behavior_TriggerEvent'),Name='private')
        gate.Originator=Obj(Name='private')
        gate.bPlayerOnly=True
        gate.Behaviors=[Obj(Class=cls('External.SeqAct_private')),Obj(Class=cls('Engine.private'))]
        parent.SequenceObjects[2].Class=cls('Engine.SeqAct_ActivateRemoteEvent')
        parent.SequenceObjects[2].EventName=gate.EventName
        result=self.sample()
        event=result['upstream']['nodes'][1]
        self.assertEqual(event['class'],'Engine.SeqEvent_RemoteEvent')
        self.assertEqual(event['local_senders'],1)
        self.assertTrue(event['has_originator'] and event['bPlayerOnly'])
        self.assertEqual(event['linked_classes'],['Engine.SeqAct_Interp','WillowGame.Behavior_TriggerEvent'])
        self.assertNotIn('private',json.dumps(result))

    def test_nonstock_or_instance_paths_are_never_reported_as_classes(self):
        root,gate,parent=self.upstream_setup()
        for path in ('Engine.SeqEvent_Test:private','Other.SeqEvent_Test',
                     'WillowGame.private','Engine.SeqEvent_'+'x'*81):
            gate.Class=Obj(_path_name=lambda:path)
            self.assertNotIn('class',self.sample()['upstream']['nodes'][1])
        gate.Class=Obj(_path_name=lambda:'WillowGame.WillowSeqEvent_Behavior')
        self.assertEqual(self.sample()['upstream']['nodes'][1]['class'],gate.Class._path_name())

    def mission_remote_setup(self):
        root,gate,parent=self.upstream_setup()
        def schema(kind):
            props=[Obj(Name=k,Class=Obj(Name=v)) for k,v in (
                ('InMission','ObjectProperty'),('CustomMissionEvent','NameProperty'),
                ('bOneShot','BoolProperty'),('private','StrProperty'),('Evil.Event','StrProperty'))]
            return Obj(_path_name=lambda:'WillowGame.'+kind,_properties=lambda:props)
        mission=Obj(Class=schema('MissionDefinition'),Name='M_Ep6_RescueRoland',
                    _path_name=lambda:'GD_private.M_Ep6_RescueRoland')
        gate.Class=schema('WillowSeqEvent_MissionRemoteEvent')
        gate.InMission=mission
        gate.CustomMissionEvent='private label'
        nested=Obj(Class=schema('Behavior_TriggerMissionEvent'),InMission=mission,
                   CustomMissionEvent='Private Label',Name='private object')
        sender=parent.SequenceObjects[2]
        sender.Class=schema('SeqAct_ApplyBehavior')
        sender.Behavior=nested
        return gate,sender,nested

    def test_mission_event_matches_without_emitting_labels_or_object_paths(self):
        gate,sender,nested=self.mission_remote_setup()
        def details():
            return self.sample()['upstream']['nodes'][1]['mission_event']
        data=details()
        self.assertEqual(data['fields'],dict(InMission='ObjectProperty',CustomMissionEvent='NameProperty'))
        self.assertEqual(data['roland'],dict(InMission=True))
        self.assertEqual(data['matches'],[dict(node=2,kind='WillowGame.Behavior_TriggerMissionEvent',
                                              same_mission=True,roland=dict(InMission=True))])
        self.assertNotIn('private',json.dumps(data).lower())
        nested.InMission=Obj(Class=gate.InMission.Class,Name='private',_path_name=lambda:'private.other')
        self.assertFalse(details()['matches'][0]['same_mission'])
        nested.CustomMissionEvent='private other'
        self.assertEqual(details()['matches'],[])
        gate.CustomMissionEvent=nested.CustomMissionEvent='None'
        self.assertFalse(details()['has_event'])
        self.assertEqual(details()['matches'],[])

    def test_remote_sender_search_limited_to_known_classes_and_bounded(self):
        gate,sender,nested=self.mission_remote_setup()
        sender.Behaviors=[nested]*20
        sender.Behavior=None
        result=self.sample()['upstream']
        self.assertTrue(result['limited'])
        self.assertEqual(len(result['nodes'][1]['mission_event']['matches']),8)
        nested.Class=Obj(_path_name=lambda:'Unknown.Behavior_TriggerMissionEvent')
        result=self.sample()['upstream']
        self.assertEqual(result['nodes'][1]['mission_event']['matches'],[])

    def receiver_setup(self):
        root,event,parent=self.upstream_setup()
        def cls(name):return Obj(_path_name=lambda:name)
        mission=Obj(Class=cls('WillowGame.MissionDefinition'),Name='M_Ep6_RescueRoland',
                    _path_name=lambda:'GD_test.M_Ep6_RescueRoland')
        root.Class=cls('Engine.SeqAct_Interp')
        root.bActive=root.bIsPlaying=root.bPaused=False
        root.Position=root.ActivateCount=0
        second=Obj(_path_name=lambda:'Interlude_Dynamic.TheWorld:PersistentLevel.InterpActor_21',
                   Tag='GarageDoor',WorldInfo=self.world,bDeleteMe=False)
        root.VariableLinks[0].LinkedVariables.append(Obj(ObjValue=second))
        event.Class=cls('WillowGame.WillowSeqEvent_MissionRemoteEvent')
        event._path_name=lambda:parent._path_name()+'.WillowSeqEvent_MissionRemoteEvent_2'
        event.AssociatedMissionDefinition=mission
        event.bEnabled=event.bRegistered=True
        event.bActive=event.bPlayerOnly=event.bClientSideOnly=False
        event.ActivateCount=0
        event.EventName='TestOnly'
        event.InputLinks=[]
        event.VariableLinks=[]
        event.OutputLinks[0].bHasImpulse=False
        event.OutputLinks[0].Links[0].InputLinkIdx=0
        parent.SequenceObjects=[root,event]
        self.items[event.Class._path_name()]=[event]
        self.resolve=lambda:cg_receiver(self.sdk,self.world,mission)
        return root,event,parent

    def test_find_only_original_untriggered_receiver(self):
        root,event,parent=self.receiver_setup()
        self.items[event.Class._path_name()].extend([
            Obj(_path_name=lambda:'WillowGame.Default__WillowSeqEvent_MissionRemoteEvent'),
            Obj(_path_name=lambda:'Other.Another',AssociatedMissionDefinition=object(),EventName=event.EventName)])
        self.assertIs(self.resolve(),event)
        root.ParentSequence=parent
        self.assertIs(self.resolve(),event)
        self.assertEqual(event.ActivateCount,0)
        self.assertEqual(root.Position,0)
        self.assertFalse(root.bIsPlaying)

    def test_animation_number_belongs_to_a_sequence(self):
        root,event,parent=self.receiver_setup()
        other=Obj(_path_name=lambda:parent._path_name()+'.Other.SeqAct_Interp_3',
                  VariableLinks=[Obj(LinkedVariables=[Obj(ObjValue=self.door)])])
        self.items['Engine.SeqAct_Interp'].append(other)
        self.assertIs(self.resolve(),event)
        other.VariableLinks=root.VariableLinks
        with self.assertRaisesRegex(ValueError,'garage_animation'):self.resolve()

    def test_reject_uncertain_or_already_triggered_receiver(self):
        root,event,parent=self.receiver_setup()
        pin=event.OutputLinks[0]
        second=root.VariableLinks[0].LinkedVariables[1].ObjValue
        wrong=Obj(Name=event.AssociatedMissionDefinition.Name)
        for obj,key,value in (
                (second,'WorldInfo',object()),(second,'bDeleteMe',True),(self.door,'Tag','Other'),
                (root,'VariableLinks',[]),(root,'bIsPlaying',True),(root,'Position',1),
                (event,'AssociatedMissionDefinition',wrong),(event,'bActive',True),(event,'bEnabled',False),
                (event,'bRegistered',False),(event,'bPlayerOnly',True),(event,'bClientSideOnly',True),
                (event,'ActivateCount',1),(event,'EventName','None'),(event,'OutputLinks',[pin,pin]),
                (pin,'bHasImpulse',True),(pin,'bDisabled',True),(pin.Links[0],'InputLinkIdx',1),
                (pin,'Links',pin.Links+[Obj(LinkedOp=object(),InputLinkIdx=0)]),
                (parent,'SequenceObjects',[root,event,Obj(OutputLinks=[pin])])):
            with self.subTest(key=key),patch.object(obj,key,value),self.assertRaises(ValueError):
                self.resolve()

    def test_reject_ambiguous_or_incomplete_receiver_catalog(self):
        root,event,parent=self.receiver_setup()
        duplicate=Obj(_path_name=lambda:'Other.TheWorld:PersistentLevel.Event_2',
                      AssociatedMissionDefinition=event.AssociatedMissionDefinition,
                      EventName=event.EventName.swapcase(),bEnabled=False)
        for values in ([],[event,duplicate],[event]*513,[event,Obj()]):
            with patch.dict(self.items,{event.Class._path_name():values}),self.assertRaises(ValueError):
                self.resolve()
        self.items['Engine.SeqAct_Interp'].append(root)
        with self.assertRaises(ValueError):self.resolve()
