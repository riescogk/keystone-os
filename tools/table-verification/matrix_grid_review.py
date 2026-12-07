"""Strict COMP-column land valuation grid comparison for legacy Word EMF tables.

Supports title + Comp 1..N header and vertically oriented row-label grids.
Only uniquely paired labels, whole displayed rows, and real Excel columns are
compared. Repeated/unpaired labels and wrapped text stay unverified.
No property-specific Excel cell references or numeric match-based row selection.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from excel_inventory_m2 import canon,point
from table_matcher_m2 import year_period,qualifiers,SCENARIO_KEYS
from table_verify_m3 import _numeric
from strict_vector_review import _stable_compare


def compare(item,xl,match):
    result={'status':'unverified','compared_cells':0,'potential_differences':0,
      'comparisons':[],'differences':[],'source':None,'reason':'', 'coverage':0}
    title=(item.get('table_identity') or {}).get('title') or ''
    rows=item.get('raw_vector_rows') or []
    if not rows or len(rows[0])<4 or 'land analysis grid' not in canon(title):return result
    first=rows[0]
    labels=[canon(f.get('text','')) for f in first[1:]]
    if labels!=[f'comp {i}' for i in range(1,len(labels)+1)]:return result
    candidate_list=[match.get('selected_source') or {}]+(match.get('candidate_sources') or [])
    possible=[];seen=set()
    for src in candidate_list:
        sh=src.get('sheet');anc=src.get('anchor_cell')
        if not sh or not anc or (sh,anc) in seen:continue
        seen.add((sh,anc));sheet=xl.sheet_by_name(sh)
        if sheet is None or sheet.state!='visible':continue
        tr,tc=point(anc)
        source=sheet.cells.get((tr,tc))
        if not source or canon(source.value)!='land analysis grid':continue
        # Anchor must be confirmed with the exact Comp 1..N columns on ONE ROW.
        comp_cols=[]
        for label in labels:
            cells=[c for c in sheet.label_cells if c.row==tr and tc<c.col<tc+40 and canon(c.value)==label]
            if len(cells)!=1:break
            comp_cols.append(cells[0].col)
        if len(comp_cols)!=len(labels) or comp_cols!=sorted(comp_cols):continue
        subject_cols=[c for c in range(tc+1,comp_cols[0])]
        if not subject_cols:continue
        # Subject column is proven by a named row such as City/State, not by numbers.
        subj=max(subject_cols,key=lambda c:sum(bool(sheet.cells.get((r,c))) for r in range(tr+2,tr+15)))
        possible.append((sheet,anc,comp_cols,subj,tc,tr))
    if len(possible)!=1:
        result['reason']='No unique Land Analysis Grid with exact comparable headings'
        return result
    sheet,anc,comp_cols,subj,label_col,title_row=possible[0]
    # Find labels in bounded same Excel table block; only Word/Excel text labels
    # (not values) can determine which rows correspond.
    word_labels=defaultdict(list);xl_labels=defaultdict(list)
    for wi,row in enumerate(rows[1:],1):
        if row:
            key=canon(row[0]['text'])
            if key and len(key)>=3:word_labels[key].append(wi)
    for er in range(title_row+1,title_row+160):
        cell=sheet.cells.get((er,label_col))
        if cell:
            key=canon(cell.value)
            if key and len(key)>=3:xl_labels[key].append(er)
    align={}
    for key, w_indices in word_labels.items():
        e_indices=xl_labels.get(key,[])
        if not e_indices or len(w_indices)>3 or len(w_indices)!=len(e_indices):continue
        for wi,er in zip(w_indices,e_indices):align[wi]=er
    if len(align)<4:
        result['reason']='Not enough uniquely or equally repeated row labels to align grid'
        return result
    checked=[]
    comp_x=[float(f['x']) for f in first[1:]]
    gap=sum(b-a for a,b in zip(comp_x,comp_x[1:]))/(len(comp_x)-1)
    if gap<=0:return result
    source_columns=[subj]+comp_cols
    visual_x=[comp_x[0]-gap]+comp_x
    for wi,er in sorted(align.items()):
        row=rows[wi]
        # Word graphics suppress blank Comp columns, so POSITION (not item count)
        # is essential. A 3-comp row in a 4-comp grid must not shift left.
        bycol={};ambiguous=set()
        for f in row[1:]:
            if not isinstance(f.get('x'),(int,float)):continue
            dists=[abs(float(f['x'])-x) for x in visual_x]
            best=min(range(len(dists)),key=dists.__getitem__)
            if dists[best]>gap*0.48:continue
            col=source_columns[best]
            if col in bycol:ambiguous.add(col)
            bycol[col]=f
        for col,f in sorted(bycol.items()):
            if col in ambiguous:continue
            e=sheet.cells.get((er,col))
            if e is None or not e.value:continue
            wv=str(f['text']).strip()
            if not wv:continue
            outcome=_stable_compare(wv,e)
            # Wrapped Word fragments are not a comparable single text cell.
            if outcome['status']=='potential_difference' and _numeric(wv) is None:
                outcome={'status':'unverified','reason':'text_may_wrap_or_be_truncated_in_vector_graphic'}
            checked.append({'word_row':wi+1,'word_column':None,'word_value':wv,
              'excel_sheet':sheet.name,'excel_cell':e.address,
              'excel_cached_value':e.value,'excel_has_formula':e.has_formula,
              'status':outcome['status'],'reason':outcome.get('reason',''),
              'word_page':None,'method':'exact_comp_headers+paired_row_labels+Excel_display_precision'})
    diffs=[r for r in checked if r['status']=='potential_difference']
    verified=sum(r['status']!='unverified' for r in checked)
    return {'status':'candidate_differences' if diffs else 'compared_subset_no_differences_UNVERIFIED',
       'compared_cells':verified,'potential_differences':len(diffs),
       'comparisons':checked,'differences':diffs,
       'source':{'sheet':sheet.name,'anchor_cell':anc},
       'reason':'Exact Land Analysis Grid + identical Comp headings; unique text row labels only, partial coverage',
       'coverage':round(len(align)/max(1,len(rows)-1),3)}
