import os,unittest,time,json,tempfile
from pathlib import Path
from unittest.mock import patch,MagicMock
from types import SimpleNamespace
import clock_client as d
class HoldTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        p=Path(temp.name)/'guest_travel.jsonl'
        p.write_text(json.dumps(dict(event='leaving',hook_wall=99.99,method='Destroyed',leg=2))+'\n')
        p.chmod(0o600)
        trial=SimpleNamespace(path=p,identity=(p.stat().st_dev,p.stat().st_ino),selection_recovery=True)
        s=d.Session(False,True,trial,paced_guest=True)
        s.peer=(23456,244)
        s.changes=2
        s.traffic=d.Traffic(3,2,False)
        s.traffic.streams['from_client']['count']=30
        self.s,self.g=s,MagicMock()
        self.now=100
        for pt in (patch.object(d,'emit'),patch.object(d,'local_ports',return_value={23456:244}),
            patch.object(time,'monotonic',side_effect=lambda:self.now),patch.object(time,'clock_gettime',side_effect=lambda _:self.now)):
            pt.start();self.addCleanup(pt.stop)
    def feed(self):
        self.p=self.s.pacer
        self.p.append(b'1'*7,self.now)
        self.p.pump(self.g,130)
        self.p.append(b'2'*4,self.now+.03)
        self.now+=.23
        self.p.pump(self.g,130)
    def test_fifo(self):
        self.feed()
        self.g.sendto.assert_not_called()
        self.assertTrue(self.p.window['verified'])
        self.now+=5.76
        self.p.pump(self.g,130)
        self.g.sendto.assert_not_called()
        for self.now in (106.05,106.10):self.p.pump(self.g,130)
        self.assertEqual([x.args[0] for x in self.g.sendto.call_args_list],[b'1'*7,b'2'*4])
    def test_stale(self):
        self.feed()
        self.s.absent=True
        self.now+=.15
        self.p.pump(self.g,130)
        self.assertFalse(self.p.queue)
        self.assertIsNone(self.p.window)
        self.g.sendto.assert_not_called()
    def test_older_timestamp(self):
        self.s.trial.path.write_text(json.dumps(dict(event='leaving',method='Destroyed',leg=2,hook_wall=99.0)))
        self.feed()
        self.assertIsNone(self.p.window)
        self.g.sendto.assert_called_once()
    def test_unchanged_ordinary(self):
        self.s.changes=1
        self.s.pacer.append(b'abc',self.now)
        self.s.pacer.pump(self.g,130)
        self.g.sendto.assert_called_once()

    def test_control_delay(self):
        self.s.trial.path.write_text('{}\n')
        p=self.s.pacer
        p.append(b'abc',self.now)
        p.pump(self.g,130)
        self.now+=.155
        p.pump(self.g,130)
        self.g.sendto.assert_not_called()
        self.now+=.006
        p.pump(self.g,130)
        self.g.sendto.assert_called_once()
    def test_confirm_new_exit(self):
        self.s.trial.path.write_text('{}\n')
        p=self.s.pacer
        p.append(b'abc',self.now)
        p.pump(self.g,130)
        self.s.trial.path.write_text(json.dumps(dict(event='leaving',hook_wall=100.01,method='Destroyed',leg=2))+'\n')
        self.now+=.161
        p.pump(self.g,130)
        self.g.sendto.assert_not_called()
        self.assertTrue(p.window['verified'])
