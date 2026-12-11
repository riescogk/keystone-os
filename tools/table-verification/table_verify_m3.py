"""Milestone 3: conservative candidate cell checks after independently identifying tables.

No Word or Excel files are modified. The legacy Word grids and Excel formula caches
are NOT certified visual truth. Potential discrepancies may be reported; no global PASS.

Safety gates:
* Match table identity in M2 before examining numeric cell values.
* Reject conflicting/unknown explicit scenarios or periods.
* Derive narrow Excel header spans, never use M2's overlapping search windows.
* Align data rows on unique identifiers, not financial values or row number alone.
* Compare only clearly assigned Word cells with available Excel cached values.
* Retain each repeated Word table occurrence separately.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from itertools import combinations
import re

from excel_inventory_m2 import XLIndex, XLSheet, XLCell, canon, point, cellref, a1_range, parse_range
from table_matcher_m2 import year_period, qualifiers, SCENARIO_KEYS

MONEY_NUMBER = re.compile(r'^\s*(\()?\s*([+\-−–])?\s*\$?\s*([0-9][0-9,]*)(?:\.([0-9]+))?\s*(%)?\s*(\))?\s*$')
DASHES={'—','–','-','−','n/a','na','not applicable',''}
HEADER_ALIASES={
    'no':'no','number':'no','size sf':'size sf','size sf mo':'size sf mo',
    'rent mo':'rent mo','rent month':'rent mo','mo':'mo',
    'sf':'sf','rent sf':'rent sf','per sf':'rent sf',
    'expense comps':'comps','comps':'comps',
}
MAX_COMPARISON_CELLS=9000


def word_rows(occ:dict)->list[dict]:
    grid=occ.get('reconstructed_grid') or {}
    rows=[]
    for i,raw in enumerate(grid.get('rows') or [],1):
        if isinstance(raw,dict):
            cells=raw.get('cells') or []
            status=raw.get('status','unverified')
            logical_index=raw.get('row_index',i)
        elif isinstance(raw,list):
            cells=raw;status=('xml_native_grid' if grid.get('status')=='xml_native_grid' else 'provisional_native')
            logical_index=i
        else:continue
        bycol={}; duplicate=False
        for c in cells:
            col=c.get('column_index')
            if not isinstance(col,int) or col<1 or col>100:continue
            if col in bycol:duplicate=True
            bycol[col]=str(c.get('raw_display_text') or c.get('raw_text') or '').strip()
        rows.append({'index':logical_index,'status':status,'bycol':bycol,
                     'complete':not duplicate and bool(bycol)})
    return rows


def _numeric(s:str):
    """Returns (Decimal raw as printed, decimals, percent), or None."""
    s=str(s or '').strip()
    match=MONEY_NUMBER.fullmatch(s)
    if not match or bool(match.group(1))!=bool(match.group(6)):
        return None
    integer=match.group(3).replace(',','')
    frac=match.group(4) or ''
    try:v=Decimal(integer+('.'+frac if match.group(4) is not None else ''))
    except InvalidOperation:return None
    if match.group(2) or match.group(1):v=-v
    return v,len(frac),bool(match.group(5))


def _norm_key(s:str)->str:
    num=_numeric(s)
    if num and not num[2]:return 'n:'+str(num[0].normalize())
    return 't:'+canon(s)


def _header_norm(s:str)->str:
    text=canon(s)
    return HEADER_ALIASES.get(text,text)


def _header_equal(a:str,b:str)->bool:
    x=_header_norm(a); y=_header_norm(b)
    return bool(x and y and x==y)


def _window_cells(sheet:XLSheet,r1:int,c1:int,r2:int,c2:int):
    # Read only a bounded neighborhood, respecting optional manual source range.
    return [x for (r,c),x in sheet.cells.items() if r1<=r<=r2 and c1<=c<=c2]


def period_validation(word_match:dict,sheet:XLSheet,anchor:XLCell,manual_bounds:tuple|None)->dict:
    wanted=set(word_match.get('word_identity',{}).get('periods') or [])
    if not wanted:return {'status':'not_explicit_in_word_identity','word_periods':[], 'excel_periods':[],'blocking':False}
    # Formula-derived period headings may be cached strings, so inspect ALL cells,
    # not only nonformula label_cells. Such evidence remains cache-dependent.
    if manual_bounds: r1,c1,r2,c2=manual_bounds
    else: r1,c1,r2,c2=anchor.row,max(1,anchor.col-1),anchor.row+8,min(16384,anchor.col+50)
    periods=set();hit_formula=False
    for x in _window_cells(sheet,r1,c1,min(r2,r1+100),c2):
        pp=year_period(x.value)
        if pp:
            periods|=pp
            if x.has_formula:hit_formula=True
    if wanted<=periods:
        return {'status':'period_found_in_excel_cached_headers' if hit_formula else 'period_found_in_excel_headers',
                'word_periods':sorted(wanted),'excel_periods':sorted(periods),'blocking':False,
                'formula_cache_evidence':hit_formula}
    return {'status':'unconfirmed_or_conflicting_period', 'word_periods':sorted(wanted),
            'excel_periods':sorted(periods), 'blocking':True}


def scenario_validation(word_match:dict,source:dict)->dict:
    wanted=set(word_match.get('word_identity',{}).get('scenarios') or [])
    if not wanted:return {'status':'no_explicit_scenario','blocking':False}
    known=qualifiers(' '.join((str(source.get('sheet') or ''),str(source.get('anchor_label') or '')))) & SCENARIO_KEYS
    if known==wanted:return {'status':'explicit_scenario_confirmed','blocking':False}
    return {'status':'scenario_unconfirmed_or_conflicting', 'blocking':True,
            'word_scenarios':sorted(wanted),'excel_scenarios':sorted(known)}


def _word_headers(rows:list[dict],ncol:int):
    options=[]
    for row in rows[:min(9,len(rows))]:
        vals=row['bycol'];texts=[vals.get(i,'') for i in range(1,ncol+1)]
        if not row['complete'] or len(vals)<min(3,ncol):continue
        label_count=sum(bool(v) and _numeric(v) is None and len(v)<70 for v in texts)
        if label_count<min(3,ncol):continue
        options.append((row['index'],texts,label_count))
    return options


def _candidate_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None):
    """Find an explicitly mapped full-width header, never a broad value search.

    A contiguous independently matching Word/Excel header establishes column identity.
    This does NOT certify Word geometry or Excel's drawn border.
    """
    if not 2<=ncol<=32:return []
    if bounds:lo_r,lo_c,hi_r,hi_c=bounds
    else:lo_r,lo_c,hi_r,hi_c=anchor.row,max(1,anchor.col-2),anchor.row+9,min(16384,anchor.col+14+ncol)
    options=_word_headers(wr,ncol)
    found=[]
    for word_row_index,header_vals,lc in options:
        for er in range(max(anchor.row,lo_r),min(anchor.row+9,hi_r)+1):
            for ec in range(max(lo_c,anchor.col-2),min(hi_c-ncol+1,anchor.col+8)+1):
                cols=[sheet.cells.get((er,ec+i)) for i in range(ncol)]
                matches=[i for i in range(ncol) if header_vals[i] and cols[i] and _header_equal(header_vals[i],cols[i].value)]
                # Require independent first identifier and a strong complete header.
                if 0 not in matches or len(matches)<max(3,(ncol*4+4)//5):continue
                if any(i not in matches and header_vals[i] and cols[i] and str(cols[i].value).strip() for i in range(ncol)):
                    continue # nonempty conflicting header prevents structural association
                if bounds and not (lo_c<=ec and ec+ncol-1<=hi_c):continue
                score=(len(matches)/ncol, len(matches), -abs(ec-anchor.col),-abs(er-anchor.row))
                found.append({'header_row':er,'start_col':ec,'end_col':ec+ncol-1,
                              'word_header_row':word_row_index,'matched_header_columns':[i+1 for i in matches],
                              'header_cells':[cellref(er,ec+i) for i in range(ncol)],'rank':score})
    found.sort(key=lambda z:z['rank'],reverse=True)
    if not found:return []
    best=found[0]
    # Multiple equally convincing header spans at different positions are ambiguous.
    equiv=[p for p in found if p['rank'][:2]==best['rank'][:2] and
           (p['header_row'],p['start_col'])!=(best['header_row'],best['start_col'])]
    if equiv:return []
    return [best]



def _semantic_header_name(value:str)->str:
    text=canon(value)
    text=re.sub(r'^veracity\s+', '', text)
    if text=='expense comps':return 'comps'
    if text=='fy 2026':return '2026'
    return _header_norm(text)


def _expense_semantic_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    """Match one-to-one period columns by WORD labels, not by numeric values.

    Handles headers such as Word `2025` below `TTM June` mapping only to
    Excel `TTM June 2025`, and skips unrelated early years in the worksheet.
    """
    if not 4<=ncol<=14:return []
    for word_row in wr[:7]:
        vals=word_row['bycol']
        if _semantic_header_name(vals.get(1,''))!='expense item':continue
        if any(i not in vals for i in range(1,ncol+1)):continue
        group_top={}
        for previous in wr[:7]:
            if previous['index']>=word_row['index']:break
            for c,t in previous['bycol'].items():
                if c<=ncol and t.strip():group_top[c]=t.strip()
        expected={}
        for idx in range(1,ncol+1):
            txt=vals[idx]
            if idx>1 and re.fullmatch(r'20\d\d',txt) and 'ttm' in canon(group_top.get(idx,'')):
                txt=group_top[idx]+' '+txt
            expected[idx]=_semantic_header_name(txt)
        # Every position needs its own unique heading. No numeric value ties.
        for er in range(anchor.row+1,anchor.row+8):
            lo=max(1,anchor.col-1) if not bounds else bounds[1]
            hi=min(16384,anchor.col+33) if not bounds else bounds[3]
            choices={}
            for idx,txt in expected.items():
                possibilities=[col for col in range(lo,hi+1)
                    if (c:=sheet.cells.get((er,col))) is not None and
                       _semantic_header_name(c.value)==txt]
                if len(possibilities)!=1:break
                choices[idx]=possibilities[0]
            if len(choices)!=ncol:continue
            seq=[choices[k] for k in range(1,ncol+1)]
            if sorted(seq)!=seq or len(set(seq))!=ncol:continue
            if abs(seq[0]-anchor.col)>3:continue
            return [{'header_row':er,'start_col':seq[0],'end_col':seq[-1],
                    'word_header_row':word_row['index'],
                    'matched_header_columns':list(range(1,ncol+1)),
                    'header_cells':[cellref(er,choices[k]) for k in range(1,ncol+1)],
                    'mapped_excel_columns':choices,
                    'header_method':'strict_semantic_columns_with_explicit_years_and_periods'}]
    return []


def _historic_semantic_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    """Bind each two-column Total/per-Unit group to its explicit period heading.

    No cross-group numerical matching. Extra Excel years/budgets are skipped;
    all included periods must be unambiguous and their subheaders must agree.
    """
    if not 7<=ncol<=15 or ncol%2!=1:return []
    try:perrow=next(r for r in wr[:7]
        if r['status']=='provisional_sparse_alignment'
        and len(r['bycol'])>=3 and all(c%2==0 for c in r['bycol']))
    except StopIteration:return []
    metricrow=next((r for r in wr[:7] if r['index']==perrow['index']+1),None)
    if not metricrow or len(metricrow['bycol'])<ncol-2:return []
    periods=perrow['bycol']
    if len(periods)!=(ncol-1)//2:return []
    for er in range(anchor.row+1,anchor.row+7):
        choices={1:anchor.col}
        lo=max(1,anchor.col+1) if not bounds else max(bounds[1],anchor.col+1)
        hi=min(16384,anchor.col+35) if not bounds else bounds[3]
        for wc,wt in sorted(periods.items()):
            expected=_semantic_header_name(wt)
            # 'Projection' is a deliberate alias for Veracity Projection only.
            possibilities=[c for c in range(lo,hi+1)
                if (cell:=sheet.cells.get((er,c))) is not None and
                   _semantic_header_name(cell.value)==expected]
            if len(possibilities)!=1:break
            col=possibilities[0]
            # Validate both metric subheaders on the following line.
            ok=all(_header_equal(metricrow['bycol'].get(wc+j,''),
                (sheet.cells.get((er+1,col+j)) or XLCell('',0,0,'','')).value)
                for j in (0,1))
            if not ok:break
            choices[wc]=col;choices[wc+1]=col+1
        if len(choices)!=ncol:continue
        sequence=[choices[k] for k in range(1,ncol+1)]
        if sequence!=sorted(sequence) or len(set(sequence))!=ncol:continue
        return [{'header_row':er+1,'start_col':anchor.col,'end_col':sequence[-1],
                 'word_header_row':metricrow['index'],
                 'matched_header_columns':list(range(1,ncol+1)),
                 'header_cells':[cellref(er+1,choices[k]) for k in range(1,ncol+1)],
                 'mapped_excel_columns':choices,
                 'period_heading_cells':{str(k):cellref(er,choices[k]) for k in periods},
                 'header_method':'strict_period_groups_total_per_unit'}]
    return []


def _proforma_semantic_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    if ncol!=3:return []
    for row in wr[:5]:
        if row['bycol'].get(1) or 2 not in row['bycol'] or 3 not in row['bycol']:
            continue
        period=canon(row['bycol'][2]);unit=_header_norm(row['bycol'][3])
        if not re.fullmatch(r'fy\s+20\d\d',period) or unit not in ('unit','per unit'):
            continue
        for er in range(anchor.row+1,anchor.row+5):
            c2=sheet.cells.get((er,anchor.col+1));c3=sheet.cells.get((er,anchor.col+2))
            if not c2 or not c3:continue
            if canon(c2.value)!=period.replace('fy ','') or _header_norm(c3.value)!=unit:continue
            return [{'header_row':er,'start_col':anchor.col,'end_col':anchor.col+2,
                'word_header_row':row['index'],
                'matched_header_columns':[2,3],
                'header_cells':[cellref(er,anchor.col+1),cellref(er,anchor.col+2)],
                'mapped_excel_columns':{1:anchor.col,2:anchor.col+1,3:anchor.col+2},
                'header_method':'strict_proforma_fiscal_year_per_unit'}]
    return []


def _gross_potential_rent_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    """Table-only group map: Type/plan/size + occupied/vacant/totals groups.

    In the underlying Excel model, hidden intermediate calculation columns separate
    the three four-column groups. Bind by textual group headers, never by numbers.
    The original Word drawing's first three header rows may be merged/unassigned.
    """
    if ncol!=15 or canon(anchor.value)!='gross potential rent' or len(wr)<4:return []
    for er in range(anchor.row+1,anchor.row+8):
        ac=anchor.col
        first=[sheet.cells.get((er,ac+i)) for i in range(3)]
        if any(c is None for c in first):continue
        if [_header_norm(c.value) for c in first]!=['type','type','size sf']:continue
        groups={}
        for label in ('occupied','vacant','totals'):
            hits=[]
            for cc in range(ac+3,min(16384,ac+65)):
                h=sheet.cells.get((er-1,cc))
                if h is None or _header_norm(h.value)!=label:continue
                subs=[sheet.cells.get((er,cc+i)) for i in range(4)]
                if all(x is not None for x in subs) and [_header_norm(x.value) for x in subs]==[
                    'no','rent mo','rent sf','total']:
                    hits.append(cc)
            if len(hits)!=1:break
            groups[label]=hits[0]
        if len(groups)!=3:continue
        if not (ac+2<groups['occupied']<groups['vacant']-3<groups['totals']-6):continue
        cols={1:ac,2:ac+1,3:ac+2}
        for word_start,label in ((4,'occupied'),(8,'vacant'),(12,'totals')):
            for off in range(4):cols[word_start+off]=groups[label]+off
        if bounds and (min(cols.values())<bounds[1] or max(cols.values())>bounds[3]):continue
        if not any(row['index']>=4 and all(i in row['bycol'] for i in (1,2,3,4,8,12))
                   for row in wr[:10]):continue
        return [{'header_row':er,'start_col':ac,'end_col':max(cols.values()),
                 'word_header_row':3,'matched_header_columns':list(range(1,16)),
                 'mapped_excel_columns':cols,
                 'header_cells':[cellref(er,cols[k]) for k in range(1,16)],
                 'header_method':'grouped_gross_potential_rent_occupied_vacant_totals'}]
    return []


def _ancillary_income_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    """Map separate 2024, TTM June 2025, Budget and Veracity Projection columns."""
    if ncol!=5 or canon(anchor.value)!='ancillary income per unit':return []
    for row in wr[:5]:
        val=row['bycol']
        if {k:_semantic_header_name(val.get(k,'')) for k in range(2,6)}!={
            2:'2024',3:'2025',4:'budget',5:'projection'}:continue
        top=next((r['bycol'] for r in wr[:5] if r['index']==row['index']-1),{})
        if 'ttm june' not in canon(top.get(3,'')) or 'veracity' not in canon(top.get(5,'')):continue
        expected={2:'2024',3:'ttm june 2025',4:'budget',5:'projection'}
        for er in range(anchor.row+1,anchor.row+7):
            choices={1:anchor.col}
            for k,label in expected.items():
                hits=[c for c in range(anchor.col+1,min(anchor.col+35,16385))
                    if (x:=sheet.cells.get((er,c))) is not None and _semantic_header_name(x.value)==label]
                if len(hits)!=1:break
                choices[k]=hits[0]
            if len(choices)!=5:continue
            positions=[choices[k] for k in range(2,6)]
            if positions!=sorted(positions) or len(set(positions))!=4:continue
            if bounds and (choices[1]<bounds[1] or positions[-1]>bounds[3]):continue
            if not any(sheet.cells.get((er+1,choices[1]+offset)) for offset in range(1)):continue
            return [{'header_row':er,'start_col':anchor.col,'end_col':positions[-1],
                     'word_header_row':row['index'],'matched_header_columns':list(range(1,6)),
                     'mapped_excel_columns':choices,
                     'header_cells':[cellref(er,choices[k]) for k in range(2,6)],
                     'header_method':'ancillary_income_explicit_year_ttm_budget_projection'}]
    return []


def _label_value_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    """Two-column key/value exhibit with a label and a separated value column."""
    if ncol!=2 or canon(anchor.value)!='debt coverage ratio model':return []
    lines=[r for r in wr[1:7] if r['status']=='provisional_full_width' and
           1 in r['bycol'] and 2 in r['bycol']]
    if len(lines)<3 or len({canon(r['bycol'][1]) for r in lines})!=len(lines):return []
    excel={}; data_cols=set()
    for line in lines:
        label=canon(line['bycol'][1])
        matches=[(r,c) for r in range(anchor.row+1,anchor.row+13)
                 for c in range(max(1,anchor.col-1),anchor.col+3)
                 if (x:=sheet.cells.get((r,c))) is not None and canon(x.value)==label]
        if len(matches)!=1:return []
        r,c=matches[0]
        values=[cc for cc in range(c+1,c+8) if (r,cc) in sheet.cells and
                sheet.cells[(r,cc)].value.strip()]
        if len(values)!=1:return []
        excel[line['index']]=r
        data_cols.add((c,values[0]))
    if len(data_cols)!=1:return []
    name_col,value_col=data_cols.pop()
    if len(set(excel.values()))!=len(excel):return []
    if bounds and (name_col<bounds[1] or value_col>bounds[3]):return []
    return [{'header_row':min(excel.values())-1,'start_col':name_col,'end_col':value_col,
             'word_header_row':1,'matched_header_columns':[1,2],
             'mapped_excel_columns':{1:name_col,2:value_col},
             'header_cells':[cellref(r,name_col) for r in sorted(excel.values())],
             'header_method':'unique_row_labels_with_separated_value_column'}]


def _semantic_headers(sheet:XLSheet,anchor:XLCell,wr:list[dict],ncol:int,bounds=None)->list[dict]:
    for method in (_gross_potential_rent_headers,_ancillary_income_headers,_label_value_headers,
                   _expense_semantic_headers,_historic_semantic_headers,_proforma_semantic_headers):
        result=method(sheet,anchor,wr,ncol,bounds)
        if result:return result
    return []

def _right_boundary_evidence(sheet:XLSheet,anchor:XLCell,header:dict)->dict:
    """Record whether the proposed block is separated from neighboring title headers."""
    er,c1,c2=header['header_row'],header['start_col'],header['end_col']
    blank_next=not any((r,c2+1) in sheet.cells for r in range(er,er+3))
    neighboring=[x.address for x in sheet.label_cells
                 if anchor.row<=x.row<=er and c2<x.col<=c2+6 and
                 len(x.value)>7 and not _header_equal(x.value,'Type')]
    return {'status':'header_span_supported_NOT_drawn_table_border',
            'blank_column_after_header_span':blank_next,'nearby_right_labels':neighboring[:8]}


def _find_excel_body(sheet:XLSheet,header:dict,word_row_count:int,bounds=None)->list[int]:
    er=header['header_row']; c1=header['start_col'];c2=header['end_col']
    rmax=min(1048576,er+max(18,word_row_count+15),er+160)
    if bounds:rmax=min(rmax,bounds[2])
    result=[];empties=0
    for r in range(er+1,rmax+1):
        present=any((r,c) in sheet.cells for c in range(c1,c2+1))
        if not present:
            empties+=1
            if empties>=2:break
        else:
            empties=0;result.append(r)
    return result


def _unique_key_plan(wordbody:list[dict],sheet:XLSheet,excel_rows:list[int],header:dict,ncol:int)->dict|None:
    """Select deterministic unique row identifiers without inspecting compared values.

    First column is required. For repeated unit types the third column (unit size)
    may join it; financial/rent amount columns are never used for row identity.
    """
    if not excel_rows:return None
    cstart=header['start_col']
    cols=header.get('mapped_excel_columns') or {i:cstart+i-1 for i in range(1,ncol+1)}
    # Never use 'No.' / unit COUNT / rent / expense as an identity key.
    # Those are precisely the cells expected to change in corruption tests.
    # The third column is allowed only when it is a stable unit size or ID.
    simple=[(0,)]
    # In the full Gross Potential Rent grid, two adjacent Type columns identify
    # distinct floor plans; never use their unit counts or rents as row keys.
    if ncol==15 and header.get('header_method')=='grouped_gross_potential_rent_occupied_vacant_totals':
        simple.append((0,1))
    third_header=sheet.cells.get((header['header_row'],cols[3])) if ncol>=3 else None
    third_name=_header_norm(third_header.value) if third_header else ''
    if third_name in ('size sf','unit size','unit size sf','description','unit type','property name','address','floor plan','type','no of bedrooms'):
        simple.append((0,2))
    scored=[]
    for idxs in simple:
        if any(i>3 for i in idxs):continue
        xlkeys=defaultdict(list)
        for r in excel_rows:
            cells=[sheet.cells.get((r,cols[j+1])) for j in idxs]
            if any(c is None or not c.value.strip() for c in cells):continue
            key=tuple(_norm_key(c.value) for c in cells)
            xlkeys[key].append(r)
        wkeys=defaultdict(list)
        for row in wordbody:
            if row['status'] not in ('provisional_full_width','xml_native_grid','provisional_native'):continue
            vals=[row['bycol'].get(i+1,'') for i in idxs]
            if any(not v for v in vals):continue
            wkeys[tuple(_norm_key(v) for v in vals)].append(row['index'])
        valid={k:(wid[0],xlkeys[k][0]) for k,wid in wkeys.items()
               if len(wid)==1 and len(xlkeys.get(k,[]))==1}
        score=len(valid)
        # Prefer the single stable key if it provides equally good coverage.
        scored.append((score,-len(idxs),idxs,valid))
    if not scored:return None
    scored.sort(reverse=True,key=lambda x:(x[0],x[1]))
    best=scored[0]
    if best[0]<1:return None
    return {'word_key_columns':[x+1 for x in best[2]], 'excel_key_columns':[cellref(header['header_row'],cols[x+1]) for x in best[2]],
            'pairs':{word_idx:excel_idx for word_idx,excel_idx in best[3].values()},
            'uniquely_paired_rows':best[0], 'method':'unique_identifier_rows_not_financial_value_matching'}


def _compare_values(word_text:str,excel_cell:XLCell)->dict:
    w=str(word_text or '').strip(); e=str(excel_cell.value or '').strip()
    if not w or not e:return {'status':'unverified','reason':'blank_on_one_side'}
    wn=_numeric(w); en=_numeric(e)
    # Cached OOXML numeric cells can use exponent notation even though Word's
    # displayed values cannot. Only interpret scientific notation for numeric XL.
    if en is None and excel_cell.kind=='n' and re.fullmatch(r'[+\-]?(?:\d+(?:\.\d*)?|\.\d+)[eE][+\-]?\d+',e):
        try:en=(Decimal(e),0,False)
        except InvalidOperation:pass
    if wn:
        if not en:return {'status':'unverified','reason':'word_numeric_excel_non_numeric'}
        val=en[0]*(100 if wn[2] else 1)
        # For integer percentages/rounded prices, use Word's DISPLAYED precision.
        quant=Decimal(1).scaleb(-wn[1])
        rounded=val.quantize(quant,rounding=ROUND_HALF_UP)
        if rounded==wn[0]:return {'status':'equal_display_precision','word_numeric':str(wn[0]),
                                   'excel_rounded_to_word_precision':str(rounded)}
        return {'status':'potential_difference','reason':'displayed_numeric_difference',
                'word_numeric':str(wn[0]),'excel_rounded_to_word_precision':str(rounded)}
    if en and canon(w) in DASHES:
        return {'status':'unverified','reason':'dash_or_zero_display_ambiguous'}
    if (not en) and (canon(w) in DASHES or canon(e) in DASHES):
        return {'status':'unverified','reason':'dash_or_blank_semantics_unknown'}
    if en and re.search('[a-z]',w,re.I):
        return {'status':'unverified','reason':'word_text_excel_numeric'}
    if canon(w)==canon(e):return {'status':'equal_text'}
    return {'status':'potential_difference','reason':'displayed_text_difference'}


def inspect_table(match:dict,occ:dict,xl:XLIndex)->dict:
    status=match.get('match_status')
    record={'extraction_id':match['extraction_id'],'word_title':match.get('word_title'),
            'match_status':status,'comparison_status':'unverified',
            'word_location':match.get('word_source_location'),
            'excel_source':match.get('selected_source'),
            'period_validation':None,'scenario_validation':None,'bounded_excel_candidate':None,
            'row_alignment':None,'compared_cells':0,'equal_cells':0,'potential_differences':0,
            'unverified_cells':0,'comparisons':[],'warnings':[],
            'note':'An unchanged Word page and original Word visual grid are not certified by this standalone parser.'}
    if status not in ('strong_identity_candidate','reviewer_confirmed_source'):
        record['warnings'].append('No independently established unique table identity; no cell comparison attempted.')
        return record
    src=match.get('selected_source') or {}
    sheet=xl.sheet_by_name(src.get('sheet',''))
    if sheet is None:
        record['warnings'].append('Selected Excel worksheet unavailable.')
        return record
    bounds=None
    if status=='reviewer_confirmed_source':
        try:bounds=parse_range(src['excel_range'])
        except (ValueError,KeyError):
            record['warnings'].append('Reviewer-confirmed source rectangle invalid.')
            return record
        anchor_obj=sheet.cells.get((bounds[0],bounds[1]))
        if anchor_obj is None:
            # Header title may be in a merged or offset cell; use rectangle origin.
            anchor_obj=XLCell(cellref(bounds[0],bounds[1]),bounds[0],bounds[1],'', 's')
    else:
        try:anchorr,anchorc=point(src['anchor_cell'])
        except (ValueError,KeyError):
            record['warnings'].append('Excel source title cell invalid.')
            return record
        anchor_obj=sheet.cells.get((anchorr,anchorc))
        if anchor_obj is None or canon(anchor_obj.value)!=canon(src.get('anchor_label','')):
            record['warnings'].append('Selected title cell changed since table identity selection.')
            return record
    sc=scenario_validation(match,src)
    record['scenario_validation']=sc
    if sc['blocking']:
        record['warnings'].append('Explicit appraisal scenario is not independently confirmed. Cell comparisons suppressed.')
        return record
    grid=occ.get('reconstructed_grid') or {}
    wr=word_rows(occ);ncol=grid.get('column_count_hint',0)
    if not isinstance(ncol,int) or ncol<2 or ncol>32 or grid.get('status') not in ('provisional','xml_native_grid'):
        record['warnings'].append('Word grid is too ambiguous to map columns conservatively.')
        return record
    headers=_candidate_headers(sheet,anchor_obj,wr,ncol,bounds)
    if not headers:
        headers=_semantic_headers(sheet,anchor_obj,wr,ncol,bounds)
    if not headers:
        record['warnings'].append('Could not independently align a narrow, nonconflicting Word/Excel header span.')
        return record
    hd=headers[0];excelrows=_find_excel_body(sheet,hd,len(wr),bounds)
    if not excelrows:
        record['warnings'].append('No Excel data rows beneath matched headers.')
        return record
    # Check explicit periods INSIDE the independently mapped narrow table columns.
    # A nearby unrelated table on the same worksheet must not validate a period.
    period_scope=(min(anchor_obj.row,hd['header_row']),hd['start_col'],excelrows[-1],hd['end_col'])
    per=period_validation(match,sheet,anchor_obj,period_scope)
    record['period_validation']=per
    if per['blocking']:
        record['warnings'].append('Exact operating period not confirmed within this specific table block; comparisons suppressed.')
        return record
    # Never substitute a numeric content search to select a source/rectangle.
    bounded={'sheet':sheet.name,
             'excel_header_span':a1_range(hd['header_row'],hd['start_col'],hd['header_row'],hd['end_col']),
             'excel_table_candidate_range':a1_range(min(anchor_obj.row,hd['header_row']),hd['start_col'],excelrows[-1],hd['end_col']),
             'boundary_status':'header_bounded_column_block; vertical data-run estimate; NOT visually certified',
             'horizontal_evidence':_right_boundary_evidence(sheet,anchor_obj,hd),
             'word_header_row':hd['word_header_row'],
             'matched_header_columns':hd['matched_header_columns'],
             'header_method':hd.get('header_method','strict_contiguous_columns'),
             'mapped_excel_columns':{str(k):cellref(hd['header_row'],v) for k,v in (hd.get('mapped_excel_columns') or {i:hd['start_col']+i-1 for i in range(1,ncol+1)}).items()}}
    record['bounded_excel_candidate']=bounded
    body=[r for r in wr if r['index']>hd['word_header_row'] and r['complete']]
    keyplan=_unique_key_plan(body,sheet,excelrows,hd,ncol)
    if not keyplan:
        record['warnings'].append('No uniquely identifiable data rows. No comparisons made.')
        return record
    pairs=keyplan.pop('pairs');record['row_alignment']=keyplan
    colmap=hd.get('mapped_excel_columns') or {i:hd['start_col']+i-1 for i in range(1,ncol+1)}
    for row in body:
        if row['index'] not in pairs:continue
        er=pairs[row['index']]
        if row['status'] not in ('provisional_full_width','provisional_native','xml_native_grid'):
            continue
        for col in range(1,ncol+1):
            if record['compared_cells']+record['unverified_cells']>=MAX_COMPARISON_CELLS:break
            wordv=row['bycol'].get(col,'')
            if not wordv:continue
            xcell=sheet.cells.get((er,colmap[col]))
            if xcell is None:
                record['unverified_cells']+=1
                continue
            outcome=_compare_values(wordv,xcell)
            if outcome['status']=='unverified':
                record['unverified_cells']+=1
                continue
            compared={'word_row':row['index'],'word_column':col,'word_value':wordv,
                      'word_assignment':row['status'],
                      'excel_sheet':sheet.name,'excel_cell':xcell.address,
                      'excel_cached_value':xcell.value,'excel_has_formula':xcell.has_formula,
                      'status':outcome['status'],'word_page':(match.get('word_source_location') or {}).get('physical_page'),
                      'word_find_hint':(match.get('word_source_location') or {}).get('word_find_hint'),
                      'certainty':'candidate_only_Word_grid_and_formula_cache_unverified',
                      **({k:v for k,v in outcome.items() if k!='status'})}
            record['comparisons'].append(compared)
            record['compared_cells']+=1
            if outcome['status']=='potential_difference':record['potential_differences']+=1
            else:record['equal_cells']+=1
    if not record['compared_cells']:
        record['warnings'].append('No comparable, uniquely mapped cells available.')
        return record
    record['comparison_status']='potential_differences_found' if record['potential_differences'] else 'compared_subset_no_differences_UNVERIFIED'
    record['warnings'].append('No PASS: Word drawing cell boundaries/pages unverified; Excel formula caches may be stale; only uniquely mapped cells checked.')
    return record


def verify(word:dict,xl:XLIndex,match_result:dict)->dict:
    byid={x['extraction_id']:x for x in word.get('tables',[])}
    allrows=[inspect_table(m,byid[m['extraction_id']],xl) for m in match_result.get('matches',[]) if m['extraction_id'] in byid]
    total=Counter()
    for rec in allrows:
        total[rec['comparison_status']]+=1
        for key in ('compared_cells','equal_cells','potential_differences','unverified_cells'):total[key]+=rec[key]
        total['formula_cache_comparisons']+=sum(bool(c.get('excel_has_formula')) for c in rec['comparisons'])
    return {'schema':'keystone-table-verification-m3.1-v1',
            'word_document':match_result['word_document'],
            'excel_workbook':match_result['excel_workbook'],
            'summary':{'table_candidates':len(allrows),
                       'table_status_counts':{k:v for k,v in total.items() if k not in ('compared_cells','equal_cells','potential_differences','unverified_cells','formula_cache_comparisons')},
                       'compared_cell_candidates':total['compared_cells'],
                       'equal_display_cell_candidates':total['equal_cells'],
                       'formula_cache_cell_candidates':total['formula_cache_comparisons'],
                       'table_candidates_without_cell_comparisons':sum(t['compared_cells']==0 for t in allrows),
                       'potential_differences':total['potential_differences'],
                       'skipped_or_unresolved_cells_in_mapped_rows':total['unverified_cells'],
                       'verified_pass_tables':0,
                       'unresolved_word_objects':len(match_result.get('unresolved_word_objects',[])),
                       'verified_word_page_locations':match_result['summary'].get('word_page_verified_tables',0)},
            'tables':allrows,
            'warnings':['Potential differences are preliminary until Word grid/page and source Excel display are independently verified.',
                        'Numeric comparisons use Word DISPLAY precision and read-only Excel cached results; they do not recalculate formulas.',
                        'No financial-only match, arbitrary broad-window comparison, or false PASS permitted.',
                        'Unmatched, ambiguous, incomplete and unclassified Word objects remain outside comparison coverage.']}
