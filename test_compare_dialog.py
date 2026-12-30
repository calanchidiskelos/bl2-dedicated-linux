import json
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock

from compare_dialog import CompareDialog


class CompareDialogTests(unittest.TestCase):
    def setUp(self):
        self.api=Obj(Type=Obj(POST=1),add_hook=Mock(),has_hook=Mock(return_value=True))
        self.emit=Mock()
        self.sdk=Obj(hooks=self.api,find_class=Mock(),find_all=Mock())
        self.watch=CompareDialog(self.sdk,self.emit)
        self.world=object()
        self.engine=Obj(bUseSound=True,AudioDevice=None)
        self.manager=Obj(Name='private',Class=Obj(Name='WillowDialogManager'),
                         bEnabled=True,Talkers=[object()],EventDataPool=[])

    def test_registered_counts_only_and_no_hook_arguments(self):
        def fn(name):
            f=Mock(FunctionFlags=2)
            f._func._path_name.return_value='WillowGame.WillowDialogManager:'+name
            return f
        self.sdk.find_class.return_value.ClassDefaultObject=Obj(PlayDialog=fn('PlayDialog'),
                IsTalking=fn('IsTalking'),StartTalk=fn('unrelated'),Other=fn('Other'))
        self.watch.register()
        self.watch.register()
        self.api.add_hook.assert_called_once()
        path,kind,key,callback=self.api.add_hook.call_args.args
        self.assertEqual((path,kind),('WillowGame.WillowDialogManager:PlayDialog',1))
        self.assertIsNone(callback('secret','private',True,None))
        state=self.watch.sample(self.world,self.engine,None)
        self.assertEqual(state['counts'],{path:1})
        self.assertNotIn('secret',json.dumps(state))
        self.assertNotIn('private',json.dumps(state))

    def test_host_or_remote_controller(self):
        pc=Obj(WorldInfo=self.world,GetWillowGlobals=lambda:Obj(GetDialogManager=lambda:self.manager))
        row=self.watch.sample(self.world,self.engine,pc)
        self.assertEqual(row['source'],'controller')
        self.assertTrue(row['enabled'] and row['use_sound'])
        self.assertEqual(row['talkers'],1)
        self.sdk.find_all.assert_not_called()
        self.assertNotIn('private',json.dumps(row))

    def test_no_player_bounded_lookup(self):
        self.sdk.find_all.return_value=[Obj(Name='Default__WillowDialogManager'),self.manager]
        self.assertTrue(self.watch.sample(self.world,self.engine,None)['manager'])
        self.assertIsNone(self.watch.sample(self.world,self.engine,None)['manager'])
        self.sdk.find_all.assert_called_once()
        self.watch.next_lookup=0
        self.sdk.find_all.return_value=[self.manager,self.manager]
        self.assertEqual(self.watch.sample(self.world,self.engine,None)['source'],'ambiguous')

    def test_missing_classes_and_stale_manager(self):
        self.sdk.find_class.side_effect=ValueError
        self.sdk.find_all.side_effect=ReferenceError
        self.watch.register()
        self.api.add_hook.assert_not_called()
        self.assertTrue(self.watch.sample(self.world,self.engine,None)['unavailable'])
