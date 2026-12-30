"""Read campaign metadata only, offline. PC WSG v2, BL2 WillowTwoSave."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import re


def fields(data):
    pos=0
    def varint():
        nonlocal pos
        number=0
        for shift in range(0,70,7):
            if pos>=len(data):raise ValueError("truncated field")
            byte=data[pos]
            pos+=1
            if shift==63 and byte>1:raise ValueError("invalid varint")
            number |= (byte & 127)<<shift
            if byte<128:return number
        raise ValueError("oversized varint")
    record=defaultdict(list)
    while pos<len(data):
        tag=varint()
        kind=tag&7
        key=tag>>3
        if key<=0 or key>=2**29:raise ValueError("invalid key")
        if kind==0:
            value=varint()
        else:
            if kind not in (1,2,5):raise ValueError("unsupported type")
            size=varint() if kind==2 else (4 if kind==5 else 8)
            if pos+size>len(data):raise ValueError("truncated message")
            value=data[pos:pos+size]
            pos+=size
        record[key].append(value)
    return record


def one(record,key,default=0):
    return record.get(key,[default])[-1]


def label(raw):
    return raw.decode("ascii") if re.fullmatch(rb'[A-Za-z0-9._:]{1,130}',raw) else None


def visited_stations(data):
    """Read visited teleporter names in save order and require the last station among them."""
    save=fields(data)
    if not 1<=len(save[16])<=128 or len(save[17])!=1:
        raise ValueError('Invalid station count')
    def station(raw):
        if not isinstance(raw,bytes) or not re.fullmatch(rb'[A-Za-z0-9_]{1,63}',raw):
            raise ValueError('Invalid station name')
        return raw.decode('ascii')
    names=[station(raw) for raw in save[16]]
    seen={name.casefold() for name in names}
    if len(seen)!=len(names) or station(save[17][0]).casefold() not in seen:
        raise ValueError('Inconsistent visited stations')
    return names


def campaign(data):
    save=fields(data)
    last=one(save,49)
    complete=one(save,7)
    op=0
    for raw in save[53]:
        packed=fields(raw)
        quantity=one(packed,2)&0xffffffff
        if quantity<2**31:continue
        code=(2**32-quantity)
        ident=code&255
        value=(code>>8)&0x7fffff
        if ident==2:
            last+=value
            complete+=one(packed,4)&255
        if ident==5:op=value
    rows=[]
    for i,raw in enumerate(save[18]):
        play=fields(raw)
        missions=[fields(x) for x in play[3]]
        rows.append(dict(slot=i,index=one(play,1,None),active=label(one(play,2,b'')),
                         journal=len(missions),status=dict(Counter(one(m,2) for m in missions))))
    regions=[fields(x) for x in save[29]]
    return dict(level=one(save,2),last=last,completed_modes=complete,op=op,
                station=label(one(save,17,b'')),diaries=rows,
                stages=dict(Counter((str(one(x,5,None))+'/'+str(one(x,2))) for x in regions)))


def world_seed(data):
    """Narrow read-only projection of an unfiltered base-game journal. No player or rewards."""
    meta=campaign(data)
    if not (meta['last']==2 and meta['completed_modes']==2 and meta['op']==0 and 1<=meta['level']<=80):
        raise ValueError('Trial only supports the UVHM OP0 reference')
    pages=fields(data)[18]
    if len(pages)!=3:
        raise ValueError('Unexpected diary count')
    page=fields(pages[2])
    if one(page,1,2)!=2 or page[5] or not 1<=len(page[3])<=128:
        raise ValueError('Unsupported diary')
    result=dict(mode=meta['last'],level=meta['level'],active=label(one(page,2,b'')),missions=[])
    seen=set()
    for raw in page[3]:
        m=fields(raw)
        name=label(one(m,1,b''))
        if (not name or name.lower() in seen or not re.fullmatch('(?i)gd_[a-z0-9_]+(?:[.][a-z0-9_]+)+',name)
            or one(m,2) not in (1,4) or one(m,3) or one(m,4) or one(m,8)
            or m[7] or one(m,10) not in (0,1) or not 1<=one(m,11)<=100):
            raise ValueError('Unsupported mission type')
        seen.add(name.lower())
        index=one(m,6)
        if index==2**64-1:index=-1
        # This test supports only single-byte packed non-negative progress values.
        progress=one(m,5,b'')
        if (not -1<=index<=255 or len(m[5])!=1 or not isinstance(progress,bytes)
                or not 1<=len(progress)<=255 or max(progress)>127):
            raise ValueError('Unsupported objective set')
        result['missions'].append(dict(name=name,status=one(m,2),progress=list(progress),
                                       index=index,heard=bool(one(m,10)),stage=one(m,11)))
    if result['active'] not in {m['name'] for m in result['missions'] if m['status']==1}:
        raise ValueError('Selected mission missing')
    return result


def metadata(path):
    from read_wsg import decode_wsg
    p=Path(path)
    if not p.is_file() or p.is_symlink() or not 24<p.stat().st_size<=262168:
        raise ValueError("invalid file")
    return campaign(decode_wsg(p.read_bytes()))


if __name__=='__main__':
    import sys
    for arg in sys.argv[1:]:
        print(json.dumps(metadata(arg)))
