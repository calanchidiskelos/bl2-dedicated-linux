"""Passive Interlude startup observations, shared by ordinary LAN and dedicated."""
import json
import time

if 'iw_start_pair' not in globals():
    from init_watch import (iw_start_pair,iw_remote_pri,iw_listen_host,iw_get,iw_route,
                            iw_scalar,iw_length,iw_call)
    from compare_dialog import CompareDialog
    from compare_ai import CompareAI
    from compare_garage import CompareGarage


def ci_package(value):
    key=iw_route(value).partition('.')[0].lower()
    return key if key in ('loader','interlude_p','menumap') else None


def ci_interlude(world,engine,listen):
    package=ci_package(world)
    if package=='loader':
        if ci_package(iw_get(world,'CommittedPersistentLevel'))!='interlude_p':return False
        if not listen and not iw_length(world,'StreamingLevels'):return False
    elif listen or package!='interlude_p':
        return False
    return (world.NetMode==(2 if listen else 1) and len(engine.GamePlayers)==int(listen)
            and str(world.Game.Class.Name)=='WillowCoopGameInfo'
            and world.Game.NumPlayers in (int(listen),int(listen)+1)
            and iw_length(world,'PreparingLevelNames')==0 and world.GRI is not None
            and world.GRI.MissionTracker is not None)


class InitCompare:
    def __init__(self,path,watch):
        self.path=path
        self.watch=watch
        self.sdk=watch.sdk
        self.listen=watch.listen
        self.n=0
        self.next=0
        self.last=None
        self.map_time=None
        self.bound=False
        self.observers={}
        self.garage_seen=set()
        self.journal_worlds=set()
        self.ai=CompareAI(self.sdk,self.emit)
        self.dialog=CompareDialog(self.sdk,self.emit)
        self.garage=CompareGarage(self.sdk,self.emit)

    def emit(self,**row):
        if self.n>=480:return
        row.update(t=round(time.monotonic()-self.watch.start,3),seq=self.n)
        self.n+=1
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(row,sort_keys=True,allow_nan=False)+'\n')

    def callback(self,path):
        def hook(obj,args,ret,_fn):
            try:
                world=ci_package(iw_get(obj,'WorldInfo'))
                if path.endswith(':RegisterMissionObserver'):
                    name=iw_route(iw_get(args,'InMission')).lower()
                    if name.endswith('.m_ep6_rescueroland'):key='roland'
                    elif name.endswith('.m_toocloseformissiles'):key='ramp'
                    else:return
                    key+='_after' if world in self.journal_worlds else '_before'
                    self.observers[key]=self.observers.get(key,0)+1
                    if self.observers[key]==1:self.emit(observer=key,world=world)
                else:
                    accepted=iw_scalar(ret)
                    if accepted is True and world:self.journal_worlds.add(world)
                    self.emit(journal_result=accepted,world=world,
                              validated=iw_scalar(iw_get(obj,'bDataValidated')),observers=self.observers)
            except Exception:pass
        return hook

    def register(self):
        self.bound=True
        self.dialog.register()
        api=self.sdk.hooks
        for name in ('InitializeWorldMissionState','RegisterMissionObserver'):
            path='WillowGame.MissionTracker:'+name
            try:
                api.add_hook(path,api.Type.POST,'bl2_world_compare',self.callback(path))
                self.emit(hook=name,registered=bool(api.has_hook(path,api.Type.POST,'bl2_world_compare')))
            except Exception:self.emit(hook=name,registered=False)

    def poll(self,world,engine,event):
        if self.n>=480:return
        if not self.bound:self.register()
        now=time.monotonic()
        edge=event.endswith((':PostCommitMapChange',':PreCommitMapChange',':PostLogin',':StartMatch',':Logout'))
        if not edge and now<self.next:return
        self.next=now+1.5
        gri=iw_get(world,'GRI')
        tracker=iw_get(gri,'MissionTracker')
        state=dict(world=ci_package(world),level=ci_package(iw_get(world,'CommittedPersistentLevel')),
                   net=int(world.NetMode),local=len(engine.GamePlayers),players=iw_scalar(iw_get(world.Game,'NumPlayers')),
                   preparing=iw_length(world,'PreparingLevelNames'),streaming=iw_length(world,'StreamingLevels'),
                   validated=iw_scalar(iw_get(tracker,'bDataValidated')),**iw_start_pair(world))
        if edge or state!=self.last:
            self.last=state
            self.emit(event=event,state=state,observers=self.observers)
        if not ci_interlude(world,engine,self.listen):return
        if self.map_time is None:self.map_time=now
        pri=iw_remote_pri(world,engine,self.listen)
        guest=iw_get(pri,'Owner')
        if guest is not None and (iw_get(pri,'bSaveGameLoaded') is not True or guest.WorldInfo!=world
                or guest.bDeleteMe or guest.Pawn is None or guest.Pawn.Controller!=guest):guest=None
        pc=guest if guest is not None else (iw_listen_host(world,engine) if self.listen else None)
        phase='guest' if guest is not None else ('joining' if state['players']>int(self.listen) else 'baseline')
        row=dict(phase=phase,age=round(now-self.map_time,3),state=state,observers=self.observers,
                 mode=iw_scalar(iw_call(gri,'GetCurrPlaythrough')),directors=iw_length(tracker,'MissionDirectors'),
                 watchers=iw_length(tracker,'MissionObservers'),missions=iw_length(tracker,'MissionList'))
        for key,probe in [('ai',self.ai),('dialog',self.dialog)]:
            try:row[key]=probe.sample(world,engine,pc)
            except Exception as exc:row[key]=dict(error=type(exc).__name__)
        self.emit(**row)
        # A normal host in Loader can remain at state 0 during play. Use the
        # local pawn as the LAN gate, retaining the dedicated selection gate.
        host=iw_listen_host(world,engine) if self.listen else None
        usable=(iw_get(iw_get(host,'Pawn'),'Controller')==host and host is not None
                if self.listen else state['game_state'] in (2,4))
        if (phase!='joining' and phase not in self.garage_seen and now-self.map_time>=3
                and state['validated'] is True and row['mode']==2 and usable):
            self.garage_seen.add(phase)
            try:self.emit(garage=self.garage.sample(world,engine,pc),at=phase)
            except Exception as exc:self.emit(garage_error=type(exc).__name__)
