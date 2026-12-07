"""Strict tabular label/value-form comparison across Word EMF and Excel.

Supported layouts: numbered Land Comparable, Multifamily Rent Comparable,
and Sales Comparable (when independent title and header evidence is unique).
Only Word *table* fragments and Excel *table cells* are examined.

The selection requires (a) the exact complete exhibit heading, (b) a unique
Excel title occurrence, (c) two distinct side-by-side matching field labels,
(d) multiple independent field-label matches, and (e) no conflicting source.
Never selects a table or pairs a row on matching monetary values.
"""
from __future__ import annotations
import re
from collections import defaultdict
from statistics import median
from excel_inventory_m2 import canon
from detail_form_review import _word_fields,_compare_field

_FORM_TITLE = re.compile(r'^(?:land comparable|multifamily rent comparable|comparable)\s+\d+$',re.I)
_IGNORE={'transaction','location','building','site','amenities rent','amenities and rent','name','note','notes'}


def _source_candidates(title, xl):
    wanted=canon(title)
    for sh in xl.sheets:
        if sh.state!='visible':continue
        for c in sh.cells.values():
            if canon(c.value)==wanted:
                yield sh,c


def _word_fields_adaptive(rows):
    """Infer 4 visual columns from repeated four-fragment form rows.

    Supports different Word graphic coordinate systems (0..600 and 0..1800).
    It does not use any row's numeric values to infer the table's identity.
    """
    examples=[]
    for row in rows[1:]:
        frags=sorted((x for x in row if str(x.get('text','')).strip()
                      and isinstance(x.get('x'),(int,float))),key=lambda x:x['x'])
        if len(frags)==4 and all(frags[i+1]['x']-frags[i]['x']>15 for i in range(3)):
            if any(ch.isalpha() for ch in frags[0]['text']) and any(ch.isalpha() for ch in frags[2]['text']):
                examples.append([float(x['x']) for x in frags])
    if len(examples)<3:return [],[]
    centers=[median(row[i] for row in examples) for i in range(4)]
    if len(set(centers))!=4:return [],[]
    max_diff=[max(22,min(130,(centers[1]-centers[0])*.32)),
              max(28,min(200,(centers[2]-centers[1])*.37)),
              max(28,min(200,(centers[3]-centers[2])*.37)),
              max(28,min(200,(centers[3]-centers[2])*.37))]
    parsed=[];paired=[]
    for n,row in enumerate(rows[1:],start=2):
        slots=defaultdict(list)
        for f in row:
            if not str(f.get('text','')).strip() or not isinstance(f.get('x'),(int,float)):continue
            dist=[abs(float(f['x'])-cen) for cen in centers]
            idx=min(range(4),key=dist.__getitem__)
            if dist[idx]<=max_diff[idx]:slots[idx].append(str(f['text']).strip())
        if len(slots[0])==1 and len(slots[2])==1:
            left=canon(slots[0][0]);right=canon(slots[2][0]);
            if left and right:paired.append((left,right))
        for labelslot,valueslot in ((0,1),(2,3)):
            label=slots.get(labelslot,[]);value=slots.get(valueslot,[])
            if len(label)==1 and len(value)==1:
                key=canon(label[0])
                if key and key not in _IGNORE:
                    parsed.append({'row':n,'label':key,'value':value[0],
                                   'slot':labelslot,'fragment_column':valueslot+1})
            elif not label and len(value)==1:
                for prior in reversed(parsed):
                    if prior['slot']==labelslot and n-prior['row']<=2:
                        prior['value']+=' '+value[0];prior['wrapped']=True
                        break
    return parsed,paired

def _excel_fields(sh,anchor,word_fields,paired):
    """Infer both Excel label/value column pairs from Word header-label *pairs*."""
    ar,ac=anchor.row,anchor.col
    # A form ends at next numbered form title in the same anchor column.
    limit=ar+85
    for r in range(ar+1,ar+86):
        c=sh.cells.get((r,ac))
        if c and _FORM_TITLE.fullmatch(canon(c.value)):
            limit=r-1
            break
    allowed={f['label'] for f in word_fields if len(f['label'])>=3 and f['label'] not in _IGNORE}
    # Excel form has two label columns, possibly separated by blank template cells.
    evidence=defaultdict(set)
    for r in range(ar+1,limit+1):
        hits=defaultdict(list)
        for c in range(ac,min(ac+20,16384)+1):
            cell=sh.cells.get((r,c))
            if cell:
                value=canon(cell.value)
                if value in allowed:hits[value].append(c)
        for wl,wr in paired:
            for lc in hits.get(wl,[]):
                for rc in hits.get(wr,[]):
                    if 1<rc-lc<=12:
                        evidence[(lc,rc)].add((wl,wr))
    if not evidence:return None
    scores=sorted(((len(v),cols) for cols,v in evidence.items()),reverse=True)
    if scores[0][0]<2 or len(scores)>1 and scores[0][0]==scores[1][0]:return None
    lc,rc=scores[0][1]
    fields=defaultdict(list)
    for r in range(ar+1,limit+1):
        for label_col,side in ((lc,0),(rc,2)):
            cell=sh.cells.get((r,label_col))
            if not cell:continue
            key=canon(cell.value)
            if key not in allowed:continue
            next_limit=rc if side==0 else min(rc+8,16385)
            options=[sh.cells[(r,c)] for c in range(label_col+1,next_limit)
                     if (r,c) in sh.cells and str(sh.cells[(r,c)].value).strip()]
            # If multiple nonblank cells intervene, cannot establish one value.
            if len(options)!=1:continue
            fields[(side,key)].append(options[0])
    return fields,(lc,rc),limit


def compare(item,xl,match=None):
    result={'status':'unverified','compared_cells':0,'potential_differences':0,
      'comparisons':[],'differences':[],'source':None,'reason':'Not an eligible comparable table form','coverage':0}
    title=(item.get('table_identity') or {}).get('title') or ''
    if not _FORM_TITLE.fullmatch(canon(title)):return result
    rows=item.get('raw_vector_rows') or []
    if len(rows)<10:return result
    word,paired=_word_fields_adaptive(rows)
    if len(word)<8:
        result['reason']='Word form does not have enough independently separated label/value cells'
        return result
    candidates=list(_source_candidates(title,xl))
    if not candidates:
        result['reason']='Exact full Excel form title not found'
        return result
    distinctive={'veracity id','year built','address','city','state','price','price per acre',
                 'acres','no of units','rentable area','property rights','tax id','property name',
                 'property major type','property type','number of buildings','rentable area'}
    options=[]
    for candidate_sh,candidate_anc in candidates:
        found=_excel_fields(candidate_sh,candidate_anc,word,paired)
        if not found:continue
        candidate_fields,cols,last=found
        candidate_shared={(f['slot'],f['label']) for f in word if
                          len(candidate_fields.get((f['slot'],f['label']),[]))==1}
        signatures={v for _,v in candidate_shared}&distinctive
        if len(candidate_shared)<8 or len(signatures)<4:continue
        options.append((len(candidate_shared),len(signatures),candidate_sh,candidate_anc,candidate_fields,candidate_shared))
    if not options:
        result['reason']='No independently aligned two-sided Excel label/value form'
        return result
    options.sort(key=lambda z:(z[0],z[1]),reverse=True)
    if len(options)>1 and options[0][:2]==options[1][:2]:
        result['reason']='Multiple Excel exhibit titles have equal independent field evidence'
        return result
    _,_,sh,anc,fields,shared=options[0]
    comparisons=[]
    seen=set()
    for w in word:
        slot,name=w['slot'],w['label']
        if (slot,name) not in shared:continue
        e=fields[(slot,name)][0]
        if e.address in seen:continue
        seen.add(e.address)
        outcome=_compare_field(w['value'],e,name)
        # Tax parcel identifiers can exceed Excel's 15-digit numeric precision;
        # comparing Word's literal digits to cached scientific notation is unsafe.
        if name in {'tax id','tax parcel id','parcel number','tax parcel number'}:
            raw_word=str(w['value']).strip();raw_excel=str(e.value).strip()
            digits=re.sub(r'\D','',raw_word)
            if (e.kind=='n' and len(digits)>15) or re.search(r'\d[eE][+\-]\d',raw_excel):
                outcome={'status':'unverified','reason':'Long numeric identifier in Excel cannot be compared without precision loss'}
            elif outcome['status']=='potential_difference':
                a=canon(raw_word);b=canon(raw_excel)
                if len(a)>20 and (b.startswith(a) or a.startswith(b)):
                    outcome={'status':'unverified','reason':'Long identifier appears visually clipped in Word graphic'}
        # Clip-prone wrapped word values cannot constitute reliable differences.
        if w.get('wrapped') and outcome['status']=='potential_difference':
            outcome={'status':'unverified','reason':'Word graphic contains wrapped text; visual confirmation required'}
        comparisons.append({'word_row':w['row'],'word_column':w['fragment_column'],
           'word_value':w['value'],'excel_sheet':sh.name,'excel_cell':e.address,
           'excel_cached_value':e.value,'excel_has_formula':e.has_formula,
           'status':outcome['status'],'reason':outcome.get('reason',''),
           'word_page':None,'method':'unique_exact_form_title+two_sided_labels+source_values',
           'field_label':name})
    diff=[c for c in comparisons if c['status']=='potential_difference']
    checked=sum(c['status']!='unverified' for c in comparisons)
    if checked<8:
        result['reason']='Fewer than eight reliable field-value comparisons'
        return result
    return {'status':'candidate_differences' if diff else 'compared_subset_no_differences_UNVERIFIED',
      'compared_cells':checked,'potential_differences':len(diff),'comparisons':comparisons,
      'differences':diff,'source':{'sheet':sh.name,'anchor_cell':anc.address},
      'reason':'Unique exact title and independent two-column field labels; partial form review',
      'coverage':round(checked/max(1,len(word)),3)}
