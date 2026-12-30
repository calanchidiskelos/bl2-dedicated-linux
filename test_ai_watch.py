import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest
from ai_watch import AIWatch


class Fixture:
    def __init__(self,**fields):
        self.__dict__.update(fields)


def vector(x):
    return Obj(X=x,Y=0,Z=0)


class AITests(unittest.TestCase):
    def setUp(self):
        root=TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.file=Path(root.name)/'ai.jsonl'
        self.world=Fixture(TimeSeconds=1)
        self.guest=Fixture(Location=vector(123456))
        self.pc=Fixture(Pawn=self.guest)
        self.track=Fixture(ended=False,ready=True,player=lambda w,e:self.pc)
        self.ai=AIWatch(self.file,self.track)
        self.actor=self.world.PawnList=self.create(987654)

    def create(self,key):
        return Fixture(_get_address=lambda:key,WorldInfo=self.world,Class=Obj(Name='WillowAIPawn'),
                       NextPawn=None,Location=vector(123458),Velocity=vector(0),bDeleteMe=False,
                       Controller=Fixture(Enemy=self.guest,Focus=None),Name='private',Health=20)

    def poll(self):
        self.assertIsNone(self.ai.poll(self.world,None))
        self.world.TimeSeconds+=2

    def rows(self):
        content=self.file.read_text()
        self.assertNotRegex(content,r'private|987654|12345|charclass')
        return list(map(json.loads,content.splitlines()))

    def test_guest_gates(self):
        self.track.ready=False
        self.poll()
        self.track.ready=True
        self.track.ended=True
        self.poll()
        self.track.ended=False
        self.pc=None
        self.poll()
        self.assertFalse(self.file.exists())

    def test_actor_movement_and_pet(self):
        pet=self.actor.NextPawn=self.create(3)
        pet.CharacterClass=Obj(Name='CharClass_DeathTrap')
        pet.Controller=None
        self.poll()
        self.actor.Location=vector(123480)
        self.actor.Velocity=vector(24)
        self.poll()
        a,b=self.rows()
        self.assertEqual(a['other_ai']['comparable'],0)
        self.assertEqual(b['other_ai']['moved'],1)
        self.assertEqual(b['other_ai']['moving'],1)
        self.assertEqual(b['other_ai']['targeting_guest'],1)
        self.assertEqual(b['other_ai']['near_guest'],1)
        self.assertEqual(b['deathtrap']['controlled'],0)
        self.assertEqual(b['deathtrap']['pawns'],1)
        self.assertEqual(b['deathtrap']['comparable'],1)
        self.assertEqual(b['deathtrap']['moved'],0)

    def test_unknown_and_missing(self):
        del self.actor.Controller
        self.actor.Location=vector(float('nan'))
        self.actor.Velocity=None
        self.poll()
        row=self.rows()[0]['other_ai']
        self.assertEqual(row['controller_known']+row['velocity_known']+row['distance_known'],0)
        self.assertEqual(row['stasis_known'],0)

    def test_explicit_enemy_and_controller_definition(self):
        self.actor.IsEnemy=lambda guest:guest is self.guest
        pet=self.actor.NextPawn=self.create(123)
        pet.Controller.AIDefinition=Obj(Name='WillowAIDef_DeathTrap')
        self.poll()
        row,=self.rows()
        self.assertEqual(row['deathtrap']['pawns'],1)
        self.assertEqual(row['hostile']['pawns'],1)
        self.assertEqual(row['other_ai']['pawns'],0)

    def test_deleted_and_player_pawns_skipped(self):
        self.actor.bDeleteMe=True
        npc=self.actor.NextPawn=self.create(456)
        npc.Class.Name='WillowPlayerPawn'
        self.poll()
        row,=self.rows()
        self.assertEqual(row['scanned'],2)
        self.assertEqual(row['other_ai']['pawns'],0)

    def test_bounds_and_invalid_world(self):
        self.actor.NextPawn=self.actor
        self.actor.WorldInfo=Fixture()
        self.poll()
        self.world.TimeSeconds-=1
        self.poll()
        self.ai.lines=120
        self.poll()
        row,=self.rows()
        self.assertTrue(row['incomplete'])
        self.assertEqual(row['scanned'],1)
        self.assertEqual(row['other_ai']['pawns'],0)

    def test_cap_128(self):
        tail=self.actor
        for i in range(150):
            tail.NextPawn=self.create(i+1)
            tail=tail.NextPawn
        self.poll()
        row,=self.rows()
        self.assertTrue(row['incomplete'])
        self.assertEqual(row['scanned'],128)

    def test_gap_clears_previous(self):
        self.poll()
        self.track.ready=False
        self.poll()
        self.track.ready=True
        self.poll()
        self.assertEqual(self.rows()[-1]['other_ai']['comparable'],0)
