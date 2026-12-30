"""Cumulative process-local dialogue dispatch counts and bounded manager samples."""
import re
import time

if 'iw_start_pair' not in globals():
    from init_watch import iw_call,iw_get,iw_func,iw_route,iw_names,iw_present,iw_scalar
    from dialog_watch import DialogWatch


class CompareDialog:
    sources=('WillowGame.WillowDialogManager','GearboxFramework.GearboxDialogManager',
             'GearboxFramework.GearboxDialogComponent','GearboxFramework.GearboxDialogEventData',
             'WillowGame.WillowDialogAct_Talk','GearboxFramework.GearboxDialogAct_Talk',
             'WillowGame.WillowPlayerController','WillowGame.WillowPawn')
    names=re.compile(r'Dialog|Subtitle|Talk|Spoke|Speech|Speak|Vocal|Echo|^ServerUse$|^ServerInteract$',re.I)
    ignore=re.compile(r'^(Get|Is|Find|Should|Can|Has|Check|Tick|Update|Debug|Draw|Test)',re.I)

    def __init__(self,sdk,emit):
        self.sdk=sdk
        self.emit=emit
        self.collector=DialogWatch('.',None)
        self.counts={}
        self.registered=False
        self.next_lookup=0.

    def counter(self,path):
        # No SDK reads, I/O, argument inspection or replacement in hooks.
        def after(_obj,_args,_ret,_func):
            if self.counts.get(path,1000000)<1000000:self.counts[path]+=1
        return after

    def register(self):
        if self.registered:return
        self.registered=True
        missed=0
        for cls in self.sources:
            try:default=self.sdk.find_class(cls).ClassDefaultObject
            except Exception:
                missed+=1
                continue
            for name in sorted(iw_names(default)):
                if len(self.counts)>=48:break
                if self.ignore.search(name) or not self.names.search(name):continue
                fn=iw_func(default,name)
                path=iw_route(fn)
                if (path in self.counts or path.partition(':')[0] not in self.sources
                        or path.partition(':')[2]!=name or iw_get(fn,'FunctionFlags') is None):continue
                try:
                    api=self.sdk.hooks
                    key='bl2_compare.dialog'
                    api.add_hook(path,api.Type.POST,key,self.counter(path))
                    if api.has_hook(path,api.Type.POST,key):self.counts[path]=0
                    else:missed+=1
                except Exception:missed+=1
        try:self.emit(dialog_hooks=sorted(self.counts),dialog_missing=missed)
        except Exception:pass

    def lookup(self,world,pc):
        if pc is not None and iw_get(pc,'WorldInfo')==world:
            return iw_call(iw_call(pc,'GetWillowGlobals'),'GetDialogManager'),'controller'
        # Never instantiate a manager on the empty dedicated server. Restrict
        # scans to at most one every four seconds and reject ambiguous matches.
        now=time.monotonic()
        if now<self.next_lookup:return None,'deferred'
        self.next_lookup=now+4
        found=[]
        for obj in self.sdk.find_all('WillowGame.WillowDialogManager'):
            if str(obj.Name).startswith('Default__'):continue
            if iw_get(obj,'WorldInfo') not in (None,world):continue
            found.append(obj)
            if len(found)>1:return None,'ambiguous'
        return (found[0] if found else None),'existing'

    def sample(self,world,engine,pc):
        row=dict(counts={k:v for k,v in self.counts.items() if v},
                 audio_device=iw_present(engine,'AudioDevice'),use_sound=iw_scalar(iw_get(engine,'bUseSound')))
        try:
            manager,source=self.lookup(world,pc)
            row['source']=source
            if source in ('deferred','ambiguous'):row['manager']=None
            else:row.update(self.collector.collect(world,manager))
        except Exception:
            row.update(manager=None,unavailable=True)
        return row
