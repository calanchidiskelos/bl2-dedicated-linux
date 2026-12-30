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
MAX_ROWS=1024
TRAVEL_TARGET = None
LAN = None
TRACE = None
INIT_WATCH = None
WORLD_SEED = None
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
        try:
            INIT_WATCH.poll(world,engine)
        except Exception as exc:
            INIT_WATCH.log(failure=type(exc).__name__)
    if WORLD_SEED is not None and event.endswith(':Timer'):
        WORLD_SEED.poll(world,engine)
    if LAN is not None and event.endswith(':Timer') and (WORLD_SEED is None or WORLD_SEED.verified):
        LAN.observe(world,engine)
    if (TRAVEL_TARGET is not None and not travel_attempted
            and event.endswith((':StartMatch', ':Timer', ':Tick'))
            and str(world._path_name()).split('.')[0].lower()=='menumap'
            and int(world.NetMode)==1 and len(engine.GamePlayers)==0
            and int(world.Game.NumPlayers)==0 and int(world.Game.MaxPlayers)==1):
        if TRACE is not None and not TRACE.travel_ready(world,engine):
            return
        travel_attempted=True
        write(event='server_travel_requested')
        try:
            world.ServerTravel(TRAVEL_TARGET+'?dedicated=true?bIsLanMatch=true?MaxPlayers=1',True,False)
            write(event='server_travel_returned')
        except Exception as exc:
            write(event='server_travel_failed',kind=type(exc).__name__)

def callback_for(event):
    def on_event(obj,args,ret,func):
        global last
        if count>=MAX_ROWS:return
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
