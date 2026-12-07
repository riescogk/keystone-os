"""Conservative Milestone 1.1: table structure, identity and location evidence.

No Excel comparison, no Word rendering, no claims of exact pagination.
All reconstructed grids remain provisional until checked against source visuals.
"""
from __future__ import annotations
import collections
import re
import statistics
import unicodedata
from typing import Any


def canonical(s: str) -> str:
    s = unicodedata.normalize('NFKC', str(s or '')).casefold()
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', s)).strip()


def is_numeric(value: str) -> bool:
    text = str(value or '').strip().replace(',', '').replace('$', '').replace('%', '')
    text = text.replace('−', '-').replace('–', '-').replace('(', '-').replace(')', '')
    return bool(re.fullmatch(r'[+-]?\d+(?:\.\d+)?', text))


def extraction_identity(title: str, headers: list[str]) -> dict:
    basis = canonical(' '.join((title or '', ' '.join(headers[:12]))))
    # Preserve scenario and period as separate fields; these can prevent false
    # Excel table matches even if all visible numeric values are identical.
    scenario = None
    for name, pat in [('as_complete', r'\bas complete\b'),
                      ('as_renovated', r'\bas renovated\b'),
                      ('as_is', r'\bas is\b'),
                      ('as_stabilized', r'\bas stabilized\b')]:
        if re.search(pat, basis):
            scenario = name
            break
    period = sorted(set(re.findall(r'\b(?:20\d{2}|19\d{2})\b', basis)))
    return {'title':title, 'scenario':scenario, 'period_tokens':period,
            'header_signature':list(headers[:20]),
            'note':'Identity evidence only; matching to an Excel source has not occurred.'}


def native_grid_from_markers(raw: str, first_marker: int, count: int):
    """Recover a provisional legacy DOC grid from consecutive cell markers.

    A doubled 0x07 usually separates table rows; actual Word paragraph TAPX
    properties are needed to certify merged cells and row edges.
    """
    from_text_start = max(0, raw.rfind('\r', max(0, first_marker - 400), first_marker) + 1,
                          raw.rfind('\x0c', max(0, first_marker - 400), first_marker) + 1)
    end = first_marker
    for _ in range(count):
        found = raw.find('\x07', end)
        if found == -1:
            break
        end = found + 1
    # first_marker counts as one, so the loop includes count markers in total.
    raw_block = raw[from_text_start:end]
    # Split at repeated row terminator. Empty tail rows are not records.
    rows = []
    for row_text in re.split(r'\x07{2,}', raw_block):
        cells=[]
        for c in row_text.strip('\r\x0c\x07').split('\x07'):
            from extract_word_tables import clean_field_text
            val = clean_field_text(c).replace('\x0b', '\n').strip('\x00\x07\r\t \n')
            # Word drawing placeholders are not table values.
            cells.append(val.replace('\x01', '').strip()[:3000])
        if any(cells):
            rows.append(cells)
    if not rows:
        return [], 'no_rows'
    widths=[len(r) for r in rows]
    # Trim only redundant right-side empty cells from rows, retaining internal gaps.
    for r in rows:
        while r and not r[-1]:r.pop()
    if not rows: return [], 'no_rows'
    widths=[len(r) for r in rows]
    dominant = collections.Counter(widths).most_common(1)[0][0]
    consistency = sum(w == dominant for w in widths)/len(widths)
    status = 'provisional' if consistency >= 0.65 else 'ambiguous'
    return rows,status


def native_enhance(item: dict, raw: str):
    pos = item['source_location'].get('document_character_offset')
    count = item.get('raw_cell_markers',0)
    if not isinstance(pos,int) or count<=0:return
    rows,mode=native_grid_from_markers(raw,pos,count)
    title = item.get('context_hint','').strip()[-130:]
    # Raw native material may be narrative layout, not an Excel-sourced table.
    numeric=sum(is_numeric(c) for row in rows for c in row)
    longest=max((len(c) for row in rows for c in row),default=0)
    dense=sum(len(r)>=2 for r in rows)
    if len(rows)>=2 and numeric>=3 and dense>=2 and longest<500:
        category='data_table_candidate'
    elif numeric==0 or longest>850 or (dense<=1 and len(rows)<3):
        category='layout_or_narrative_candidate'
    else:
        category='needs_review'
    item['table_classification']=category
    item['reconstructed_grid']={
        'status':mode,'rows':[
            [{'row_index':i,'column_index':j,'raw_display_text':value}
             for j,value in enumerate(row,1)] for i,row in enumerate(rows,1)],
        'row_count_hint':len(rows),
        'column_count_hint':max(map(len,rows),default=0),
        'boundary_confidence':'provisional_only',
        'warning':'DOC native grid inferred from cell separators. Merged cells and true row/column boundaries are not certified.'}
    item['table_identity']=extraction_identity(title,rows[0] if rows else [])
    item['source_location']['hard_breaks_before_offset']=raw.count('\x0c',0,pos)
    item['source_location']['hard_breaks_meaning']='Number of explicit page-break characters preceding this character offset; NOT a physical page number.'
    item['source_location']['page_number_status']='unknown_without_word_layout'


def vector_grid(item: dict):
    """Conservative M1.2 alignment; retained compatibility for earlier callers."""
    from alignment_m12 import vector_grid as align
    return align(item)


def title_from_graphic(item: dict) -> str:
    title=item.get('title_hint')
    if title:return title.strip()
    rows=item.get('raw_vector_rows',[])
    if not rows:return ''
    # Only use an informative first row label, never invent a name.
    first=' '.join(f.get('text','').strip() for f in rows[0])
    if 5<=len(first)<=120 and not is_numeric(first): return first
    return ''


def find_text_anchor(raw: str, title: str) -> dict:
    if not raw or not title or len(title.strip())<10:
        return {'status':'unavailable'}
    # Do not use loose/multi-token fuzzy matching: repeated values and near
    # identical titles make source attribution unsafe.
    lowered=raw.casefold();needle=title.casefold()
    locations=[m.start() for m in re.finditer(re.escape(needle),lowered)]
    if len(locations)!=1:
        return {'status':'ambiguous' if locations else 'not_present_in_doc_text',
                'candidate_count':len(locations)}
    index=locations[0]
    return {'status':'unique_textual_title_candidate_not_graphic_anchor',
            'matching_document_character_offset':index,
            'hard_breaks_before_text':raw.count('\x0c',0,index),
            'warning':'Exact title occurs once in Word body text, but this does NOT prove the graphic is anchored at that position or establish its page.'}


def vector_enhance(item:dict,raw:str):
    grid=vector_grid(item)
    item['reconstructed_grid']=grid
    title=title_from_graphic(item)
    row0=item.get('raw_vector_rows',[[]])[0]
    headers=[f['text'] for f in row0]
    item['table_identity']=extraction_identity(title,headers)
    if not item.get('title_hint') and title:
        item['derived_title_hint']=title
    if grid is None:
        category='needs_review'
    else:
        n_numeric=sum(is_numeric(f['text']) for row in item.get('raw_vector_rows',[]) for f in row)
        if len(item.get('raw_vector_rows',[]))>=3 and n_numeric>=2 and grid.get('column_count_hint',0)>=2:
            category='data_table_candidate'
        elif n_numeric==0 and len(item.get('raw_vector_rows',[]))<=2:
            category='layout_or_narrative_candidate'
        else:category='needs_review'
    item['table_classification']=category
    item['source_location']['text_anchor_evidence']=find_text_anchor(raw,title)
    item['source_location']['page_number_status']='unknown_without_word_layout'


def enhance(doc:dict,raw:str='') -> dict:
    """Enhance original extraction without overwriting raw evidence."""
    groups=collections.Counter()
    tables=[];unresolved=[];excluded=[]
    for item in doc.get('occurrences',[]):
        typ=item.get('type')
        if typ=='native_doc_candidate':native_enhance(item,raw)
        elif typ=='vector':vector_enhance(item,raw)
        elif typ=='native_docx':
            # .docx already has structured native cells. Preserve them as such;
            # no Word page assertion or Excel verification.
            rr=item.get('raw_rows',[])
            nums=sum(is_numeric(c.get('raw_text','')) for r in rr for c in r)
            item['table_classification']='data_table_candidate' if nums>=2 else 'needs_review'
            item['reconstructed_grid']={'status':'xml_native_grid','rows':rr,
                'row_count_hint':len(rr),'column_count_hint':max((len(r) for r in rr),default=0),
                'warning':'XML grid extracted, but Word page location and table purpose are not certified.'}
            item['table_identity']=extraction_identity(item.get('caption_hint') or item.get('context_hint') or '',
                [c['raw_text'] for c in rr[0]] if rr else [])
        else:
            item['table_classification']='unclassified_graphic'
        groups[item['table_classification']]+=1
        if item['table_classification']=='data_table_candidate':tables.append(item)
        elif item['table_classification']=='needs_review':unresolved.append(item)
        elif item['table_classification']=='unclassified_graphic':unresolved.append(item)
        else:excluded.append(item)
    doc['schema']='keystone-table-extraction-m1.2-direct-v1'
    doc['tables']=tables
    doc['unresolved_items']=[{'extraction_id':t['extraction_id'],'type':t['type'],
                              'classification':t['table_classification'],
                              'reason':t.get('reason'),
                              'source_location':t.get('source_location')}
                             for t in unresolved]
    doc['excluded_layout_candidates']=[{'extraction_id':t['extraction_id'], 'type':t['type']}
                                       for t in excluded]
    doc['summary']['table_classifications']=dict(groups)
    doc['summary']['data_table_candidates']=len(tables)
    doc['summary']['unresolved_items']=len(unresolved)
    doc['summary']['excluded_layout_candidates']=len(excluded)
    doc['summary']['page_verified_tables']=0
    doc['summary']['source_verified_tables']=0
    doc['summary']['aligned_sparse_rows']=sum((t.get('reconstructed_grid') or {}).get('resolved_sparse_rows',0) for t in tables)
    doc['summary']['unresolved_vector_rows']=sum((t.get('reconstructed_grid') or {}).get('unresolved_rows',0) for t in tables if t.get('type')=='vector')
    doc['warnings'].append('M1.2 coordinate-aligned tables remain PROVISIONAL; no cell is verified against Excel.')
    doc['warnings'].append('No accurate physical Word page numbers are available from standalone legacy DOC binary parsing without a layout engine or a verified paginated source.')
    from word_locations import add_word_find_evidence
    add_word_find_evidence(doc,raw)
    return doc
