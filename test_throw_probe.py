"""Synthetic hook input. No game or network."""
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from throw_probe import ThrowProbe


class ThrowTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pri=Obj(ExpLevel=50,bSaveGameLoaded=True)
        gri=Obj(PRIArray=[pri],StartGameState=4)
        game=Obj(GameReplicationInfo=gri,NumPlayers=1,MaxPlayers=1,StartGameState=4,
                 Class=Obj(Name='WillowCoopGameInfo'))
        self.world=Obj(NetMode=1,Game=game,GRI=gri,PreparingLevelNames=[],
                       _path_name=lambda:'Interlude_P.TheWorld')
        self.mod=Obj(WorldInfo=self.world)
        self.pc=pri.Owner=Obj(WorldInfo=self.world,PlayerReplicationInfo=pri,bDeleteMe=False,
                        Class=Obj(Name='WillowPlayerController'),GetCurrentGrenadeMod=lambda:self.mod)
        self.pc.Pawn=Obj(WorldInfo=self.world,Controller=self.pc,bDeleteMe=False,Location=self.vec(0))
        self.engine=Obj(GamePlayers=[])
        self.handlers={}
        hooks=Obj(Type=Obj(PRE=0,POST=1,POST_UNCONDITIONAL=2),
                  add_hook=lambda path,kind,_id,fn:self.handlers.update({(path.split(':')[-1],kind):fn}))
        sdk=Obj(hooks=hooks,find_object=lambda *args:self.engine)
        watch=Obj(sdk=sdk,start=time.monotonic(),guest_counts={'ApplyInventorySaveGameData':1})
        self.observer=ThrowProbe(Obj(ended=False,watch=watch,path=Path(tmp.name)/'play.jsonl'))
        self.observer.register()

    def vec(self,x):
        return Obj(X=987654+x,Y=0,Z=0)

    def data(self):
        text=self.observer.path.read_text()
        self.assertNotIn('987654',text)
        return list(map(json.loads,text.splitlines()))[1:]

    def test_distance_and_damage(self):
        g=Obj(Location=self.vec(40))
        self.handlers['OnGrenadeSpawned',1](self.mod,Obj(SpawnedProjectile=g),None,None)
        g.Location=self.vec(650)
        self.handlers['OnGrenadeExploded',1](self.mod,Obj(Grenade=g),None,None)
        self.handlers['OnGrenadeDamagedEnemy',1](self.mod,Obj(HealthDamage=11,ShieldDamage=4),None,None)
        spawn,blast,hit=self.data()
        self.assertEqual((spawn['distance_from_pawn'],blast['distance_from_pawn']),(40,650))
        self.assertEqual((hit['health_damage'],hit['shield_damage']),(11,4))

    def test_guest_only_and_limits(self):
        event=self.handlers['CanThrowGrenade',1]
        for obj,field,value in ((self.engine,'GamePlayers',[1]),(self.world,'NetMode',2),
                (self.pc.PlayerReplicationInfo,'ExpLevel',4),(self.pc.PlayerReplicationInfo,'bSaveGameLoaded',False),
                (self.observer.probe,'ended',True)):
            with patch.object(obj,field,value):event(self.pc,None,True,None)
        self.assertFalse(self.data())
        for _ in range(50):self.assertIsNone(event(self.pc,None,False,None))
        self.assertEqual(len(self.data()),16)
        self.assertFalse(self.data()[0]['allowed'])

    def test_nested_damage_records_delta_once(self):
        target=Obj(WorldInfo=self.world,_get_address=lambda:123,bDeleteMe=False,
                   GetHealth=lambda:90,GetShieldStrength=lambda:40)
        args=Obj(InstigatedBy=self.pc,Damage=20)
        for _ in range(2):self.handlers['TakeDamage',0](target,args,None,None)
        target.GetShieldStrength=lambda:23
        for _ in range(2):self.handlers['TakeDamage',2](target,None,None,None)
        row,=self.data()
        self.assertEqual((row['requested'],row['shield_loss'],row['health_loss']),(20,17,0))

    def area(self):
        target=Obj(WorldInfo=self.world,_get_address=lambda:123,bDeleteMe=False,Location=self.vec(105),
                   GetHealth=lambda:90,GetShieldStrength=lambda:40)
        return target,Obj(InstigatedBy=self.pc,BaseDamage=20,HurtOrigin=self.vec(100),DamageRadius=30)

    def spawn(self):
        args=Obj(SpawnedProjectile=Obj(Location=self.vec(42)))
        self.handlers['OnGrenadeSpawned',1](self.mod,args,None,None)

    def test_radius_has_own_budget_and_matches_nested_event(self):
        target,args=self.area()
        self.observer.counts.update(TakeDamage=16,TakeRadiusDamage=16)
        self.spawn()
        self.handlers['TakeRadiusDamage',0](target,args,None,None)
        self.handlers['TakeDamage',0](target,Obj(InstigatedBy=self.pc,Damage=20),None,None)
        target.GetHealth=lambda:78
        self.handlers['OnGrenadeDamagedEnemy',1](self.mod,Obj(HealthDamage=12,ShieldDamage=0),None,None)
        self.handlers['TakeDamage',2](target,None,None,None)
        self.handlers['TakeRadiusDamage',2](target,None,None,None)
        _,event,row=self.data()
        self.assertEqual(event['inside_radius'],row['number'])
        self.assertEqual((row['grenade_callbacks'],row['health_loss'],row['target_from_blast']),(1,12,5))
        self.assertTrue(row['after_throw'])
        self.assertNotIn('_get_address',str(row))

    def test_time_alone_does_not_identify_a_grenade(self):
        target,args=self.area()
        self.spawn()
        self.handlers['TakeRadiusDamage',0](target,args,None,None)
        self.handlers['TakeRadiusDamage',2](target,None,None,None)
        self.handlers['OnGrenadeDamagedEnemy',1](self.mod,Obj(HealthDamage=3,ShieldDamage=0),None,None)
        _,row,event=self.data()
        self.assertTrue(row['after_throw'])
        self.assertEqual(row['grenade_callbacks'],0)
        self.assertNotIn('inside_radius',event)

    def test_independent_radius_limit_and_timeout(self):
        target,args=self.area()
        self.observer.counts.update(TakeRadiusDamage=16)
        self.spawn()
        for _ in range(8):
            self.handlers['TakeRadiusDamage',0](target,args,None,None)
            self.handlers['TakeRadiusDamage',2](target,None,None,None)
        self.spawn()
        self.observer.window_end=time.monotonic()-1
        self.handlers['TakeRadiusDamage',0](target,args,None,None)
        self.handlers['TakeRadiusDamage',2](target,None,None,None)
        self.assertEqual(len([r for r in self.data() if r['event']=='TakeRadiusDamage']),6)
        self.assertEqual(self.observer.radii,[])

    def test_invalid_instigator_cannot_claim_outer_damage(self):
        target,args=self.area()
        self.spawn()
        self.handlers['TakeRadiusDamage',0](target,args,None,None)
        self.handlers['TakeRadiusDamage',0](target,Obj(InstigatedBy=None),None,None)
        self.handlers['OnGrenadeDamagedEnemy',1](self.mod,Obj(HealthDamage=0,ShieldDamage=0),None,None)
        for _ in range(2):self.handlers['TakeRadiusDamage',2](target,None,None,None)
        _,event=self.data()
        self.assertNotIn('inside_radius',event)
        self.assertEqual(self.observer.radii,[])
