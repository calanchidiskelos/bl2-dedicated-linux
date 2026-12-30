"""Synthetic, offline fixtures. No client or SDK required."""
import json
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch
from garage_probe import garage_probe


class GarageTests(unittest.TestCase):
    def setUp(self):
        gri=Obj(PRIArray=[])
        game=Obj(Class=Obj(Name='WillowCoopGameInfo'),NumPlayers=0,MaxPlayers=1,GameReplicationInfo=gri)
        layer=Obj(PackageName='Interlude_Dynamic',LoadedLevel=object(),bIsVisible=False,bShouldBeLoaded=True)
        self.world=Obj(NetMode=1,Game=game,GRI=gri,PreparingLevelNames=[],StreamingLevels=[layer],
                       _path_name=lambda:'Interlude_P.TheWorld:PersistentLevel.WorldInfo_0')
        self.engine=Obj(GamePlayers=[])
        self.rows=[]
        self.objects={}
        self.sdk=Obj(find_object=lambda *a:self.engine,find_all=lambda name:self.objects.get(name,()))
        self.prefix='Interlude_Dynamic.TheWorld:PersistentLevel.'

    def run_probe(self):
        garage_probe(self.sdk,self.world,lambda **row:self.rows.append(row))

    def test_require_empty_dedicated_map(self):
        for obj,key,value in ((self.world.Game,'NumPlayers',1),(self.world,'NetMode',2),
                (self.world,'_path_name',lambda:'Other.TheWorld'),(self.world.GRI,'PRIArray',[1]),
                (self.engine,'GamePlayers',[1]),(self.world,'PreparingLevelNames',['Other'])):
            with patch.object(obj,key,value):self.run_probe()
        self.assertEqual(self.rows,[])

    def test_scoped_actor_and_event(self):
        def actor(name):
            return Obj(WorldInfo=self.world,bDeleteMe=False,bHidden=False,bCollideActors=True,
                       Class=Obj(Name='InterpActor'),_path_name=lambda:name)
        door=actor(self.prefix+'InterpActor_12')
        seq=self.prefix+'Main_Sequence.EllieGarage'
        event=Obj(Class=Obj(Name='SeqEvent_Touch'),Originator=door,_path_name=lambda:seq+'.SeqEvent_Touch_1',
                  bEnabled=False,CustomEnableCondition=Obj(LinkedObjective=Obj(Name='CollectCarParts')))
        self.objects['Engine.Sequence']=[Obj(_path_name=lambda:seq,SequenceObjects=[event])]
        self.objects['Engine.InterpActor']=[actor(self.prefix+'GarageDoor_0'),
             actor('Other.TheWorld:PersistentLevel.GarageDoor_offmap'),actor(self.prefix+'ElliePlayerController'),
             actor('Interlude_Unloaded.TheWorld:PersistentLevel.GarageDoor_unknown')]
        self.run_probe()
        self.assertEqual(len(self.rows),3)
        self.assertFalse(self.rows[0]['garage_layers'][0]['bIsVisible'])
        row,=self.rows[1]['garage_nodes']
        self.assertEqual(row['objective'],'CollectCarParts')
        self.assertFalse(row['bEnabled'])
        self.assertEqual(set(self.rows[2]['garage_actors']),{'Interlude_Dynamic.InterpActor_12',
                                                             'Interlude_Dynamic.GarageDoor_0'})
        self.assertNotIn('Controller',json.dumps(self.rows))
        self.assertTrue(door.bCollideActors)

    def test_loader_tracks_only_committed_interlude(self):
        self.world._path_name=lambda:'Loader.TheWorld:PersistentLevel.WorldInfo_0'
        self.run_probe()
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Other.TheWorld:PersistentLevel')
        self.run_probe()
        self.assertFalse(self.rows)
        self.world.CommittedPersistentLevel=Obj(_path_name=lambda:'Interlude_P.TheWorld:PersistentLevel')
        self.run_probe()
        self.assertEqual(self.rows[0]['garage_layers'][0]['package'],'interlude_dynamic')

    def test_bound_scan_and_missing_classes(self):
        self.objects['Engine.InterpActor']=[None]*1000
        self.objects['Engine.Sequence']=None
        self.run_probe()
        self.assertEqual(self.rows[-1]['garage_examined']['Engine.InterpActor'],600)
        self.assertIsNone(self.rows[-1]['garage_examined']['Engine.Sequence'])
        self.assertEqual(self.rows[-1]['garage_limits'],['Engine.InterpActor'])
