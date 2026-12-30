"""Read-only UnrealSDK observation on the game thread. No gameplay or login changes."""
import time
import json
from pathlib import Path
import unrealsdk
from unrealsdk import hooks

DEST=Path(__file__).absolute().with_name('world.jsonl')
count=0
last=-100.
events=set()

def write(**fields):
    global count
    if count>=160:return
    fields['wall']=round(time.monotonic(),3)
    with DEST.open('a',encoding='utf-8') as fp:
        fp.write(json.dumps(fields,sort_keys=True)+'\n')
    count+=1

def read(getter):
    try:return getter()
    except Exception:return None

def sample(obj,event):
    world=read(lambda:obj.WorldInfo)
    if world is None:return
    engine=read(lambda:unrealsdk.find_object("WillowGame.WillowGameEngine","Transient.WillowGameEngine_0"))
    write(event=event,
          world=read(lambda:str(world._path_name()).split('.')[0][:48]),
          level=read(lambda:str(world.CommittedPersistentLevel._path_name()).split('.')[0][:48]),
          seconds=read(lambda:round(float(world.TimeSeconds),3)),
          net=read(lambda:int(world.NetMode)),
          local=read(lambda:len(engine.GamePlayers)),
          game=read(lambda:str(world.Game.Class.Name)[:64]),
          players=read(lambda:int(world.Game.NumPlayers)),
          limit=read(lambda:int(world.Game.MaxPlayers)),
          identities=read(lambda:len(world.GRI.PRIArray)))

def callback_for(event):
    def on_event(obj,args,ret,func):
        global last
        if count>=160:return
        now=time.monotonic()
        if event in events and now-last<3 and not event.endswith((':PostLogin',':Logout')):return
        events.add(event)
        last=now
        try:sample(obj,event)
        except Exception:pass
    return on_event

write(event='init')
targets={
    'Engine.GameInfo':('InitGame','PostBeginPlay','StartMatch','Timer','PostLogin','Logout'),
    'Engine.WorldInfo':('PostBeginPlay','Timer'),
    'Engine.GameReplicationInfo':('PostBeginPlay','Timer'),
    'WillowGame.WillowGameReplicationInfo':('Timer',),
    'WillowGame.WillowCoopGameInfo':('InitGame','PostBeginPlay','StartMatch','PostLogin','Timer','Logout'),
    'WillowGame.WillowGameInfo':('InitGame','PostBeginPlay','StartMatch','Timer'),
    'Engine.PlayerController':('PlayerTick',),
    'Engine.Actor':('PostBeginPlay',),
}
for cls,methods in targets.items():
    for method in methods:
        event=cls+':'+method
        try: hooks.add_hook(event,hooks.Type.POST,'bl2_lab.reader',callback_for(event))
        except Exception:write(event='registration_error')
write(event='ready')
