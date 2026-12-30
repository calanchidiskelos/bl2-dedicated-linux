import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest
from dialog_watch import DialogWatch


class DialogTests(unittest.TestCase):
    def setUp(self):
        root=TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path=Path(root.name)/'dialog.jsonl'
        self.world=Obj(TimeSeconds=1)
        self.tag=Obj(bSoundEffect=False,bIsDeathScream=False)
        self.event=Obj(LiveTalkAction=object(),EventInfo='private',IsActive=lambda:True,
                       LastTalker=Obj(WorldInfo=self.world,bDeleteMe=False))
        self.event.LastTalker.DialogComponent=Obj(EventData=self.event,bIsReattaching=False,
                                                 IsTalking=lambda:True)
        self.manager=Obj(Class=Obj(Name='WillowDialogManager'),bEnabled=True,EchoActor=None,
                         PureEchoActors=[],Talkers=[self.event.LastTalker],EventDataPool=[self.event],
                         GetEventTagForEventInfo=lambda info:self.tag)
        self.pc=Obj(GetWillowGlobals=lambda:Obj(GetDialogManager=lambda:self.manager))
        self.track=Obj(ready=True,ended=False,player=lambda w,e:self.pc)
        self.probe=DialogWatch(self.path,self.track)

    def poll(self):
        self.probe.poll(self.world,Obj(AudioDevice=None))
        self.world.TimeSeconds+=1

    def rows(self):
        text=self.path.read_text()
        self.assertNotIn('private',text)
        return list(map(json.loads,text.splitlines()))

    def test_guest_gates(self):
        self.track.ready=False
        self.poll()
        self.track.ready=self.track.ended=True
        self.poll()
        self.track.ended=False
        self.pc=None
        self.poll()
        self.assertFalse(self.path.exists())

    def test_speech_and_effect(self):
        self.poll()
        self.poll()
        self.tag.bSoundEffect=True
        self.poll()
        self.event.LastTalker.bDeleteMe=True
        self.poll()
        a,b,c=self.rows()
        self.assertEqual((a['talking'],a['speech'],b['speech'],c['talking']),(1,1,0,0))
        self.assertIsNone(a['use_sound'])
        self.assertFalse(a['audio_device'])

    def test_rotate_unknown_and_cap(self):
        self.manager.EventDataPool=[None]*23+[object(),self.event]
        self.poll()
        self.poll()
        self.probe.lines=192
        self.manager=None
        self.poll()
        a,b=self.rows()
        self.assertEqual((a['scanned'],a['unknown'],a['live'],b['live']),(24,1,0,1))

    def test_missing_and_disabled(self):
        self.manager.bEnabled=False
        self.poll()
        self.manager=None
        self.poll()
        self.world.TimeSeconds+=22
        self.poll()
        a,b,c=self.rows()
        self.assertFalse(a['enabled'])
        self.assertFalse(b['manager'] or c['manager'])
