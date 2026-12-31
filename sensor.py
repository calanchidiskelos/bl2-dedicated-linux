"""Observe BL2, optionally request map travel and a single offline LAN session."""
import time
import json
from pathlib import Path
import unrealsdk
from unrealsdk import hooks

DEST=Path(__file__).absolute().with_name('world.jsonl')
count=0
last=-100.
events=set()
MAX_ROWS=1600
TRAVEL_TARGET = None
LAN = None
TRACE = None
INIT_WATCH = None
WORLD_SEED = None
JOIN_FLOW = None
PLAY_PROBE = None
MISSION_TRACK = None
MAP_START = None
AI_WATCH = None
DIALOG_WATCH = None
WORLD_COMPARE = None
LOADER_TRIAL = None
GUEST_TRAVEL = None
travel_attempted=False
LIFECYCLE=('PreLogin','Login','PostLogin','Logout','RestartPlayer')

def write(**fields):
    global count
    if count>=MAX_ROWS:return
    fields['wall']=round(time.monotonic(),3)
    with DEST.open('a',encoding='utf-8') as fp:
        fp.write(json.dumps(fields,sort_keys=True)+'\n')
    count+=1

def read(getter):
    try:return getter()
    except Exception:return None

def sample(obj,event,args=None):
    global travel_attempted
    world=read(lambda:obj.WorldInfo)
    if world is None:return
    engine=read(lambda:unrealsdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0"))
    extra={}
    if event.endswith(':PreLogin') and not event.startswith('begin/'):
        # Never record URL, identity, login arguments or error text.
        extra['prelogin_error']=read(lambda:bool(args.ErrorMessage))
        extra['prelogin_code']=read(lambda:bool(args.FailCode))
    write(event=event,
          world=read(lambda:str(world._path_name()).split('.')[0][:48]),
          level=read(lambda:str(world.CommittedPersistentLevel._path_name()).split('.')[0][:48]),
          seconds=read(lambda:round(float(world.TimeSeconds),3)),
          loading=read(lambda:len(world.PreparingLevelNames)),
          streaming=read(lambda:len(world.StreamingLevels)),
          net=read(lambda:int(world.NetMode)),
          local=read(lambda:len(engine.GamePlayers)),
          game=read(lambda:str(world.Game.Class.Name)[:64]),
          players=read(lambda:int(world.Game.NumPlayers)),
          limit=read(lambda:int(world.Game.MaxPlayers)),
          identities=read(lambda:len(world.GRI.PRIArray)),**extra)
    if TRACE is not None and engine is not None:
        read(lambda:TRACE.poll(world,engine,event))
    if INIT_WATCH is not None and engine is not None:
        if event=='begin/Engine.GameInfo:PreLogin':
            read(lambda:INIT_WATCH.guest_boundary('prelogin',world,engine))
        elif event=='begin/WillowGame.WillowCoopGameInfo:Logout':
            read(lambda:INIT_WATCH.before_logout(world,engine))
            if MISSION_TRACK is not None:
                read(lambda:MISSION_TRACK.finish(world,engine))
                MISSION_TRACK.ended=True
            if PLAY_PROBE is not None:PLAY_PROBE.ended=True
        elif event=='WillowGame.WillowCoopGameInfo:Logout':
            read(lambda:INIT_WATCH.guest_boundary('after_logout',world,engine))
        try:
            INIT_WATCH.poll(world,engine)
        except Exception as exc:
            INIT_WATCH.log(failure=type(exc).__name__)
    normal=INIT_WATCH is not None and getattr(INIT_WATCH,'listen',False)
    if WORLD_COMPARE is not None and engine is not None:
        read(lambda:WORLD_COMPARE.poll(world,engine,event))
    if LOADER_TRIAL is not None and engine is not None:
        try:LOADER_TRIAL.poll(world,engine,event)
        except Exception as exc:LOADER_TRIAL.stop(type(exc).__name__)
    if GUEST_TRAVEL is not None and engine is not None:
        try:GUEST_TRAVEL.poll(world,engine,event)
        except Exception as exc:GUEST_TRAVEL.stop(type(exc).__name__)
        if GUEST_TRAVEL.departed:return
    if normal and engine is not None and event.endswith((':Timer',':Tick',':PlayerTick')):
        if JOIN_FLOW is not None and not JOIN_FLOW.registered:read(JOIN_FLOW.register)
        read(lambda:INIT_WATCH.character_tick(world,engine))
        if LAN is not None:read(lambda:LAN.observe(world,engine))
    loader_ready=LOADER_TRIAL is None or LOADER_TRIAL.phase=='retained' and not LOADER_TRIAL.failed
    if loader_ready and WORLD_SEED is not None and event.endswith(':Timer'):
        if INIT_WATCH is not None and engine is not None:
            read(lambda:INIT_WATCH.character_tick(world,engine))
        WORLD_SEED.poll(world,engine)
        if JOIN_FLOW is not None:JOIN_FLOW.poll(world,engine,WORLD_SEED)
        if MISSION_TRACK is not None:
            try:MISSION_TRACK.poll(world,engine,JOIN_FLOW)
            except Exception as exc:MISSION_TRACK.fail(exc)
        if MAP_START is not None and MISSION_TRACK.ready:
            read(lambda:MAP_START.check(world,engine))
        if AI_WATCH is not None:
            read(lambda:AI_WATCH.poll(world,engine))
        if DIALOG_WATCH is not None:
            read(lambda:DIALOG_WATCH.poll(world,engine))
        if PLAY_PROBE is not None:
            try:PLAY_PROBE.poll(world,engine,WORLD_SEED)
            except Exception as exc:PLAY_PROBE.log(error=type(exc).__name__)
    if loader_ready and not normal and LAN is not None and event.endswith(':Timer') and (WORLD_SEED is None or WORLD_SEED.verified):
        LAN.observe(world,engine)
    if (TRAVEL_TARGET is not None and not travel_attempted
            and event.endswith((':StartMatch', ':Timer', ':Tick'))
            and str(world._path_name()).split('.')[0].lower()=='menumap'
            and int(world.NetMode)==1 and len(engine.GamePlayers)==0
            and int(world.Game.NumPlayers)==0 and int(world.Game.MaxPlayers)==1):
        if TRACE is not None and not TRACE.travel_ready(world,engine):
            return
        if MAP_START is not None:MAP_START.register()
        travel_attempted=True
        write(event='server_travel_requested')
        try:
            destination='Loader' if LOADER_TRIAL is not None else TRAVEL_TARGET
            world.ServerTravel(destination+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
            write(event='server_travel_returned')
        except Exception as exc:
            write(event='server_travel_failed',kind=type(exc).__name__)

def callback_for(event):
    def on_event(obj,args,ret,func):
        global last
        if count>=MAX_ROWS:return
        # A terminal request expires quickly. During both reconnects, also
        # check for a completed selection on the next game timer instead of
        # waiting for the global sample throttle shared with actor events.
        if (GUEST_TRAVEL is not None and (GUEST_TRAVEL.phase in ('queued','preparing_departure')
                or (GUEST_TRAVEL.reconnect and GUEST_TRAVEL.phase in ('travelling','reopening'))
                or (GUEST_TRAVEL.round_trip and GUEST_TRAVEL.phase=='rejoining'
                    and not GUEST_TRAVEL.shortened))
                and event=='Engine.GameInfo:Timer'):
            try:
                engine=unrealsdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
                GUEST_TRAVEL.poll(obj.WorldInfo,engine,event)
            except Exception as exc:GUEST_TRAVEL.stop(type(exc).__name__)
        if (LOADER_TRIAL is not None and LOADER_TRIAL.phase=='travel' and not LOADER_TRIAL.failed
                and event.endswith((':PostBeginPlay',':StartMatch',':Timer',':Tick'))):
            try:
                w=obj.WorldInfo
                if ci_package(w)=='interlude_p':
                    engine=unrealsdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0")
                    LOADER_TRIAL.poll(w,engine,event)
            except Exception as exc:LOADER_TRIAL.stop(type(exc).__name__)
        if (LOADER_TRIAL is None and MAP_START is not None and travel_attempted and not MAP_START.done
                and event.endswith((':PostBeginPlay',':StartMatch',':Timer'))):
            try:MAP_START.early(obj,event)
            except Exception as exc:MAP_START.stop(type(exc).__name__)
        now=time.monotonic()
        interval = 0.7 if count<45 else 2.5
        if event in events and now-last<interval and event.rsplit(':',1)[-1] not in LIFECYCLE:return
        events.add(event)
        last=now
        try:sample(obj,event,args)
        except Exception:pass
    return on_event

write(event='init')
targets={
    'Engine.GameInfo':('InitGame','PostBeginPlay','StartMatch','Timer','PostLogin','Logout','PostCommitMapChange','PreCommitMapChange','Tick'),
    'Engine.WorldInfo':('PostBeginPlay','Timer'),
    'Engine.GameReplicationInfo':('PostBeginPlay','Timer'),
    'WillowGame.WillowGameReplicationInfo':('Timer',),
    'WillowGame.WillowGameInfo':('InitGame','PostBeginPlay','StartMatch','Timer','Tick','PostCommitMapChange','PreCommitMapChange','CheckMapChangeConditions'),
    'Engine.PlayerController':('PlayerTick',),
    'Engine.Actor':('PostBeginPlay','Timer'),
    'WillowGame.WillowCoopGameInfo':('InitGame','PostBeginPlay','StartMatch','PostLogin','Timer','Logout','Tick','PostCommitMapChange'),
}
for cls,methods in targets.items():
    if cls.endswith('GameInfo'):
        methods=tuple(dict.fromkeys(methods+LIFECYCLE))
    for method in methods:
        event=cls+':'+method
        if method in LIFECYCLE:
            try: hooks.add_hook(event,hooks.Type.PRE,'bl2_lab.before',callback_for('begin/'+event))
            except Exception:write(event='registration_error')
        try: hooks.add_hook(event,hooks.Type.POST,'bl2_lab.reader',callback_for(event))
        except Exception:write(event='registration_error')
write(event='ready')
