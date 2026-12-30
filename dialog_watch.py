"""Passive dialogue activity on the dedicated world. No text, audio or actor identifiers."""
import json
import math
from pathlib import Path
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_call, iw_get, iw_length, iw_present, iw_scalar


class DialogWatch:
    def __init__(self,path,track):
        self.path=Path(path)
        self.track=track
        self.last=self.written=None
        self.previous=None
        self.lines=self.offset=0
        self.start=getattr(getattr(track,'watch',None),'start',time.monotonic())

    def poll(self,world,engine):
        try:
            if self.track.ended or not self.track.ready or self.lines>=192:return
            now=float(world.TimeSeconds)
            if not math.isfinite(now) or now<0 or (self.last is not None and now-self.last<.5):return
            self.last=now
            pc=self.track.player(world,engine)
            if pc is None:return
            manager=iw_call(iw_call(pc,'GetWillowGlobals'),'GetDialogManager')
            row=self.collect(world,manager)
            row.update(audio_device=iw_present(engine,'AudioDevice'),use_sound=iw_scalar(iw_get(engine,'bUseSound')))
            if row==self.previous and now-self.written<20:return
            with self.path.open('a',encoding='utf-8') as fp:
                fp.write(json.dumps(dict(row,t=round(time.monotonic()-self.start,3)),
                                    sort_keys=True,allow_nan=False)+'\n')
            self.previous=row
            self.written=now
            self.lines+=1
        except Exception:
            # A stale SDK object or a failed diagnostic write must never block play.
            return

    def collect(self,world,manager):
        if str(iw_get(iw_get(manager,'Class'),'Name'))!='WillowDialogManager':
            return dict(manager=False)
        size=iw_length(manager,'EventDataPool')
        row=dict(manager=True,enabled=iw_scalar(iw_get(manager,'bEnabled')),
                 echo=iw_present(manager,'EchoActor'),echoes=iw_length(manager,'PureEchoActors'),
                 talkers=iw_length(manager,'Talkers'),pool=size,scanned=0,
                 live=0,active=0,talking=0,speech=0,unknown=0)
        if not size:return row
        for i in range(min(size,24)):
            try:
                event=manager.EventDataPool[(self.offset+i)%size]
                row['scanned']+=1
                if event is None or event.LiveTalkAction is None:continue
                row['live']+=1
                if event.IsActive() is not True:continue
                row['active']+=1
                actor=event.LastTalker
                if actor is None or actor.bDeleteMe or actor.WorldInfo!=world:continue
                component=actor.DialogComponent
                if (component is None or component.EventData!=event or component.bIsReattaching
                        or component.IsTalking() is not True):continue
                row['talking']+=1
                tag=manager.GetEventTagForEventInfo(event.EventInfo)
                if tag.bSoundEffect is False and tag.bIsDeathScream is False:
                    row['speech']+=1
            except Exception:
                row['unknown']+=1
        self.offset=(self.offset+24)%size
        return row
