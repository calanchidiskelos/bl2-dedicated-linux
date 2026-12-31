"""Private BL2 timing diagnostic. No raw datagrams or player data."""
import json, statistics, sys
from pathlib import Path
def rows(p):
    p=Path(p)
    if not p.exists():return []
    return [json.loads(l) for l in p.read_text(errors='replace').splitlines() if l.startswith('{') and l.endswith('}')]
folder, = Path('.').glob('trial-*/observer')
tr=rows(folder/'guest_travel.jsonl')
srv=rows(folder/'startup.jsonl')
br=rows('bridge.log')
route=rows('route.log')
net=[(ns/1e9,d,size) for row in route for ns,d,size in row.get('udp_timing',[])]
sync=[tuple(map(int,l.split())) for l in Path('sync.txt').read_text().splitlines() if len(l.split())==4]
if not sync:
    raise ValueError("Missing clock samples")

def adjusted(when):
    m0,raw,u,m1=min(sync,key=lambda r:abs(r[1]-when*1e9))
    return when+((m0+m1)/2-raw)/1e9
def report():
    linux=statistics.median((utc - (low+high)/2)/1e9 for low,_,utc,high in sync)
    host=[r['system_ns']/1e9-r['hook_wall']-linux for r in srv if 'system_ns' in r]
    if host:print('offset (ms) min, median, max',*(round(x*1e3,3) for x in (min(host),statistics.median(host),max(host))))
    print('udp batches',len(net))
    for sid in sorted({x['admission'] for x in srv if 'save_first' in x}):
        rows1=[x for x in srv if 'save_first' in x and x['admission']==sid]
        print('admission',sid,[(x['save_first'],round(adjusted(x['hook_wall']),6)) for x in rows1 if x['save_first'] in {'ServerUpdatePRIWithSaveGame','ClientApplySaveGame','ServerItemSaveGameDataCompleted','ApplyInventorySaveGameData'}])
    for x in tr:
        if x['event'] in ['closure_call','leaving']:
            print(x['event'],x.get('admission'),x.get('world'),x.get('method'),round(adjusted(x['hook_wall']),6))
    for b in br:
        if b['event'] in ['socket_end','port_closed','handoff','manual_game','closed']:
            t=b.get('traffic',{})
            if t:
                print(b['event'],t['number'],b['wall'],{k:round((t[k]['last_ns'] or 0)/1e9,6) for k in ('from_client','from_peer','to_client')})
            else:
                print(b['event'],b['number'],round((b['last_seen_start_ns'] or 0)/1e9,6),round(b['absent_end_ns']/1e9,6))
    if 'detail' in sys.argv:
        for x in tr:
            if x.get('method')!='Destroyed' or 'hook_wall' not in x:continue
            base=adjusted(x['hook_wall'])
            print('admission',x.get('admission'),'leg',x['leg'],'ms relative to Destroyed')
            print('server relay',[(round((t-base)*1000,2),d,size) for t,d,size in net if -0.5<t-base<0.7][-35:])
            for b in br:
                if b['event']!='port_closed' or b['traffic']['number']!=x.get('admission'):continue
                print('client relay',[(round((t/1e9-base)*1000,2),d,size) for t,d,size in b['traffic']['recent'] if -0.6<t/1e9-base<0.7])
if __name__=='__main__':report()
