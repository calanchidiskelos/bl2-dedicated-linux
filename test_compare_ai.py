import json
import unittest
from compare_ai import CompareAI


class Fixture:
    def __init__(self,**fields):
        self.__dict__.update(fields)


class CompareAITests(unittest.TestCase):
    def setUp(self):
        self.probe=CompareAI(None,None)
        self.world=Fixture(TimeSeconds=10,bBegunPlay=True,Game=Fixture(bNoAI=False))
        self.player=Fixture(WorldInfo=self.world,bDeleteMe=False)
        self.pc=Fixture(Pawn=self.player)
        self.world.PawnList=self.creature(9876543)

    def creature(self,key):
        p=Fixture(WorldInfo=self.world,Class=Fixture(Name='WillowAIPawn'),Name='secret',
                  _get_address=lambda:key,bDeleteMe=False,NextPawn=None,bHidden=False,
                  Mesh=Fixture(LastRenderTime=9.6,bUpdateSkelWhenNotRendered=True),
                  Velocity=Fixture(X=90,Y=0,Z=0),Location=Fixture(X=1234567,Y=0,Z=0),
                  IsEnemy=lambda target:target is self.player)
        p.Controller=Fixture(Pawn=p,Enemy=None,bTickIsDisabled=False)
        return p

    def test_empty_world_unknowns_and_false(self):
        rows=self.probe.sample(self.world,None,None)
        self.assertFalse(rows['incomplete'])
        self.assertFalse(rows['player'])
        self.assertFalse(rows['game']['bNoAI'])
        self.assertTrue(rows['world']['bBegunPlay'])
        self.assertEqual(rows['hostile']['pawns'],0)
        row=rows['other_ai']
        self.assertEqual(row['controlled'],1)
        self.assertEqual(row['possessing'],1)
        self.assertEqual(row['enemy'],0)
        self.assertEqual(row['known']['enemy'],1)
        self.assertNotIn('mind',row)
        self.assertEqual(row['rendered_1s'],1)
        self.assertEqual(row['moving'],1)
        self.assertNotRegex(json.dumps(rows,allow_nan=False),'9876543|1234567|secret')

    def test_deathtrap_hostile_and_filtered(self):
        pet=self.world.PawnList.NextPawn=self.creature(2)
        pet.CharacterClass=Fixture(Name='CharClass_DeathTrap')
        pet.Instigator=self.player
        pet.Owner=self.pc
        pet.Mesh.LastRenderTime=0
        pet.Controller.Focus=self.world.PawnList
        stale=pet.NextPawn=self.creature(3)
        stale.WorldInfo=Fixture()
        dead=stale.NextPawn=self.creature(4)
        dead.bDeleteMe=True
        rows=self.probe.sample(self.world,None,self.pc)
        self.assertEqual(rows['hostile']['pawns'],1)
        self.assertEqual(rows['other_ai']['pawns'],0)
        row=rows['deathtrap']
        self.assertEqual(row['pawns'],1)
        self.assertEqual(row['rendered_1s'],0)
        self.assertEqual(row['ctrl_tick_disabled'],0)
        self.assertEqual(row['owner_player'],1)
        self.assertEqual(row['instigator_player'],1)
        self.assertEqual(row['focused'],1)
        self.assertNotIn('CharClass',json.dumps(rows))

    def test_cycle_and_missing_controller(self):
        actor=self.world.PawnList
        actor.NextPawn=actor
        actor.Controller=None
        rows=self.probe.sample(self.world,None,self.pc)
        self.assertTrue(rows['incomplete'])
        self.assertEqual(rows['scanned'],1)
        self.assertEqual(rows['hostile']['controlled'],0)
        self.assertNotIn('enemy',rows['hostile'])

    def test_bounded_scan_and_unusable_world(self):
        actor=self.world.PawnList
        for i in range(145):
            actor.NextPawn=self.creature(i+1)
            actor=actor.NextPawn
        result=self.probe.sample(self.world,None,self.pc)
        self.assertTrue(result['incomplete'])
        self.assertEqual(result['scanned'],128)
        self.assertTrue(self.probe.sample(None,None,None)['incomplete'])
