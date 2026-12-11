"""Milestone 2: independent Word-to-Excel table identity proposals (NO comparisons).

Rule: title + structure + scenario/period are assessed BEFORE ever looking at
Excel numeric values. All statuses describe source identification only. No PASS.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from pathlib import Path
import csv, hashlib, json, re
from typing import Any
from excel_inventory_m2 import XLIndex, XLSheet, XLCell, canon, parse_range, a1_range

GENERIC_TITLES={'subject','summary','table','value','total','average','comparable 1',
                'comparable 2','comparable 3','comparable 4','comparable 5','comparable 6','parking'}
GENERIC_LABELS={'total','no','type','value','size','comp','average','year','unit','number',
                'current','subject','units','name','value per unit','per unit'}
QUALIFIERS=[('quoted_rental_rates',r'\bquoted\s+rental\s+rates\b'),
            ('market_rental_rates',r'\bmarket\s+rental\s+rates\b'),
            ('unit_summary',r'\bunit\s+summary\b'),
            ('gross_potential_rent',r'\bgross\s+potential\s+rent\b'),
            ('historical_proforma',r'\bhistorical\s+(?:and\s+)?pro\s+forma\b'),
            ('as_complete',r'\bas\s+complete\b'),
            ('as_is',r'\bas\s+is\b'),
            ('as_stabilized',r'\bas\s+stabili[sz]ed\b'),
            ('as_renovated',r'\bas\s+renovated\b'),
            ('budget',r'\bbudget\b'),
            ('projection',r'\bprojection\b')]
SCENARIO_KEYS={'as_complete','as_is','as_stabilized','as_renovated'}
RENT_KEYS={'quoted_rental_rates','market_rental_rates','unit_summary','gross_potential_rent'}


def qualifiers(text:str)->set[str]:
    c=canon(text)
    return {key for key,pat in QUALIFIERS if re.search(pat,c)}

def year_period(text:str)->set[str]:
    c=canon(text)
    patterns=(r'\bttm\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}\b',
              r'\bt12\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}\b')
    periods=set()
    for pat in patterns:
        periods.update(re.findall(pat,c))
    return periods


def _rows(occ:dict)->list[list[dict]]:
    grid=occ.get('reconstructed_grid') or {};rr=grid.get('rows') or []
    out=[]
    for row in rr:
        if isinstance(row,dict):out.append(row.get('cells',[]))
        elif isinstance(row,list):out.append(row)
    return out

def _text(c:dict)->str:
    return str(c.get('raw_display_text') or c.get('raw_text') or '')


def word_structure(occ:dict)->dict:
    rr=_rows(occ);title=(occ.get('table_identity') or {}).get('title') or ''
    # Labels come from row/column structure only, not numerical values. Preserve order.
    labels=[]
    for row in rr[:min(14,len(rr))]:
        for c in row[:min(9,len(row))]:
            txt=_text(c).strip()
            if not 2<=len(txt)<=65:continue
            if not re.search('[A-Za-z]',txt):continue
            val=canon(txt)
            if not val or val in labels or val==canon(title):continue
            if len(val.split())>9:continue
            labels.append(val)
    # First 4 rows may contain scenario/period headers; do not use body numbers.
    heading_text=' '.join(_text(c) for row in rr[:4] for c in row)
    scen=(occ.get('table_identity') or {}).get('scenario')
    seen=qualifiers(title+' '+heading_text)
    if scen in SCENARIO_KEYS:seen.add(scen)
    return {'title':title,'title_norm':canon(title),'labels':labels[:32],
            'scenarios':sorted(seen & SCENARIO_KEYS),
            'qualifiers':sorted(seen & RENT_KEYS),
            'periods':sorted(year_period(heading_text+' '+title)),
            'word_rows':len(rr),'word_columns':(occ.get('reconstructed_grid') or {}).get('column_count_hint'),
            'word_grid_status':(occ.get('reconstructed_grid') or {}).get('status'),
            'fragment_hash':occ.get('sha256') or ''}


def _local_evidence(sheet:XLSheet,cell:XLCell,word:dict)->dict:
    max_r=cell.row+min(85,max(17,word['word_rows']+9))
    width=min(60,max(16,(word.get('word_columns') or 5)*4+5))
    nearby=[x for x in sheet.label_cells if cell.row<=x.row<=max_r and cell.col<=x.col<=cell.col+width]
    # Restrict header signatures to nearby table, but allow labels to appear lower down.
    texts={canon(x.value) for x in nearby if canon(x.value)}
    signatures=word['labels']
    found=[x for x in signatures if x in texts]
    distinctive=[x for x in found if x not in GENERIC_LABELS]
    q=qualifiers(' '.join(x.value for x in nearby if x.row<=cell.row+4))
    periods=year_period(' '.join(x.value for x in nearby if x.row<=cell.row+5))
    return {'header_label_matches':found[:20], 'distinctive_header_matches':distinctive[:20],
            'header_label_match_count':len(found), 'header_label_total':len(signatures),
            'nearby_qualifiers':sorted(q),'nearby_periods':sorted(periods),
            'search_window':sheet.window(cell,min(85,max(17,word['word_rows']+9)),width),
            'search_window_status':'heuristic_search_window_NOT_exact_table_range'}


def _block_reason(word:dict, near:dict, sheet_name:str, anchor_title:str)->str|None:
    # Compare explicit mutually exclusive scenarios and rent-rate table types.
    word_s=set(word['scenarios']);excel_s=set(qualifiers(anchor_title+' '+sheet_name) & SCENARIO_KEYS)
    if word_s and excel_s and word_s.isdisjoint(excel_s):return 'explicit_scenario_conflict'
    word_r=set(word['qualifiers']);excel_r=set(qualifiers(anchor_title) & RENT_KEYS)
    if word_r and excel_r and word_r.isdisjoint(excel_r):return 'different_table_purpose'
    wp=set(word['periods']);ep=set(near['nearby_periods'])
    if wp and ep and wp.isdisjoint(ep):return 'explicit_period_conflict'
    return None


def _match_title(word_title:str,excel_value:str)->str|None:
    w=canon(word_title);e=canon(excel_value)
    if not w or len(w)<7 or len(w)>110:return None
    if w==e:return 'exact_title'
    # No fuzzy matching for generic or incomplete titles. Could alias explicitly later.
    if len(w)>18 and len(e)>15 and (e.startswith(w+' ') or w.startswith(e+' ')) and len(set(w.split()) & set(e.split()))>=3:
        return 'extended_title'
    return None


def _candidate(occ:dict,word:dict,sheet:XLSheet,c:XLCell,match_type:str)->dict|None:
    near=_local_evidence(sheet,c,word)
    block=_block_reason(word,near,sheet.name,c.value)
    if block:return None
    label_hits=near['header_label_match_count']; distinct=len(near['distinctive_header_matches'])
    exact=match_type=='exact_title'
    # Title alone is *never* automatically sufficient for strong source identity.
    strength='strong' if (exact and (label_hits>=3 or distinct>=2) or match_type=='extended_title' and label_hits>=6 and distinct>=4) and word['title_norm'] not in GENERIC_TITLES else 'tentative'
    score=(80 if exact else 55)+min(22,label_hits*3)+min(15,distinct*2)
    if sheet.state!='visible':score-=15
    return {'sheet':sheet.name,'anchor_cell':c.address,'anchor_label':c.value,
            'match_evidence':match_type,'evidence_strength':strength,'title_cell_unique':None,
            'sheet_state':sheet.state,'score':score,**near}


class _TitleCache:
    """Index workbook labels/names once; never include numeric values in lookup."""
    def __init__(self,xl:XLIndex):
        self.labels=[]
        self.exact=defaultdict(list)
        for sheet in xl.sheets:
            for cell in sheet.label_cells:
                key=canon(cell.value)
                if key:
                    tup=(sheet,cell,key)
                    self.labels.append(tup)
                    self.exact[key].append((sheet,cell))
        self.names_by_token=defaultdict(list)
        self.names_tokens={}
        for name in xl.names:
            tokens=set(canon(name.name).split())
            self.names_tokens[id(name)]=tokens
            for tok in tokens:
                if len(tok)>=3:self.names_by_token[tok].append(name)


def _name_suggestions(word:dict,cache:_TitleCache)->list[dict]:
    # Named ranges are useful provenance but name similarity alone is NOT identity.
    title=word['title_norm']
    if len(title)<7:return []
    toks=set(title.split())-{'the','and','as','of','for','to'}
    if len(toks)<2:return []
    seen=[]
    # Intersect the rarest token posting lists instead of scanning 7,000+ names.
    candidates=[cache.names_by_token[t] for t in toks if t in cache.names_by_token and len(t)>=3]
    candidates=min(candidates,key=len) if candidates else []
    for n in candidates:
        common=toks & cache.names_tokens[id(n)]
        if len(common)>=2 and len(common)>=max(2,int(len(toks)*0.6)):
            seen.append({'name':n.name,'sheet':n.sheet,'range':n.address,'label_overlap':sorted(common)})
            if len(seen)>=15:break
    return seen


def _proposals(occ:dict,xl:XLIndex,cache:_TitleCache)->dict:
    word=word_structure(occ);candidates=[]
    title=word['title_norm']
    matches=[(sheet,c,'exact_title') for sheet,c in cache.exact.get(title,[]) if len(title)>=7 and len(title)<=110]
    if len(title)>18:
        # Extended title only: title expansion by header tokens, not by values.
        for sheet,c,key in cache.labels:
            if key==title or len(key)<15:continue
            if key.startswith(title+' ') or title.startswith(key+' '):
                if len(set(title.split()) & set(key.split()))>=3:
                    matches.append((sheet,c,'extended_title'))
    for sheet,c,match_type in matches:
        p=_candidate(occ,word,sheet,c,match_type)
        if p is not None:candidates.append(p)
    candidates.sort(key=lambda c:(-c['score'],c['sheet'],c['anchor_cell']))
    # exact cell title uniqueness is workbook-wide, not just on the selected sheet
    exact_total=sum(x['match_evidence']=='exact_title' for x in candidates)
    for x in candidates:x['title_cell_unique']=bool(x['match_evidence']=='exact_title' and exact_total==1)
    strong=[c for c in candidates if c['evidence_strength']=='strong' and c['sheet_state']=='visible']
    if len(strong)==1 and (strong[0]['title_cell_unique'] or
            not any(c is not strong[0] and c['score']>strong[0]['score']-22 for c in candidates)):
        status='strong_identity_candidate';selected=strong[0]
        reason='Best title/structural-header evidence is unique or clearly separated from alternatives; still needs source confirmation before comparing cells.'
    elif len(strong)>1 or (len(candidates)>1 and candidates[0]['score']-candidates[1]['score']<12):
        status='ambiguous_candidates';selected=None
        reason='More than one plausible table; no numbers-based tie-breaking.'
    elif candidates:
        status='tentative_candidate';selected=candidates[0] if len(candidates)==1 else None
        reason='Insufficient independent title/header identity evidence; verify worksheet and range manually.'
    else:
        status='unmatched';selected=None
        reason='No reliable Excel title anchor; source is unverified, not silently skipped.'
    return {'extraction_id':occ['extraction_id'],'word_type':occ.get('type'),
            'word_title':word['title'],'word_identity':word,
            'word_source_location':occ.get('source_location'),
            'match_status':status,'selected_source':selected,'candidate_sources':candidates[:12],
            'source_identity_confirmed':False,'word_page_confirmed':bool((occ.get('source_location') or {}).get('physical_page')),
            'word_grid_certified':False,'excel_range_certified':False,
            'name_hints':_name_suggestions(word,cache)[:6],'reason':reason,
            'comparison_performed':False,'discrepancies':None}

MAP_COLUMNS=['word_sha256','excel_sha256','extraction_id','word_title','excel_sheet','excel_range','evidence_note','reviewer_confirmed']

def review_template_rows(word_doc:dict,xl:XLIndex,results:list[dict])->list[dict]:
    rows=[]
    for p in results:
        s=p.get('selected_source') or (p['candidate_sources'][0] if len(p['candidate_sources'])==1 else {})
        rows.append({'word_sha256':word_doc['document']['sha256'],
                     'excel_sha256':xl.sha256,'extraction_id':p['extraction_id'],
                     'word_title':p['word_title'],'excel_sheet':s.get('sheet',''),
                     'excel_range':'', # NEVER prefill with heuristic search window
                     'evidence_note':'','reviewer_confirmed':''})
    return rows


def apply_manual_map(path:Path,word_doc:dict,xl:XLIndex,results:list[dict])->dict:
    if not Path(path).is_file():raise ValueError('Manual map not found: '+str(path))
    lookup={r['extraction_id']:r for r in results};seen=set();changed=0
    with Path(path).open('r',encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(MAP_COLUMNS).issubset(reader.fieldnames or []):raise ValueError('Manual map missing columns')
        for n,row in enumerate(reader,2):
            if (row.get('reviewer_confirmed') or '').strip().casefold() not in ('yes','true','confirmed'):
                continue
            eid=(row.get('extraction_id') or '').strip()
            if eid in seen or eid not in lookup:raise ValueError(f'Invalid/duplicate extraction_id at map row {n}')
            seen.add(eid)
            if row['word_sha256']!=word_doc['document']['sha256'] or row['excel_sha256']!=xl.sha256:
                raise ValueError(f'Word/Excel SHA256 mismatch at map row {n}; stale review cannot be reused')
            if row['word_title']!=lookup[eid]['word_title']:
                raise ValueError(f'Word table identity changed at map row {n}')
            sheet=xl.sheet_by_name(row['excel_sheet'])
            if sheet is None:raise ValueError(f'Unknown worksheet in map row {n}')
            r1,c1,r2,c2=parse_range(row['excel_range'])
            if r2-r1+1>10000 or c2-c1+1>250:
                raise ValueError(f'Mapped table too large at map row {n}')
            note=(row.get('evidence_note') or '').strip()
            if len(note)<18:raise ValueError(f'Insufficient reviewer evidence at map row {n}')
            # Confirm the mapped range actually contains some spreadsheet data, not a fake blank area.
            if not any(r1<=r<=r2 and c1<=c<=c2 for (r,c) in sheet.cells):
                raise ValueError(f'No spreadsheet data in confirmed range at map row {n}')
            lookup[eid]['selected_source']={'sheet':sheet.name,
                'excel_range':a1_range(r1,c1,r2,c2),
                'range_status':'human_confirmed_table_range',
                'identity_evidence':'reviewer_confirmation',
                'evidence_note':note}
            lookup[eid]['match_status']='reviewer_confirmed_source'
            lookup[eid]['source_identity_confirmed']=True
            lookup[eid]['excel_range_certified']=True
            lookup[eid]['reason']='Reviewer confirmed source on exact, SHA256-bound Word and Excel files. Not a cell-by-cell comparison.'
            changed+=1
    return {'reviewer_confirmed_source_count':changed}


def build(word_doc:dict,xl:XLIndex,manual:Path|None=None)->dict:
    if 'tables' not in word_doc or not str(word_doc.get('schema','')).startswith('keystone-table-extraction-m1.'):
        raise ValueError('Requires Milestone 1.1/1.2 extraction JSON containing data tables')
    cache=_TitleCache(xl)
    results=[_proposals(it,xl,cache) for it in word_doc.get('tables',[])]
    manual_summary=apply_manual_map(manual,word_doc,xl,results) if manual else {'reviewer_confirmed_source_count':0}
    statuses=dict(Counter(x['match_status'] for x in results))
    return {'schema':'keystone-table-matching-m2-v1',
            'word_document':word_doc['document'],
            'excel_workbook':{'filename':xl.filename,'sha256':xl.sha256,**xl.metadata,'warnings':xl.warnings},
            'summary':{'word_table_candidates':len(results),'match_statuses':statuses,
                       'word_unresolved_objects':len(word_doc.get('unresolved_items',[])),
                       'word_excluded_layout_candidates':len(word_doc.get('excluded_layout_candidates',[])),
                       'word_page_verified_tables':word_doc.get('summary',{}).get('page_verified_tables',0),
                       'source_verified_tables':manual_summary['reviewer_confirmed_source_count'],
                       'cell_comparisons':0,'discrepancies':None,'passed_tables':None},
            'matches':results,
            'unresolved_word_objects':word_doc.get('unresolved_items',[]),
            'excluded_word_layout_candidates':word_doc.get('excluded_layout_candidates',[]),
            'warnings':['Milestone 2 identifies table sources only. No cell comparison or PASS state.',
                        'Source titles and header labels are independent evidence; numerical agreement NEVER used for matching.',
                        'The selected Excel anchor/search window is NOT necessarily an exact source table range.',
                        'Automatic candidates are NOT certified. Use reviewer-confirmed SHA256-bound mapping for trusted ranges.',
                        'Word physical pages remain unknown unless independently confirmed in Milestone 1.2.',
                        'Unresolved raster/vector objects and complex Word row alignments remain unverified.']}
