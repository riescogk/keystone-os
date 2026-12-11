"""Conservative numeric table comparison: Value Ranges / As-Is Reconciliation.

Handles Land Grid and Sales Grid variants without hardcoded Excel cell addresses.
Anchors by the *entire exact title* and three visible column headers. Rows
are aligned by independent label text, never the monetary values. Template
helper cells, ambiguous/duplicate labels, and invisible fields stay unverified.
"""
from __future__ import annotations
from collections import defaultdict
from excel_inventory_m2 import canon
from strict_vector_review import _stable_compare

TITLES={'land value ranges as is reconciled value','value ranges as is reconciled value'}
TRIPLE={'low','high','average','median'}
SINGLE={'subject size','indicated value','contributory value of outbuilding',
        'total adjustments','as is indicated value','reconciled final as is value',
        'less critical repairs','deferred maintenance','capital expenditures',
        'lease up costs','entrepreneurial profit','ff and e','business value'}


def compare(item,xl,match=None):
    empty={'status':'unverified','compared_cells':0,'potential_differences':0,
           'comparisons':[],'differences':[],'source':None,
           'reason':'No unique full-title Value Ranges table with verifiable column headings','coverage':0}
    title=canon((item.get('table_identity') or {}).get('title') or '')
    if title not in TITLES:return empty
    rows=item.get('raw_vector_rows') or []
    if len(rows)<9:return empty
    hits=[(sh,c) for sh in xl.sheets if sh.state=='visible'
          for c in sh.cells.values() if canon(c.value)==title]
    if len(hits)!=1:return empty
    sh,anc=hits[0]
    r,c=anc.row,anc.col
    if r+1>1048576:return empty
    head={canon(sh.cells[(r+1,cc)].value):cc for cc in range(c,c+16)
          if (r+1,cc) in sh.cells}
    if 'unadjusted' not in head or 'adjusted' not in head:return empty
    cols=[head['unadjusted'],head['adjusted']]
    # The Delta column contains a percent glyph and a Greek Delta character,
    # which a plain ASCII header normalizer deliberately does not preserve.
    delta=[cc for cc in range(cols[1]+1,min(c+16,16385))
           if (r+1,cc) in sh.cells and '% ' in str(sh.cells[(r+1,cc)].value)+' '
              and ('Δ' in str(sh.cells[(r+1,cc)].value) or 'delta' in canon(sh.cells[(r+1,cc)].value))]
    if len(delta)!=1 or cols[0]>=cols[1] or delta[0]<=cols[1]:return empty
    cols.append(delta[0])
    # Word must have the same three headers, independently of numeric data.
    wh=next((i for i,row in enumerate(rows[:4])
            if {'unadjusted','adjusted'}.issubset({canon(x['text']) for x in row})
            and any('Δ' in x['text'] or 'delta' in canon(x['text']) for x in row)),None)
    if wh is None:return empty
    excel_labels=defaultdict(list)
    for rr in range(r+2,min(r+35,1048577)):
        for cc in range(c,min(c+4,16385)):
            cell=sh.cells.get((rr,cc))
            if cell and canon(cell.value) in TRIPLE|SINGLE|{'reconciled value unit value'}:
                excel_labels[canon(cell.value)].append(rr)
    comparisons=[]
    def record(wri,wci,wval,er,ec,label):
        cell=sh.cells.get((er,ec))
        if not cell or not str(cell.value).strip():return
        result=_stable_compare(str(wval),cell)
        comparisons.append({'word_row':wri,'word_column':wci,'word_value':str(wval),
           'excel_sheet':sh.name,'excel_cell':cell.address,'excel_cached_value':cell.value,
           'excel_has_formula':cell.has_formula,'status':result['status'],
           'reason':result.get('reason',''),'word_page':None,
           'method':'exact_reconciliation_title+three_column_headers+independent_row_labels',
           'field_label':label})
    for wi,wr in enumerate(rows[wh+1:],wh+2):
        if not wr:continue
        label=canon(wr[0]['text'])
        if label not in TRIPLE|SINGLE|{'reconciled value unit value'}:continue
        positions=excel_labels.get(label,[])
        if len(positions)!=1:continue
        er=positions[0]
        vals=wr[1:]
        if label in TRIPLE and len(vals)==3:
            for n,(f,ec) in enumerate(zip(vals,cols),2):record(wi,n,f['text'],er,ec,label)
        elif label=='reconciled value unit value' and len(vals)==3:
            for n,(f,ec) in enumerate(zip(vals,cols),2):record(wi,n,f['text'],er,ec,label)
        elif label in SINGLE and len(vals)==1:
            record(wi,2,vals[0]['text'],er,cols[1],label)
    # The number of comparables is a genuine table header value.
    whead=rows[wh]
    wnum=next((x for x in whead if canon(x['text']) in {'number of comparables','number of comps'}),None)
    if wnum:
        widx=whead.index(wnum)
        if widx+1<len(whead):
            e_label=next((v for (rr,cc),v in sh.cells.items() if rr==r+1 and
                         canon(v.value) in {'number of comparables','number of comps'}),None)
            if e_label:
                ec=e_label.col+1
                record(wh+1,widx+2,whead[widx+1]['text'],r+1,ec,'number of comparables')
    diffs=[c for c in comparisons if c['status']=='potential_difference']
    checked=sum(v['status']!='unverified' for v in comparisons)
    if checked<10:return empty
    return {'status':'candidate_differences' if diffs else 'compared_subset_no_differences_UNVERIFIED',
      'compared_cells':checked,'potential_differences':len(diffs),'comparisons':comparisons,
      'differences':diffs,'source':{'sheet':sh.name,'anchor_cell':anc.address},
      'reason':'Exact title and matching numeric column headers / independent row labels; unchecked cells remain unverified',
      'coverage':round(checked/max(1,len(rows)*3),3)}
