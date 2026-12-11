"""Read text drawing records from EMF vectors; pure Python, never render/execute."""
from __future__ import annotations
import struct

def emf_fragments(data:bytes, max_records=300000):
    if len(data)<88 or data[:4]!=b'\x01\0\0\0' or data[40:44]!=b' EMF':
        return None,[]
    bound=list(struct.unpack_from('<iiii',data,8)); pos=0; out=[]
    for _ in range(max_records):
        if pos+8>len(data):break
        typ,sz=struct.unpack_from('<II',data,pos)
        if sz<8 or pos+sz>len(data):break
        if typ in (83,84) and sz>=76:
            x,y,n,offset=struct.unpack_from('<iiII',data,pos+36)
            width_bytes=n*(2 if typ==84 else 1)
            if 0<n<=250000 and offset and offset+width_bytes<=sz:
                decoded=data[pos+offset:pos+offset+width_bytes].decode('utf-16le' if typ==84 else 'cp1252',errors='replace').strip('\x00 ')
                if decoded.strip():
                    # Windows drawing coordinates, not Word page x/y positions.
                    out.append({'text':decoded,'x':x,'y':y,'emf_record_offset':pos})
        pos+=sz
        if typ==14:break
    return bound,out

def positioned_rows(frags, y_tolerance=2):
    groups=[]
    for f in sorted(frags,key=lambda f:(f['y'],f['x'])):
        if not groups or f['y']-groups[-1][0]['y']>y_tolerance:groups.append([])
        groups[-1].append(f)
    for i,r in enumerate(groups,1):
        r.sort(key=lambda f:f['x'])
        for j,f in enumerate(r,1):
            f['visual_row_hint']=i
            f['fragment_index']=j
    return groups
