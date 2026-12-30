"""Passive dedicated AI activity samples. Never persist names, addresses or positions."""
import json
import math
from pathlib import Path
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_get


def ai_vector(value):
    try:
        v=tuple(float(getattr(value,k)) for k in 'XYZ')
        if all(map(math.isfinite,v)):return v
    except Exception:pass


def ai_robot(pawn):
    # Only game definition names. Never classify allies from proximity or ownership.
    for obj in (pawn,iw_get(pawn,'Controller')):
        if obj is None:continue
        for field in ('CharacterClassDefinition','CharacterClass','AIDefinition','AIDef','AIClass'):
            name=iw_get(iw_get(obj,field),'Name')
            if name is not None and str(name).lower() in ('charclass_deathtrap','willowaidef_deathtrap'):
                return True
    return False


def ai_summary():
    return dict(pawns=0,controller_known=0,controlled=0,enemy_known=0,enemy=0,
                targeting_guest=0,focus_known=0,focused=0,comparable=0,moved=0,
                velocity_known=0,moving=0,stasis_known=0,stasis=0,
                tick_disabled_known=0,tick_disabled=0,health_known=0,alive=0,
                distance_known=0,near_guest=0)


class AIWatch:
    def __init__(self,path,track):
        self.path=Path(path)
        self.track=track
        self.previous={}
        self.last=None
        self.lines=0
        self.start=getattr(getattr(track,'watch',None),'start',time.monotonic())

    def poll(self,world,engine):
        try:
            if self.track.ended or not self.track.ready or self.lines>=120:
                self.previous.clear()
                return
            now=float(world.TimeSeconds)
            if not math.isfinite(now) or now<0:return
            if self.last is not None and now<self.last:
                self.previous.clear()
                return
            if self.last is not None and now-self.last<2:return
            pc=self.track.player(world,engine)
            if pc is None:
                self.previous.clear()
                return
            self.last=now
            row=self.collect(world,pc)
            row['t']=round(time.monotonic()-self.start,3)
            self.lines+=1
            with self.path.open('a',encoding='utf-8') as fp:
                fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')
        except Exception:
            self.previous.clear()

    def collect(self,world,pc):
        rows=dict(other_ai=ai_summary(),deathtrap=ai_summary(),hostile=ai_summary(),
                  scanned=0,incomplete=False)
        positions={}
        seen=set()
        guest=pc.Pawn
        location=ai_vector(iw_get(guest,'Location'))
        pawn=world.PawnList
        for _ in range(128):
            if pawn is None:break
            try:
                key=pawn._get_address()
                if not key or key in seen:break
                seen.add(key)
                rows['scanned']+=1
                current=pawn
                pawn=current.NextPawn
                if (current==guest or current.WorldInfo!=world or current.bDeleteMe
                        or str(current.Class.Name)!='WillowAIPawn'):continue
                category='other_ai'
                if ai_robot(current):category='deathtrap'
                else:
                    try:
                        if current.IsEnemy(guest) is True:category='hostile'
                    except Exception:pass
                self.record(rows[category],current,guest,location,(key,category),positions)
            except Exception:
                rows['incomplete']=True
                break
        if pawn is not None:rows['incomplete']=True
        self.previous=positions
        return rows

    def record(self,row,pawn,guest,location,key,positions):
        row['pawns']+=1
        missing=object()
        controller=iw_get(pawn,'Controller',missing)
        if controller is not missing:
            row['controller_known']+=1
            if controller is not None:
                row['controlled']+=1
                enemy=iw_get(controller,'Enemy',missing)
                if enemy is not missing:
                    row['enemy_known']+=1
                    if enemy is not None:
                        row['enemy']+=1
                        row['targeting_guest']+=int(enemy==guest)
                focus=iw_get(controller,'Focus',missing)
                if focus is not missing:
                    row['focus_known']+=1
                    row['focused']+=int(focus is not None)
        for field,label in (('bStasis','stasis'),('bTickIsDisabled','tick_disabled')):
            value=iw_get(pawn,field)
            if type(value) is bool:
                row[label+'_known']+=1
                row[label]+=int(value)
        hp=iw_get(pawn,'Health')
        if type(hp) in (float,int) and math.isfinite(hp):
            row['health_known']+=1
            row['alive']+=int(hp>0)
        velocity=ai_vector(iw_get(pawn,'Velocity'))
        if velocity is not None:
            row['velocity_known']+=1
            row['moving']+=int(math.hypot(*velocity)>1)
        point=ai_vector(iw_get(pawn,'Location'))
        if point is None:return
        positions[key]=point
        if location is not None:
            row['distance_known']+=1
            row['near_guest']+=int(math.dist(location,point)<=2500)
        if key in self.previous:
            row['comparable']+=1
            row['moved']+=int(math.dist(point,self.previous[key])>5)
