"""Read-only, bounded sampling. Emit only state, counts and known game folder labels."""
import json
from pathlib import Path
import re
import time

PACKS = {p.lower(): p for p in (
    'Allium Anecana Anemone Aster CommDay2013 Flax Gardenia01 Gardenia04 Gardenia05 '
    'Gladiolus Iris Lilac Lobelia LootChest2 Mancana Nasturtium Orchid Peony PN2 '
    'POGamestop POPremierClub Sage Tulip').split()}
COUNTS = ('AllContent', 'ContentPackages', 'InstalledContent', 'RejectedContent',
          'DLCConfigCacheChanges', 'DlcFullyLoadedPackageReferencers')
BUNDLES = ('DLCBundles','NamedDLCBundles','NamedDLCCompatibilityBundles','OldCompatibilityBundles')
FLAGS = ('bCanEnumerateMarketplaceContent','bCanInstallCompatibilityContent',
         'bCouldInstallCompatibilityContent','bDlcEnumOutstanding','bDlcOfferEnumInstallPending',
         'bDlcOfferEnumOutstanding')


def dlc_read(obj, name):
    try:
        return getattr(obj,name)
    except Exception:
        return None


def dlc_count(obj, name):
    try:
        return len(getattr(obj,name))
    except Exception:
        return None


def dlc_label(value):
    """Match only known exact path components. Never write paths or raw names."""
    if type(value) is not str:
        return None
    parts = value.lower().replace('\\','/').split('/')
    root=next((PACKS[part] for part in parts if part in PACKS),None)
    kind=next((name for name in ('compat','lic') if name in parts), None)
    if root:
        return root+('/'+kind if kind else '')
    return None


def dlc_status(value):
    if type(value) is bool or (type(value) is int and 0<=value<256):
        return value
    label=dlc_read(value,'name')
    if isinstance(label,str) and re.fullmatch(r'[A-Za-z0-9_]{1,64}',label) and label not in ('ContentState','Result','ContentType'):
        return label
    try:
        num=int(value)
        if 0<=num<=65535 and type(value) not in (str,bytes):
            return num
    except Exception:
        pass
    return None


def dlc_describe(entry):
    names=sorted(k for k in dir(entry) if not k.startswith('_') and k.isidentifier()
                 and not any(b in k.lower() for b in ('license','account','token','key','user','player','password'))
                 and len(k)<64)
    label=dlc_label(entry)
    fields={}
    for k in names:
        if k.lower() in ('name','contentname','bundle','bundlename','contentpath','path','directory',
                         'contentdirectory','directoryname','dlcname','dlcpath','rootdir','contentpackagename'):
            hit=dlc_label(dlc_read(entry,k))
            if hit and (not label or '/' in hit):
                label=hit
        if k in ('ContentType','Result') or any(f in k.lower() for f in ('state','status','corrupt','valid','install','compat','error','reason','reject','failed')):
            value=dlc_status(dlc_read(entry,k))
            if value is not None:
                fields[k]=value
            elif k in ('Result','ContentType'):
                fields[k]=type(dlc_read(entry,k)).__name__[:40]
    return label,fields,names[:45]


def dlc_collections(manager):
    result={}
    for attr in ('InstalledContent','RejectedContent'):
        seq=dlc_read(manager,attr)
        if seq is None:
            continue
        summary={}
        schema=[]
        try:
            for i,entry in enumerate(seq):
                if i>=64:
                    break
                label,flags,names=dlc_describe(entry)
                if i==0:
                    schema=names
                k=json.dumps(flags,sort_keys=True)
                into=summary.setdefault(k,dict(flags=flags,labels=[],count=0))
                into['count']+=1
                if label:
                    into['labels'].append(label)
            result[attr]=dict(schema=schema,groups=list(summary.values()))
        except Exception as exc:
            result[attr]=dict(unavailable=type(exc).__name__)
    return result


class DlcTrace:
    def __init__(self,path,api,before=False,compatibility=False):
        if compatibility and not before:
            raise ValueError('Compatibility test requires pre-travel refresh')
        self.compatibility=compatibility
        self.before=before
        self.request_at=None
        self.complete_at=None
        self.path=Path(path)
        self.start=time.monotonic()
        self.rows=0
        self.last=None
        self.last_time=-100.
        self.details=None
        for cls,methods in [('WillowGame.WillowDownloadableContentManager',
                             ['RefreshDLC','RefreshDLCComplete']),
                            ('Engine.DownloadableContentEnumerator',['FindDLC'])]:
            for method in methods:
                event=cls+':'+method
                for hook,where in [(api.Type.PRE,'pre'),(api.Type.POST,'post')]:
                    try:
                        api.add_hook(event,hook,'dlc_trace.'+where,self.callback(method,where))
                    except Exception:
                        self.log(missing=method,phase=where)
        self.log(begin=True)

    def travel_ready(self,world,engine):
        if not self.before:
            return True
        if (str(world._path_name()).split('.')[0].lower()!='menumap' or int(world.NetMode)!=1
                or len(engine.GamePlayers)!=0 or world.Game.NumPlayers!=0 or world.Game.MaxPlayers!=1
                or world.TimeSeconds<2 or len(world.PreparingLevelNames)):
            return False
        manager=engine.DLCManager
        if (str(manager.Class.Name)!='WillowDownloadableContentManager'
                or str(manager.Name).startswith('Default__') or manager.bDlcEnumOutstanding
                or manager.bDlcOfferEnumOutstanding):
            return False
        now=time.monotonic()
        if self.request_at is None:
            if len(manager.AllContent) or len(manager.InstalledContent) or len(manager.RejectedContent):
                return False
            self.request_at=now
            self.log(request='RefreshDLC',world_at_request='menumap',compatibility=self.compatibility)
            try:
                if self.compatibility:
                    accepted=manager.RefreshDLC(True,False)
                    self.log(refresh_result=dlc_status(accepted))
                else:
                    manager.RefreshDLC()
            except Exception as exc:
                self.log(failure=type(exc).__name__)
            return False
        if not len(manager.InstalledContent) and not len(manager.RejectedContent):
            return False
        if self.compatibility and (not manager.bCanInstallCompatibilityContent or len(manager.RejectedContent)):
            return False
        if self.complete_at is None:
            self.complete_at=now
        if now-self.complete_at<6:
            return False
        self.log(travel_ready=True)
        return True

    def callback(self,method,where):
        def observe(obj,args,ret,func):
            try:
                self.log(call=method,phase=where)
            except Exception:
                pass
        return observe

    def log(self,**row):
        if self.rows>=250:
            return
        self.rows+=1
        with self.path.open('a',encoding='utf-8') as fp:
            fp.write(json.dumps(dict(t=round(time.monotonic()-self.start,3),**row),sort_keys=True)+'\n')

    def poll(self,world,engine,event):
        now=time.monotonic()
        manager=dlc_read(engine,'DLCManager')
        enum=dlc_read(engine,'DLCEnumerator')
        if manager is None or enum is None:
            if now-self.last_time>=5:
                self.log(wait_manager=manager is None,wait_enumerator=enum is None)
                self.last_time=now
            return
        title=str(world._path_name()).split('.')[0].lower()
        row={'world':title if title in ('menumap','glacial_p','interlude_p','loader') else 'other',
             'net':int(world.NetMode),'local':len(engine.GamePlayers),
             'state':dlc_status(dlc_read(manager,'ContentState'))}
        if title=='loader':
            try:level=str(world.CommittedPersistentLevel._path_name()).partition('.')[0].lower()
            except Exception:level=None
            row['level']=level if level in ('interlude_p','glacial_p') else None
        row.update({name:dlc_count(manager,name) for name in COUNTS})
        row.update({name:dlc_count(enum,name) for name in BUNDLES})
        row.update({name:dlc_status(dlc_read(manager,name)) for name in FLAGS})
        if row!=self.last or now-self.last_time>=5:
            self.last=row
            self.last_time=now
            key=(row['InstalledContent'],row['RejectedContent'],row['state'])
            extra={}
            if self.details!=key:
                self.details=key
                extra['entries']=dlc_collections(manager)
            self.log(**row,**extra)
