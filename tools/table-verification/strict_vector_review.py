"""Independent, deterministic full-row comparison for clean embedded Word tables.

Uses only exact table titles, equivalent column headings and UNIQUE TEXT row
identifiers. Never selects a source by comparing count/rent/price numbers.
This handles many pasted Excel-as-EMF tables that M3.1 marked ambiguous.
Cannot certify raster images, invisible/clipped data, exact Word pages, or
complex multi-level headers. Never emits a full-table PASS.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from excel_inventory_m2 import canon, point, cellref
from table_verify_m3 import _compare_values, _numeric
from table_matcher_m2 import qualifiers, SCENARIO_KEYS, year_period

MAX_TABLE_COLS=16
MAX_ROWS=160


def _header(t):
    text=canon(t)
    return {'no of':'no','no':'no','number':'no','rent per mo':'rent mo','rent month':'rent mo',
            'total avg':'total avg', 'mo':'mo', 'sf':'sf', 'per sf':'sf',
            'sf mo':'sf mo','rent sf':'rent sf'}.get(text,text)


def _key_text(value):
    s=canon(value)
    return s if any('a'<=c<='z' for c in s) and 3<=len(s)<=90 and s not in ('type','total','total avg','total average') else ''


def _candidate_headers(wordrows, sheet, anchor):
    """Word fragment positions & Excel headers must agree column-for-column."""
    r,c=point(anchor)
    possibilities=[]
    for wr_i,row in enumerate(wordrows[:8]):
        if not 3<=len(row)<=MAX_TABLE_COLS:continue
        word=[_header(f.get('text','')) for f in row]
        if not all(word):continue
        if not any('type' in v or 'unit' in v or v=='property name' for v in word[:2]):continue
        n=len(word)
        for er in range(r+1,r+7):
            for ec in range(max(1,c-1),c+4):
                excel=[]
                for col in range(ec,ec+n):
                    obj=sheet.cells.get((er,col))
                    excel.append(_header(obj.value if obj else ''))
                score=sum(bool(w and v and w==v) for w,v in zip(word,excel))
                if score>=max(3,n-1) and word[0]==excel[0]:
                    possibilities.append((score,wr_i,er,ec,n))
    possibilities.sort(reverse=True)
    if not possibilities:return None
    best=possibilities[0]
    if len(possibilities)>1 and possibilities[1][0]==best[0] and possibilities[1][2:]!=best[2:]:
        return None
    return best


def _score_source(item,sheet,source):
    rows=item.get('raw_vector_rows') or []
    if not rows or not source.get('anchor_cell'):return None
    title=(item.get('table_identity') or {}).get('title') or ''
    tr,tc=point(source['anchor_cell'])
    v=sheet.cells.get((tr,tc))
    if v is None or canon(title)!=canon(v.value):return None
    # Never mix a qualified Word table with an unqualified Excel scenario, or vice versa.
    wq=set(qualifiers(title));eq=set(qualifiers(v.value))
    if (wq&SCENARIO_KEYS)!=(eq&SCENARIO_KEYS):return None
    if year_period(title)!=year_period(v.value):return None
    header=_candidate_headers(rows,sheet,source['anchor_cell'])
    if header is None:return None
    header_score,wi,er,ec,n=header
    word_data=rows[wi+1:wi+1+MAX_ROWS]
    ids=defaultdict(list)
    for i,row in enumerate(word_data,wi+1):
        if len(row)!=n:continue
        key=_key_text(row[0]['text'])
        if key:ids[key].append(i)
    # Stop at the NEXT titled table in the same Excel column. Searching
    # farther would incorrectly mark a repeated 1BR/2BR key as ambiguous.
    next_titles=[c.row for c in sheet.label_cells if c.col==tc and c.row>tr
                 and c.row<er+MAX_ROWS and len(canon(c.value))>=8
                 and (canon(c.value)==canon(title) or 'rental rates' in canon(c.value)
                      or 'unit summary' in canon(c.value) or 'potential rent' in canon(c.value))]
    next_row=min(next_titles) if next_titles else er+MAX_ROWS+1
    excel_ids=defaultdict(list)
    for row in range(er+1,min(er+MAX_ROWS+1,next_row)):
        obj=sheet.cells.get((row,ec))
        if obj is None:continue
        key=_key_text(obj.value)
        if key:excel_ids[key].append(row)
    pairs={rows_i[0]:excel_ids[key][0] for key,rows_i in ids.items()
           if len(rows_i)==1 and len(excel_ids.get(key,[]))==1}
    if not pairs:return None
    # A table identity must have real non-numeric row evidence, not just a heading.
    return {'sheet':sheet.name,'anchor_cell':source['anchor_cell'],
            'header_score':header_score,'word_header_row':wi+1,
            'excel_header_row':er,'excel_start_col':ec,'columns':n,'pairs':pairs,
            'score':(len(pairs),header_score)}


def _stable_compare(word_value, excel_cell):
    outcome=_compare_values(word_value,excel_cell)
    if outcome['status']!='potential_difference' or not excel_cell.has_formula:
        return outcome
    # Binary floating point around a displayed half-cent boundary can turn
    # 2.425 into 2.4249999999999998. Treat only that extremely narrow machine
    # error as equality, not a genuine rounded-value difference.
    word=_numeric(word_value)
    try:val=Decimal(excel_cell.value)
    except Exception:return outcome
    if not word:return outcome
    amount=val*(100 if word[2] else 1)
    q=Decimal(1).scaleb(-word[1])
    epsilon=Decimal('0.0000000000001')*max(Decimal(1),abs(amount))
    if (amount+epsilon).quantize(q,rounding=ROUND_HALF_UP)==word[0] and abs(amount-(word[0]-q/2))<=epsilon:
        return {'status':'equal_float_boundary_tolerance','reason':'Excel cached binary floating point was within machine tolerance of the printed rounding boundary'}
    return outcome


def compare(item,xl,match):
    result={'status':'unverified','reason':'','compared_cells':0,'potential_differences':0,
            'comparisons':[],'differences':[],'source':None,'coverage':0}
    candidates=[]
    for source in [match.get('selected_source') or {}]+(match.get('candidate_sources') or []):
        key=(source.get('sheet'),source.get('anchor_cell'))
        if not all(key):continue
        if any((x['sheet'],x['anchor_cell'])==key for x in candidates):continue
        candidates.append({'sheet':key[0],'anchor_cell':key[1]})
    scored=[]
    for c in candidates:
        sheet=xl.sheet_by_name(c['sheet'])
        if sheet is None or sheet.state!='visible':continue
        plan=_score_source(item,sheet,c)
        if plan:scored.append(plan)
    if not scored:
        result['reason']='No exact-title Excel block with aligned column headings and unique textual rows'
        return result
    scored.sort(key=lambda s:s['score'],reverse=True)
    if len(scored)>1 and scored[1]['score']==scored[0]['score']:
        result['reason']='Identical strong table evidence at multiple Excel source anchors'
        return result
    p=scored[0];sheet=xl.sheet_by_name(p['sheet']);wordrows=item.get('raw_vector_rows') or []
    comparisons=[]
    for wi,er in sorted(p['pairs'].items()):
        row=wordrows[wi]
        for j,frag in enumerate(row):
            cell=sheet.cells.get((er,p['excel_start_col']+j))
            if cell is None or not str(cell.value).strip():continue
            outcome=_stable_compare(frag['text'],cell)
            comparisons.append({'word_row':wi+1,'word_column':j+1,
                'word_value':frag['text'],'excel_sheet':sheet.name,'excel_cell':cell.address,
                'excel_cached_value':cell.value,'excel_has_formula':cell.has_formula,
                'status':outcome['status'],'reason':outcome.get('reason',''),
                'word_page':None,'method':'exact_header+unique_text_row+Excel_display_precision'})
    differences=[c for c in comparisons if c['status']=='potential_difference']
    checked=sum(c['status']!='unverified' for c in comparisons)
    return {'status':'candidate_differences' if differences else 'compared_subset_no_differences_UNVERIFIED',
            'reason':'Exact table title, full-width matching header, uniquely paired text identifiers; still provisional Word graphics.',
            'compared_cells':checked,'potential_differences':len(differences),
            'comparisons':comparisons,'differences':differences,
            'source':{'sheet':p['sheet'],'anchor_cell':p['anchor_cell'],
                       'excel_header_row':p['excel_header_row']},
            'coverage':round(len(p['pairs'])/max(1,len(wordrows)-p['word_header_row']),3)}
