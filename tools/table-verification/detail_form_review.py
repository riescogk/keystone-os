"""Conservative 2-up label/value appraisal comparable exhibit mapping.

Works with Word EMF rows (left label/value and right label/value) and the
corresponding named Excel exhibit. Selects source *only* from unique exact
full exhibit title plus multiple matching field labels; never chooses by values.
Wrapped/clipped text and missing cells remain unverified.
"""
from __future__ import annotations
import datetime
import re
from collections import defaultdict
from excel_inventory_m2 import canon,point
from strict_vector_review import _stable_compare
from table_verify_m3 import _numeric

_TITLE=re.compile(r'^land comparable\s+(\d+)$',re.I)
_SKIP_LABELS={'transaction','site','sale comments'}
# Require distinctive labels found on both sides of the two-column exhibit.
_SIGNATURE={'address','city','state','date','price','price per acre','acres','land sf','zoning'}


def _word_fields(rows):
    """Pair the left/right fields by spatial layout, without trusting values."""
    parsed=[]
    for n,row in enumerate(rows[1:],start=2):
        vals=sorted((x for x in row if str(x.get('text','')).strip()),key=lambda f:f.get('x',0))
        if not vals:continue
        if any(canon(f['text']) in _SKIP_LABELS for f in vals):continue
        slots=defaultdict(list)
        for f in vals:
            x=f.get('x')
            if not isinstance(x,(int,float)):continue
            slot=0 if x<83 else (1 if x<285 else (2 if x<453 else 3))
            slots[slot].append(str(f['text']).strip())
        for labelslot,valueslot in [(0,1),(2,3)]:
            labels=slots.get(labelslot,[])
            values=slots.get(valueslot,[])
            if len(labels)==1 and len(values)==1:
                name=canon(labels[0])
                if name and name not in _SKIP_LABELS:
                    parsed.append({'row':n,'label':name,'value':values[0],
                        'slot':labelslot,'fragment_column':valueslot+1})
            # If only a continuation fragment exists, append to the last
            # *same-side* field, but never use a line as proof of a new cell.
            elif not labels and len(values)==1:
                for prev in reversed(parsed):
                    if prev['slot']==labelslot and n-prev['row']<=3:
                        prev['value']+=' '+values[0]
                        prev['wrapped']=True
                        break
    return parsed


def _excel_fields(sh,anchor_row,anchor_col):
    """Find labeled Excel fields within just one complete named exhibit."""
    # Next comparable title ends the current block. A hard upper bound also
    # prevents accidental mapping to adjacent template sections.
    last=anchor_row+75
    for r in range(anchor_row+1,last+1):
        c=sh.cells.get((r,anchor_col))
        if c and _TITLE.fullmatch(canon(c.value)):
            last=r-1
            break
    fields=defaultdict(list)
    for r in range(anchor_row+1,last+1):
        for c in (anchor_col,anchor_col+2):
            label=sh.cells.get((r,c))
            if not label:continue
            name=canon(label.value)
            if not name or name in _SKIP_LABELS:continue
            value=sh.cells.get((r,c+1))
            if value and value.value is not None and str(value.value).strip():
                fields[name].append(value)
    return fields


def _compare_field(wv,cell,label):
    if label=='date' and re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}',wv.strip()):
        try:
            # Cached Excel dates can be raw serial numbers. Excel's epoch
            # correction for the fabricated 1900 leap day is built into 1899-12-30.
            e=datetime.date(1899,12,30)+datetime.timedelta(days=float(cell.value))
            m,d,y=map(int,wv.split('/'))
            return {'status':'equal_date' if e==datetime.date(y,m,d) else 'potential_difference',
                'reason':'Word date vs Excel stored date serial'}
        except (ValueError,TypeError,OverflowError):pass
    if label in {'zip','tax id'}:
        # IDs are not measurements; compare as identifiers, not rounded numbers.
        eq=canon(wv)==canon(cell.value)
        return {'status':'equal_text' if eq else 'potential_difference','reason':'identifier comparison'}
    o=_stable_compare(wv,cell)
    # A Word vector cell may have been visibly cropped before the final word.
    # This is NOT proof that the remaining text agrees; flag as unresolved.
    if o['status']=='potential_difference' and _numeric(wv) is None:
        a=canon(wv);b=canon(cell.value)
        if len(a)>=12 and b.startswith(a+' '):
            return {'status':'unverified','reason':'Word graphic may clip trailing text; inspect this field visually'}
    # Long wrapped vector fragments are not visually certified as complete.
    if o['status']=='potential_difference' and _numeric(wv) is None:
        l=canon(wv);r=canon(cell.value)
        if len(l)>36 and (l in r or r in l):
            return {'status':'unverified','reason':'potentially wrapped or clipped Word graphic cell'}
    return o


def compare(item,xl,match):
    result={'status':'unverified','compared_cells':0,'potential_differences':0,
        'comparisons':[],'differences':[],'source':None,'reason':'Not an eligible 2-up comparable form','coverage':0}
    title=(item.get('table_identity') or {}).get('title') or ''
    if not _TITLE.fullmatch(canon(title)):return result
    rows=item.get('raw_vector_rows') or []
    if len(rows)<8:return result
    word=_word_fields(rows)
    if len(word)<8:
        result['reason']='Word comparable fields could not be separated safely'
        return result
    sources=[match.get('selected_source') or {}]+(match.get('candidate_sources') or [])
    options=[];seen=set()
    for s in sources:
        sh=s.get('sheet');anc=s.get('anchor_cell')
        if not sh or not anc or (sh,anc) in seen:continue
        seen.add((sh,anc));sheet=xl.sheet_by_name(sh)
        if sheet is None or sheet.state!='visible':continue
        ar,ac=point(anc)
        label=sheet.cells.get((ar,ac))
        if not label or canon(label.value)!=canon(title):continue
        # Unique exact title within sheet, not generic 'Comparable 1'.
        exact=[c for c in sheet.label_cells if canon(c.value)==canon(title)]
        if len(exact)!=1 or exact[0].address!=anc:continue
        fields=_excel_fields(sheet,ar,ac)
        word_labels={f['label'] for f in word}
        shared={f for f in word_labels if len(fields.get(f,()))==1}
        if len(shared)<8 or len(shared&_SIGNATURE)<4:continue
        options.append((len(shared),len(shared&_SIGNATURE),sheet,anc,fields))
    if not options:
        result['reason']='No unique exact-title source with matching two-sided field labels'
        return result
    options.sort(key=lambda x:(x[0],x[1]),reverse=True)
    if len(options)>1 and options[0][:2]==options[1][:2]:
        result['reason']='Multiple comparable exhibits have equally strong label evidence'
        return result
    _,_,sheet,anc,fields=options[0]
    comps=[]
    for field in word:
        label=field['label']
        if len(fields.get(label,[]))!=1:continue
        cell=fields[label][0]
        outcome=_compare_field(field['value'],cell,label)
        # Some labels contain multi-line very long legal descriptions. Word
        # source only carries visible graphic text, so do not guess completions.
        if label=='legal description' or (field.get('wrapped') and len(field['value'])>100):
            if outcome['status']=='potential_difference':
                outcome={'status':'unverified','reason':'Wrapped legal/text field not visually certified'}
        comps.append({'word_row':field['row'],'word_column':field['fragment_column'],
            'word_value':field['value'],'excel_sheet':sheet.name,
            'excel_cell':cell.address,'excel_cached_value':cell.value,
            'excel_has_formula':cell.has_formula,'status':outcome['status'],
            'reason':outcome.get('reason',''),'word_page':None,
            'method':'exact_named_exhibit+two_sided_field_labels+Excel_display_precision',
            'field_label':label})
    diffs=[c for c in comps if c['status']=='potential_difference']
    checked=sum(c['status']!='unverified' for c in comps)
    return {'status':'candidate_differences' if diffs else 'compared_subset_no_differences_UNVERIFIED',
        'compared_cells':checked,'potential_differences':len(diffs),'comparisons':comps,
        'differences':diffs,'source':{'sheet':sheet.name,'anchor_cell':anc},
        'reason':'Unique exact exhibit title + two-sided labels; text clipping and unshown fields remain unverified',
        'coverage':round(checked/max(1,len(word)),3)}
