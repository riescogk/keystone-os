"""Keystone Milestone 1.2, no LibreOffice: extract native + text-bearing vector tables
from Word .doc (binary/OLE) and .docx (OOXML), read-only and fully offline.

Important: legacy .doc native cell grids and physical page numbers are NOT
reconstructable with certainty by this prototype; output flags these fields.
No report is ever marked verified.
"""
from __future__ import annotations
import argparse,collections,csv,hashlib,json,posixpath,re,struct,sys,time,unicodedata,zipfile,zlib
from pathlib import Path
from xml.etree import ElementTree as ET
from ole_reader import OleReader,OleError
from emf_reader import emf_fragments,positioned_rows
from table_analysis import enhance
from word_locations import PAGE_COLUMNS, page_map_rows, read_page_map
MAX_INPUT=120*1024*1024
MAX_DOCX_EXPANDED=300*1024*1024
MAX_VECTOR=24*1024*1024
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
V='{urn:schemas-microsoft-com:vml}'


def to_key(s):return ''.join(c for c in unicodedata.normalize('NFKC',s).casefold() if c.isalnum())

def clean_field_text(raw):
    """Use displayed field RESULT, not field instructions, for common Word fields."""
    result=[];stack=[]
    for c in raw:
        if c=='\x13':stack.append('instruction');continue
        if c=='\x14':
            if stack:stack[-1]='result'
            continue
        if c=='\x15':
            if stack:stack.pop()
            continue
        if not stack or all(v=='result' for v in stack):result.append(c)
    return ''.join(result)

def clx_pieces(word:bytes, table:bytes):
    if len(word)<0x1aa or struct.unpack_from('<H',word)[0]!=0xa5ec:raise ValueError('Unsupported Word binary format (expected Word 97+)')
    clx_off,clx_len=struct.unpack_from('<II',word,0x1a2)
    if not clx_len or clx_off+clx_len>len(table):raise ValueError('DOC piece table missing or out of bounds')
    blob=table[clx_off:clx_off+clx_len]
    pos=0
    while pos<len(blob):
        typ=blob[pos]
        if typ==1:
            if pos+3>len(blob):break
            pos+=3+struct.unpack_from('<H',blob,pos+1)[0]
        elif typ==2:
            if pos+5>len(blob):break
            num=struct.unpack_from('<I',blob,pos+1)[0]
            size=(num-4)//12
            if num<16 or (num-4)%12 or pos+5+num>len(blob):raise ValueError('Bad DOC PlcPcd size')
            raw=blob[pos+5:pos+5+num]
            cps=struct.unpack_from(f'<{size+1}I',raw,0)
            pieces=[]
            for i in range(size):
                cp0,cp1=cps[i:i+2]
                if cp1<cp0 or cp1-cp0>5_000_000:raise ValueError('Invalid DOC text piece')
                pcd=4*(size+1)+8*i
                fc=struct.unpack_from('<I',raw,pcd+2)[0]
                compressed=bool(fc&0x40000000)
                actual=(fc&0x3fffffff)//2 if compressed else (fc&0x3fffffff)
                n=(cp1-cp0)*(1 if compressed else 2)
                if actual+n>len(word):raise ValueError('DOC text piece outside WordDocument stream')
                content=word[actual:actual+n].decode('cp1252' if compressed else 'utf-16le','replace')
                pieces.append((cp0,cp1,content))
            return pieces
        else:raise ValueError('Unexpected CLX record')
    raise ValueError('PlcPcd not found in DOC')

def extract_raw_doc_text(o):
    word=o.get('WordDocument')
    table=o.get('1Table' if word[11]&2 else '0Table')
    pieces=clx_pieces(word,table)
    # The piece table includes Word controls, including table cell mark \x07.
    return ''.join(x[2] for x in pieces),len(pieces)

def native_candidates_from_doc(raw):
    """Conservative discovery of cell-marker groups, NOT a certified native grid.

    In binary Word files, table layout exists in paragraph property runs. We do
    not infer columns/rows from plain \x07 terminators and incorrectly certify a grid.
    """
    results=[]
    # Collect groups of adjacent Word cell markers. Break across page breaks or
    # long uninterrupted narrative, not only when a blank cell is encountered.
    starts=[m.start() for m in re.finditer('\x07',raw)]
    if not starts:return results
    clusters=[];cur=[]
    last=-1
    for i in starts:
        gap=raw[last+1:i] if last>=0 else raw[:i]
        boundary=last>=0 and ('\x0c' in gap or len(gap)>950 or gap.count('\r')>5)
        if boundary and cur:clusters.append(cur);cur=[]
        cur.append(i);last=i
    if cur:clusters.append(cur)
    for indexes in clusters:
        if len(indexes)<4:continue
        start=max(0,indexes[0]-250)
        # Extract raw cell values between individual markers. The first cell
        # can start before the first marker; its exact boundary is unknown.
        cells=[];prev=indexes[0]
        for idx in indexes[1:]:
            val=clean_field_text(raw[prev+1:idx]).replace('\x0b','\n').strip('\x07\r\t\x00 ')
            cells.append({'cell_sequence':len(cells)+1,'raw_text':val[:2000],'approximate_character_offset':prev+1})
            prev=idx
        if sum(bool(c['raw_text']) for c in cells)<2:continue
        context=clean_field_text(raw[start:indexes[0]]).replace('\r',' ').replace('\x07',' ')
        results.append({'type':'native_doc_candidate','status':'partial','table_identity_status':'unknown',
                        'reason':'Binary DOC cell separators recovered but exact native row/column layout and page positions require Word PAPX/TAP properties; not certified.',
                        'source_location':{'physical_page':None,'printed_page':None,'document_character_offset':indexes[0],'offset_status':'exact_character_position','source_stream':'WordDocument'},
                        'context_hint':context[-150:].strip(),'raw_cell_sequence':cells,
                        'raw_cell_markers':len(indexes),'row_count':None,'column_count':None})
    return results

def officeart_images(data:bytes):
    """Walk OfficeArt BLIP candidates inside the Word 'Data' stream.

    Supports zlib-compressed EMF/WMF metafile BLIPs (F01A/F01B). No linked
    objects are dereferenced, decompression is size-limited, and macros never run.
    """
    seen=set();out=[]
    for rec in (0xf01a,0xf01b,0xf01d,0xf01e,0xf01f):
        pattern=struct.pack('<H',rec); pos=0
        while True:
            idx=data.find(pattern,pos)
            if idx<0:break
            pos=idx+2
            if idx<2:continue
            start=idx-2
            header,rectype,payload=struct.unpack_from('<HHI',data,start)
            if header&15 or rectype!=rec or payload<24 or payload>MAX_INPUT or start+8+payload>len(data):continue
            if start in seen:continue
            seen.add(start)
            if rec in (0xf01a,0xf01b):
                decoded=None
                for delta in (58,74):
                    raw=data[start+delta:start+8+payload]
                    if raw[:2] not in (b'\x78\x9c',b'\x78\xda',b'\x78\x01'):continue
                    try:
                        dec=zlib.decompressobj()
                        decompressed=dec.decompress(raw,MAX_VECTOR+1)
                        if not dec.eof or len(decompressed)>MAX_VECTOR:continue
                        decoded=decompressed;break
                    except zlib.error:pass
                if decoded is None:
                    out.append({'type':'unsupported_vector','status':'unverified','stream_byte_offset':start,'record_type':hex(rec),'reason':'Compressed vector unsupported or exceeds safety limit'});continue
                bounds,frags=emf_fragments(decoded)
                if bounds is None:
                    out.append({'type':'unsupported_vector','status':'unverified','stream_byte_offset':start,'record_type':hex(rec),'reason':'Metafile is not EMF text-record format'});continue
                if frags:
                    rows=positioned_rows(frags)
                    identifiers=list(dict.fromkeys(f['text'] for f in frags if re.fullmatch(r'N\d[A-Za-z_0-9]+',f['text'].strip())))
                    out.append({'type':'vector','status':'partial','stream_byte_offset':start,'record_type':hex(rec),
                                'raw_vector_rows':rows,'fragment_count':len(frags),'vector_bounds':bounds,
                                'sha256':hashlib.sha256(decoded).hexdigest(),'identifiers':identifiers,
                                'title_hint':next((f['text'] for row in rows[:4] if len(row)==1 for f in row if len(f['text'])<160),None),
                                'reason':'EMF text fragments extracted without Word rendering; grid boundaries and clipped visibility not certified'})
                else:
                    out.append({'type':'vector_no_text','status':'unverified','stream_byte_offset':start,'record_type':hex(rec),'reason':'EMF vector without extractable text'})
            else:
                # JPEG, PNG and other bitmap BLIPs: often photos; do not call
                # them tables without actual classification.
                out.append({'type':'raster_unclassified','status':'unverified','stream_byte_offset':start,'record_type':hex(rec),'reason':'Bitmap object; table vs photo/map/chart unknown'})
    return sorted(out,key=lambda o:o['stream_byte_offset'])

def xml_text(node):
    return ''.join(t.text or '' for t in node.iter(W+'t')) if node is not None else ''

def docx_extract(path):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist())>MAX_DOCX_EXPANDED:raise ValueError('DOCX exceeds expanded ZIP limit')
        if 'word/document.xml' not in z.namelist():raise ValueError('Missing DOCX document.xml')
        root=ET.fromstring(z.read('word/document.xml'))
        rel={}
        if 'word/_rels/document.xml.rels' in z.namelist():
            rr=ET.fromstring(z.read('word/_rels/document.xml.rels'))
            for r in rr:
                if r.get('TargetMode')=='External':continue
                target=r.get('Target','')
                if target.startswith('/'):dest=target.lstrip('/')
                else:dest=posixpath.normpath('word/'+target)
                if dest.startswith('word/media/'):rel[r.get('Id')]=dest
        body=root.find(W+'body')
        if body is None:raise ValueError('Missing Word body')
        out=[];heading=None;previous=None;counter=0
        def pictures(el):
            for nd in el.iter():
                rid=nd.get(R+'embed') if nd.tag==A+'blip' else nd.get(R+'id') if nd.tag==V+'imagedata' else None
                if not rid or rid not in rel:continue
                part=rel[rid];suffix=Path(part).suffix.lower()
                if part not in z.namelist():continue
                data=z.read(part)
                bounds,frags=emf_fragments(data) if suffix in ('.emf','.wmf') else (None,[])
                if frags:
                    rows=positioned_rows(frags)
                    out.append({'type':'vector','status':'partial','source_location':{'physical_page':None,'printed_page':None,'relationship_id':rid,'media_part':part,'source_stream':'word/document.xml'},'raw_vector_rows':rows,
                                'fragment_count':len(frags),'vector_bounds':bounds,'sha256':hashlib.sha256(data).hexdigest(),'title_hint':next((f['text'] for r in rows[:4] if len(r)==1 for f in r if len(f['text'])<160),None),
                                'reason':'Embedded EMF text, but grid and Word page not certified'})
                else:
                    out.append({'type':'image_unclassified','status':'unverified','source_location':{'physical_page':None,'printed_page':None,'media_part':part,'relationship_id':rid,'source_stream':'word/document.xml'},
                                'reason':'Potential image/table; text extraction unsupported or image has no text'})
        for child in body:
            if child.tag==W+'p':
                ptxt=xml_text(child).strip()
                st=child.find(W+'pPr/'+W+'pStyle')
                if st is not None and st.get(W+'val','').lower().startswith('heading'):heading=ptxt
                pictures(child)
                if ptxt:previous=ptxt[:160]
            elif child.tag==W+'tbl':
                rows=[]
                for ri,tr in enumerate(child.findall(W+'tr'),1):
                    rr=[];ci=1
                    for tc in tr.findall(W+'tc'):
                        cell='\n'.join(xml_text(p) for p in tc.findall(W+'p')).strip()
                        pr=tc.find(W+'tcPr'); sp=pr.find(W+'gridSpan') if pr is not None else None
                        span=max(1,min(int(sp.get(W+'val','1')),200)) if sp is not None else 1
                        rr.append({'row':ri,'column':ci,'column_span':span,'raw_text':cell});ci+=span
                    rows.append(rr)
                populated=sum(bool(c['raw_text']) for rr in rows for c in rr)
                if populated>1:
                    out.append({'type':'native_docx','status':'partial','context_hint':heading,'caption_hint':previous,
                                'source_location':{'physical_page':None,'printed_page':None,'source_stream':'word/document.xml','block_index':counter},
                                'raw_rows':rows,'reason':'DOCX native grid extracted; cannot certify actual Word page or table-vs-layout classification without layout evaluation'})
                pictures(child)
            counter+=1
        return out,{'method':'docx OOXML read-only','pieces':None}

def read_summary_page_count(o):
    try:
        b=o.get('\x05SummaryInformation')
        if len(b)<48:return None
        section_off=struct.unpack_from('<I',b,44)[0]
        if section_off+8>len(b):return None
        count=struct.unpack_from('<I',b,section_off+4)[0]
        for j in range(min(count,100)):
            propid,off=struct.unpack_from('<II',b,section_off+8+j*8)
            if propid==14 and section_off+off+8<=len(b):
                vt,value=struct.unpack_from('<II',b,section_off+off)
                if vt in (3,19) and 0<value<20000:return value
    except (KeyError,IndexError,struct.error):pass
    return None

def extract(path:Path):
    start=time.monotonic()
    if path.stat().st_size>MAX_INPUT:raise ValueError('Document exceeds 120 MiB limit')
    if path.suffix.lower()=='.doc':
        o=OleReader(path,MAX_INPUT)
        raw,pieces=extract_raw_doc_text(o)
        native=native_candidates_from_doc(raw)
        data=o.get('Data') if any(n=='Data' for n,_ in o.list_streams()) else b''
        graphics=officeart_images(data)
        # DOC Data-stream order is storage order, NOT documented visual order.
        for n in graphics:
            n['source_location']={'physical_page':None,'printed_page':None,'source_stream':'Data','stream_byte_offset':n['stream_byte_offset']}
        occurrences=native+graphics
        metadata={'method':'direct binary DOC/Compound File+CLX+OfficeArt','text_piece_count':pieces,'document_metadata_page_count':read_summary_page_count(o),'has_explicit_page_breaks':raw.count('\x0c')>0,'explicit_page_break_count':raw.count('\x0c')}
        location_warning='DOC content character positions and graphic Data-stream offsets are available; without a layout engine exact page and in-document graphic occurrence positions are not known.'
    elif path.suffix.lower()=='.docx':
        raw=''
        occurrences,metadata=docx_extract(path)
        location_warning='DOCX XML has no reliable physical Word pagination; exact page numbers require compatible layout processing.'
    else:raise ValueError('Expected .doc or .docx')
    for i,n in enumerate(occurrences,1):
        n['extraction_id']=f'{path.stem}-{i:04d}'
        n['source_file']=path.name
        n['table_identity_status']=n.get('table_identity_status','unconfirmed')
        n['location_verified']=False
    counts=collections.Counter(n['type'] for n in occurrences)
    doc = {'schema':'keystone-table-extraction-m1-direct-v1','document':{'filename':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'size_bytes':path.stat().st_size,**metadata},
            'summary':{'total_occurrences':len(occurrences),'counts':dict(counts),'complete_verified_tables':0,'discrepancies':None,'elapsed_seconds':round(time.monotonic()-start,2)},
            'occurrences':occurrences,
            'warnings':[location_warning,'No Word vs Excel comparisons are performed. No table is considered verified.','Raw EMF fragments may include clipped or off-grid content; displayed column/cell boundaries are not certified.','Image/graphic Data-stream order may differ from Word visual document order.','Native legacy DOC table grid reconstruction from paragraph formatting is pending; raw cell markers are preliminary.','Raster graphics may be photos or tables and remain unclassified.']}
    doc=enhance(doc,raw)
    doc['summary']['elapsed_seconds']=round(time.monotonic()-start,2)
    return doc

def safe_csv(value):
    val='' if value is None else str(value)
    return "'"+val if val.lstrip().startswith(('=','+','-','@','\t','\r')) else val

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input',type=Path,help='Word file or folder containing Word reports')
    ap.add_argument('--out',type=Path,default=Path('table-verification-output'))
    ap.add_argument('--page-map',type=Path,default=None,help='Optional manually verified Word page map CSV, generated from a prior run; requires document hash and evidence.')
    args=ap.parse_args()
    if not args.input.exists():ap.error('Input does not exist')
    source=[p for p in sorted(args.input.iterdir()) if p.is_file() and p.suffix.lower() in ('.doc','.docx') and not p.name.startswith('~$')] if args.input.is_dir() else [args.input]
    if not source:ap.error('No .doc or .docx reports found')
    args.out.mkdir(parents=True,exist_ok=True)
    failed=0
    for path in source:
        try:
            print('Extracting:',path.name,flush=True)
            result=extract(path)
            if args.page_map is not None:
                if not args.page_map.is_file():
                    raise ValueError('Page map does not exist: '+str(args.page_map))
                read_page_map(args.page_map,result)
            dest=args.out/(path.name+'.tables.json');dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            ind=args.out/(path.name+'.index.csv')
            with ind.open('w',newline='',encoding='utf-8-sig') as fh:
                writer=csv.writer(fh);writer.writerow(['extraction_id','type','table_title','scenario','row_count_hint','column_count_hint','resolved_sparse_rows','unresolved_rows','alignment_status','physical_page','printed_page','page_status','word_find_hint','word_find_status','source_stream','source_offset','status'])
                for n in result['tables']:
                    loc=n.get('source_location',{});grid=n.get('reconstructed_grid') or {};tid=n.get('table_identity') or {}
                    writer.writerow([safe_csv(x) for x in (n['extraction_id'],n['type'],tid.get('title'),tid.get('scenario'),grid.get('row_count_hint'),grid.get('column_count_hint'),grid.get('resolved_sparse_rows'),grid.get('unresolved_rows'),grid.get('status'),loc.get('physical_page'),loc.get('printed_page'),loc.get('page_number_status'),loc.get('word_find_hint'),loc.get('word_find_status'),loc.get('source_stream'),loc.get('stream_byte_offset',loc.get('document_character_offset')),n['status'])])
            unresolved_path=args.out/(path.name+'.unresolved.csv')
            with unresolved_path.open('w',newline='',encoding='utf-8-sig') as fh:
                writer=csv.writer(fh);writer.writerow(['extraction_id','type','classification','reason','source_stream','source_offset'])
                for n in result['unresolved_items']:
                    loc=n.get('source_location',{})
                    writer.writerow([safe_csv(x) for x in (n['extraction_id'],n['type'],n['classification'],n.get('reason'),loc.get('source_stream'),loc.get('stream_byte_offset') or loc.get('document_character_offset'))])
            page_template=args.out/(path.name+'.page-map-template.csv')
            with page_template.open('w',newline='',encoding='utf-8-sig') as fh:
                writer=csv.DictWriter(fh,fieldnames=PAGE_COLUMNS);writer.writeheader()
                for r in page_map_rows(result):writer.writerow({k:safe_csv(v) for k,v in r.items()})
            alignment_csv=args.out/(path.name+'.alignment-review.csv')
            with alignment_csv.open('w',newline='',encoding='utf-8-sig') as fh:
                writer=csv.writer(fh);writer.writerow(['extraction_id','table_title','vector_row_index','status','raw_fragments','proposed_columns'])
                for it in result['tables']:
                    grid=it.get('reconstructed_grid') or {}
                    for row in grid.get('rows',[]):
                        if not isinstance(row,dict) or row.get('status')=='provisional_full_width':continue
                        if 'cells' not in row:continue
                        vals=' | '.join(str(c.get('raw_display_text','')) for c in row['cells'])
                        cols=' | '.join(str(c.get('column_index') or '?') for c in row['cells'])
                        writer.writerow([safe_csv(v) for v in (it['extraction_id'],it.get('table_identity',{}).get('title'),row.get('row_index'),row.get('status'),vals,cols)])
            print(json.dumps(result['summary']),flush=True)
            print('Saved:',dest,ind,unresolved_path,page_template,alignment_csv,flush=True)
        except Exception as ex:
            failed+=1;print(f'FAILED {path.name}: {type(ex).__name__}: {ex}',file=sys.stderr,flush=True)
    return int(bool(failed))

if __name__=='__main__':sys.exit(main())
