"""Run one local relay as our own uid in the network owned by the second BL2 lab."""
from pathlib import Path
import sys, os, fcntl
w=Path(__file__).resolve().parent
os.chdir(w)
os.umask(0o077)
scope=Path('/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/bl2-guest-ui.scope')
def require(test):
    if not test: raise SystemExit('Client lab check failed')
require(os.getuid()==os.geteuid()==1000 and (w/'home').stat().st_mode&0o077==0)
require(Path((w/'session/cgroup').read_text().strip())==scope)
require(sys.argv[1:] in [['check'],['trip'],['recover'],['beacon']])
found={}
for pid in (scope/'cgroup.procs').read_text().split():
    p=Path('/proc')/pid
    try:
        name=(p/'comm').read_text().strip()
        if name not in ('Borderlands2.ex','openbox'):continue
        require(p.stat().st_uid==1000 and (p/'root/home/bl2').samefile('home') and name not in found)
        require((p/'uid_map').read_text().split()==['1000','1000','1'])
        found[name]=p/'ns/net'
    except FileNotFoundError:continue
require(len(found)==2 and found['openbox'].samefile(found['Borderlands2.ex']))
host=Path('/proc/self/ns/net').stat().st_ino
network=os.open(found['openbox'],os.O_RDONLY)
guest=os.fstat(network).st_ino
require(guest!=host)
owner=fcntl.ioctl(network,0xb701) # NS_GET_USERNS, the parent that created the net, not Proton
require(os.fstat(owner).st_ino!=Path('/proc/self/ns/user').stat().st_ino)
child=os.open(found['openbox'].parent/'user',os.O_RDONLY)
require(os.fstat(child).st_ino!=Path('/proc/self/ns/user').stat().st_ino)
for fd in (network,owner,child):os.set_inheritable(fd,True)
args=['/usr/bin/nsenter','--user=/proc/self/fd/'+str(owner),'--net=/proc/self/fd/'+str(network),
      '--preserve-credentials','/usr/bin/setpriv','--no-new-privs','--inh-caps=-all',
      '--ambient-caps=-all','/usr/bin/nsenter','--user=/proc/self/fd/'+str(child),
      '--preserve-credentials','/usr/bin/python3','-I','-B','-u']
path=w.parent/'bl2-round50'/'peer-runtime'/'guest.sock'
if sys.argv[1]=='beacon':
    args+=['check_beacon.py',str(host),str(guest)]
else:
    args+=['lan_client.py','--host-net',str(host),'--guest-net',str(guest),'--socket',str(path)]
    if sys.argv[1]=='check':args+=['--check']
    if sys.argv[1]=='trip':
        trial,=path.parent.parent.glob('trial-*/observer/guest_travel.jsonl')
        require(trial.resolve()==trial and trial.is_file() and trial.stat().st_uid==os.getuid())
        args+=['--slow-load','--resume-trial',str(trial),'--selection-recovery','--seconds','1600']
        if os.environ.get('BL2_PACED_GUEST')=='1':args+=['--paced-guest']
    if sys.argv[1]=='recover':args+=['--recovery','--seconds','340']
os.execve(args[0],args,dict(PATH='/usr/bin:/bin',LANG='C.UTF-8'))
