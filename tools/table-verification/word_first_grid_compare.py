"""Word-first grid vs Excel grid matching with no value-based source selection.

The Word table is authoritative. Locate Excel headings, select a unique Excel
block with independent title/scenario evidence and text row identifiers,
then compare each mapped Word table cell to its exact Excel cached cell.
Never map by numerical agreement or silently assume table completeness.
"""
from __future__ import annotations
from collections import Counter,defaultdict
from excel_inventory_m2 import canon,cellref
from table_matcher_m2 import qualifiers,year_period,SCENARIO_KEYS
from strict_vector_review import _stable_compare
from table_verify_m3 import _numeric

GENERIC={'type','no','number','name','status','date','year','price','total','value','size','unit','units','sf','rent','city','state','description'}


def _word_rows(item):
    result=[]
    for ri,r in enumerate((item.get('reconstructed_grid') or {}).get('rows') or [],1):
        if isinstance(r,dict):r=r.get('cells') or []
        vals={}
        for ci,c in enumerate(r,1):
            n=c.get('column_index')
            if n is None:n=c.get('column')
            if n is None:n=ci
            if not isinstance(n,int) or n<=0 or n>45:continue
            txt=str(c.get('raw_display_text') or c.get('raw_text') or '').strip()
            if txt and n not in vals: vals[n]=txt
        result.append(vals)
    return result


def _label(v):
    text=canon(v)
    return text if 2<=len(text)<=70 and any(ch.isalpha() for ch in text) and _numeric(v) is None else ''


def _headers(rows):
    for i,row in enumerate(rows[:9]):
        labels=[(c,_label(v)) for c,v in sorted(row.items()) if _label(v)]
        if len(labels)>=2 and len(labels)<=25:
            yield i,labels


def _sheet_index(xl):
    labels=defaultdict(list)
    for sh in xl.sheets:
        if sh.state!='visible':continue
        for cell in sh.label_cells:
            term=_label(cell.value)
            if term:labels[term].append((sh,cell))
    return labels


def _find_header_maps(wlabels,sh,er,first_col,max_gap=6):
    """Align headings in one bounded left-to-right block, not adjacent tables."""
    if first_col<1 or first_col>16384:return []
    mapped={};prev=first_col-1
    for k,(wc,label) in enumerate(sorted(wlabels)):
        # Graphic/Excel tables often insert blank formatting columns; permit
        # small gaps without reading across a neighboring table.
        lower=max(first_col,prev+1)
        upper=min(16384,first_col+35,prev+max_gap if mapped else first_col+2)
        choices=[c for c in range(lower,upper+1)
                 if (er,c) in sh.cells and canon(sh.cells[(er,c)].value)==label]
        if len(choices)!=1:continue
        mapped[wc]=choices[0];prev=choices[0]
    if len(mapped)<2 or min(mapped.values())>first_col+2:return []
    return [mapped]


def _source_title_match(sh,title,er,columns):
    if len(canon(title))<7:return []
    start=max(1,min(columns.values())-4)
    end=min(16384,max(columns.values())+3)
    hits=[]
    for r in range(max(1,er-5),er+2):
        for c in range(start,end+1):
            cc=sh.cells.get((r,c))
            if cc and canon(cc.value)==canon(title):hits.append(cc)
    return hits


def _check_qualifiers(item,sh,er,colmap,title_match):
    title=(item.get('table_identity') or {}).get('title') or ''
    word=qualifiers(title+' '+ ' '.join(v for row in _word_rows(item)[:3] for v in row.values()))
    scenario=word&SCENARIO_KEYS
    desired=year_period(title+' '+ ' '.join(v for row in _word_rows(item)[:3] for v in row.values()))
    if not scenario and not desired:return True
    values=[]
    for r in range(max(1,er-7),er+3):
        for c in range(max(1,min(colmap.values())-5),min(16384,max(colmap.values())+7)+1):
            cell=sh.cells.get((r,c))
            if cell:values.append(str(cell.value))
    evidence=' '.join(values)
    if scenario and scenario.isdisjoint(qualifiers(evidence+' '+sh.name)):return False
    if desired and not desired.issubset(year_period(evidence+' '+sh.name)):return False
    return True


def _pair_rows(wordrows,headindex,sh,er,mapped):
    # A unique word identifier in a mapped text column must independently
    # locate exactly one source row. Never search for equal numeric amounts.
    body=wordrows[headindex+1:]
    if not body:return {},0
    candidates={}
    excelend=min(1048576,er+max(25,len(body)*2+10))
    for pos,row in enumerate(body,headindex+1):
        possibilities=[]
        for wc,ec in mapped.items():
            label=_label(row.get(wc,''))
            if not label or label in GENERIC:continue
            matches=[r for r in range(er+1,excelend+1)
                     if (r,ec) in sh.cells and canon(sh.cells[(r,ec)].value)==label]
            if len(matches)==1:possibilities.append(matches[0])
        if possibilities and len(set(possibilities))==1:
            candidates[pos]=possibilities[0]
    n=Counter(candidates.values())
    pairs={k:v for k,v in candidates.items() if n[v]==1}
    return pairs,len([r for r in body if sum(bool(x) for x in r.values())>=2])


def compare(item,xl,match=None,index=None):
    empty={'status':'unverified','compared_cells':0,'potential_differences':0,
           'comparisons':[],'differences':[],'source':None,'reason':'Insufficient independent header and row identifiers for this Word table','coverage':0}
    # Never use this generic algorithm on legacy EMF fragments: coordinates
    # there can merge columns and created false positives in real regressions.
    # The existing specialized EMF matchers remain responsible for those.
    if item.get('type') not in ('word_rendered_pdf_table','word_ai_visual_table'):
        empty['reason']='Requires an independently rendered Word table grid; do not infer cells from EMF text fragments'
        return empty
    rows=_word_rows(item)
    if len(rows)<3:return empty
    labels=index if index is not None else _sheet_index(xl)
    title=(item.get('table_identity') or {}).get('title') or ''
    # If Word's full table title exists in Excel, NEVER switch to a table
    # with different title merely because it has the same headings/row keys.
    title_exists=bool(labels.get(canon(title))) if len(canon(title))>=7 else False
    scored=[];seen=set()
    for wi,wlabels in _headers(rows):
        bylabel={label:wc for wc,label in wlabels}
        anchors=[]
        if title_exists:
            for sh,titlecell in labels[canon(title)]:
                for er in range(titlecell.row,min(1048576,titlecell.row+7)+1):
                    anchors.append((sh,er,titlecell.col))
        else:
            # Untitled Word tables need distinctive header labels. Align the
            # matched label column to Word's relative column position.
            wlabels_sorted=sorted(wlabels,key=lambda v:(len(labels.get(v[1],())),v[0]))
            rare=next(((wc,term) for wc,term in wlabels_sorted
                      if term not in GENERIC and 0<len(labels.get(term,()))<1000),None)
            if rare:
                wc,term=rare
                for sh,c in labels[term]:
                    first=c.col-(wc-min(k for k,_ in wlabels))
                    if first>=1:anchors.append((sh,c.row,first))
        for sh,er,fc in anchors:
            for mapping in _find_header_maps(wlabels,sh,er,fc):
                if len(mapping)<3:continue
                title_hits=_source_title_match(sh,title,er,mapping)
                if title_exists and not title_hits:continue
                if not title_hits and (len(mapping)<4 or len([v for v in mapping if _label(rows[wi].get(v,'')) not in GENERIC])<2):continue
                if not _check_qualifiers(item,sh,er,mapping,title_hits):continue
                pairs,total=_pair_rows(rows,wi,sh,er,mapping)
                if len(pairs)<2 or (total>6 and len(pairs)<max(3,total//3)):continue
                signature=(sh.name,er,tuple(sorted(mapping.items())))
                if signature in seen:continue
                seen.add(signature)
                evidence=(bool(title_hits),len(mapping),len(pairs))
                scored.append((evidence,signature,sh,wi,er,mapping,pairs,total,title_hits))
    if not scored:return empty
    scored.sort(reverse=True,key=lambda z:z[0])
    best=scored[0]
    # Same grid may be rediscovered through multiple header anchors. Reject
    # only genuinely different source regions with an equally strong score.
    competing={v[1] for v in scored if v[0]==best[0]}
    if len(competing)>1:
        empty['reason']='Ambiguous Excel source: multiple equally supported table blocks'
        return empty
    _,_,sh,wi,er,mapped,pairs,total,hits=best
    # Do not accept text-only header support without an exact title unless
    # at least 4 headings and 3 independent data labels agree.
    if not hits and (len(mapped)<4 or len(pairs)<3):return empty
    out=[];used=set()
    for word_pos,xrow in sorted(pairs.items()):
        for wc,ec in sorted(mapped.items()):
            value=rows[word_pos].get(wc,'')
            if not value:continue
            e=sh.cells.get((xrow,ec))
            if not e or not str(e.value).strip():continue
            if e.address in used:continue
            used.add(e.address)
            check=_stable_compare(value,e)
            out.append({'word_row':word_pos+1,'word_column':wc,'word_value':value,
                'excel_sheet':sh.name,'excel_cell':e.address,
                'excel_cached_value':e.value,'excel_has_formula':e.has_formula,
                'status':check['status'],'reason':check.get('reason',''),
                'word_page':(item.get('source_location') or {}).get('physical_page'),
                'method':'Word_grid_header_identity+unique_text_row_key+Excel_cell_value'})
    n=sum(v['status']!='unverified' for v in out)
    if n<6:return empty
    differences=[v for v in out if v['status']=='potential_difference']
    return {'status':'candidate_differences' if differences else 'compared_subset_no_differences_UNVERIFIED',
        'compared_cells':n,'potential_differences':len(differences),'comparisons':out,
        'differences':differences,'source':{'sheet':sh.name,'anchor_cell':hits[0].address if hits else cellref(er,min(mapped.values())),
            'header_range':f'{cellref(er,min(mapped.values()))}:{cellref(er,max(mapped.values()))}'},
        'reason':f'Word-first grid: {len(mapped)} independent column headers, {len(pairs)} unique text row identifiers; rendered Word boundaries may remain uncertain.',
        'coverage':round(len(pairs)/max(1,total),3)}
