"""Passive server observers with simulated SDK callbacks only."""
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock, patch
import guest_travel as gt


class ExitDiagnostics(unittest.TestCase):
    def setUp(self):
        loader=Obj(route=False,complete=True,stations=list(range(73)),
                   seed=Obj(sdk=Obj(),watch=Obj(admission=2)))
        self.trial=gt.GuestTravel(None,loader,reconnect=True)
        self.trial.emit=Mock()
        self.trial.departed=True
        self.world=Obj(_path_name=lambda:'SanctuaryAir_P.Test',TimeSeconds=31.0)
        self.pc=Obj(WorldInfo=self.world,bReturningToMenu=False)
        self.api=Obj(Type=Obj(PRE=0),add_hook=Mock(),has_hook=Mock(return_value=True))

    def bind(self,name,bits=0x2200c2,cls='WillowGame.WillowPlayerController'):
        fn=Obj(_path_name=lambda:cls+':'+name,FunctionFlags=bits)
        setattr(self.pc,name,Mock(_func=fn))
        self.trial.observe_exit(self.api,'controller',self.pc,name)
        return self.trial.emit.call_args.kwargs

    def test_is_passive_and_labels_declarations(self):
        for bits,target in ((0x2200c2,'server'),(0x10200c2,'client'),
                            (0x20002,'local'),(None,'unknown'),(0x40,'unknown')):
            self.assertEqual(gt.gt_rpc_target(bits),target)
        row=self.bind('ServerQuitToMainMenu')
        self.assertEqual(row['declared_rpc'],'server')
        self.assertIs(row['has_hook'],True)
        callback=self.api.add_hook.call_args.args[-1]
        with patch.object(gt.time,'monotonic',return_value=125.325742):
            self.assertIsNone(callback(self.pc,'PRIVATE','PRIVATE','PRIVATE'))
        self.pc.ServerQuitToMainMenu.assert_not_called()
        call=self.trial.emit.call_args
        self.assertEqual(call.args[0],'leaving')
        self.assertEqual(call.kwargs['admission'],2)
        self.assertEqual(call.kwargs['hook_wall'],125.325742)
        self.assertNotIn('PRIVATE',str(call))

    def test_missing_or_unconfirmed_hook_and_redaction(self):
        self.assertEqual(self.bind('Destroyed',cls='Engine.PRIVATE')['status'],'unexpected_path')
        self.api.add_hook.assert_not_called()
        self.api.has_hook.return_value=False
        self.assertEqual(self.bind('Destroyed')['status'],'unconfirmed')
        self.api.has_hook.side_effect=ValueError('PRIVATE')
        self.assertEqual(self.bind('Destroyed')['status'],'check_failed')
        self.api.add_hook.side_effect=ValueError('PRIVATE')
        self.assertEqual(self.bind('Destroyed')['status'],'add_failed')
        self.assertNotIn('PRIVATE',str(self.trial.emit.call_args_list))

    def test_secondary_calls_once_per_admission_and_no_exception_leak(self):
        self.bind('NotifyClosedSaveGameChannel')
        callback=self.api.add_hook.call_args.args[-1]
        self.trial.emit.reset_mock()
        for n in (2,2,3):
            self.trial.seed.watch.admission=n
            self.assertIsNone(callback(self.pc,None,None,None))
        self.assertEqual(self.trial.emit.call_count,2)
        self.assertEqual(self.trial.emit.call_args.args[0],'closure_call')
        self.trial.seed.watch.admission=4
        self.trial.emit.side_effect=OSError()
        self.assertIsNone(callback(self.pc,None,None,None))
