"""M1.2 Word source-locator evidence and optional *manual* pagination.

Binary DOC does not guarantee physical-page reconstruction without rendering.
No page value is ever inferred from explicit breaks, object order, or stale
metadata. A reviewer may optionally supply a checked page map. Page-map
confirmation is location evidence only; NOT Excel source verification.
"""
from __future__ import annotations
import csv
import re
from pathlib import Path


def _one_line(s: str) -> str:
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def _search_phrase(item: dict) -> str:
    # Titles may be absent from Word body when the table is an EMF graphic.
    title=_one_line(item.get('table_identity',{}).get('title',''))
    if item.get('type')=='vector':
        if len(title)>100 or len(title)<7:return ''
        return title
    # Use a distinctive cell or direct row label for native tables.
    for row in item.get('reconstructed_grid',{}).get('rows',[]):
        cells=row.get('cells',[]) if isinstance(row,dict) else row
        for c in cells:
            phrase=_one_line(c.get('raw_display_text',''))
            if 9<=len(phrase)<=90 and not re.fullmatch(r'[\d\s,.$()%+-]+',phrase):
                return phrase
    return ''


def add_word_find_evidence(doc:dict,raw:str=''):
    for item in doc.get('occurrences',[]):
        if item.get('table_classification') not in ('data_table_candidate','needs_review'):continue
        loc=item.setdefault('source_location',{})
        loc['word_find_hint']=None
        loc['word_find_status']='unavailable'
        phrase=_search_phrase(item)
        if not phrase:continue
        loc['word_find_hint']=phrase
        if raw:
            # Distinct long titles are good manual search candidates, but do not
            # prove shape anchor or page; character positions remain separate.
            occurrences=len(re.findall(re.escape(phrase),raw,re.I))
            loc['word_find_status']='unique_main_document_text' if occurrences==1 else ('repeated_main_document_text' if occurrences>1 else 'graphic_only_not_in_main_text')
        else:
            loc['word_find_status']='not_tested'
        loc['word_find_warning']='Word Ctrl+F hint only. Not an established drawing anchor or exact page.'
    return doc


def page_map_rows(doc:dict):
    h=doc.get('document',{}).get('sha256','')
    for item in doc.get('tables',[]):
        loc=item.get('source_location',{})
        gr=item.get('reconstructed_grid') or {}
        yield {'extraction_id':item['extraction_id'],'source_sha256':h,
               'table_title':_one_line(item.get('table_identity',{}).get('title','')),
               'word_find_hint':loc.get('word_find_hint') or '',
               'physical_page':'','printed_page':'','evidence_note':'',
               'row_count_hint':gr.get('row_count_hint',''),
               'column_count_hint':gr.get('column_count_hint','')}

PAGE_COLUMNS=['extraction_id','source_sha256','table_title','word_find_hint','physical_page','printed_page','evidence_note','row_count_hint','column_count_hint']


def read_page_map(path:Path,doc:dict) -> list[str]:
    """Apply only explicit, SHA-bound reviewer-confirmed physical page numbers.

    Invalid/mismatched entries are rejected with warnings, never guessed.
    """
    errors=[]
    expected=doc['document']['sha256']
    target={t['extraction_id']:t for t in doc.get('tables',[])}
    used=set()
    with path.open('r',encoding='utf-8-sig',newline='') as fh:
        reader=csv.DictReader(fh)
        required={'extraction_id','source_sha256','physical_page','evidence_note'}
        if not required.issubset(reader.fieldnames or []):
            return ['Page map ignored: missing columns: '+', '.join(sorted(required-set(reader.fieldnames or [])))]
        for linenum,row in enumerate(reader,2):
            raw_page=(row.get('physical_page') or '').strip()
            if not raw_page:continue
            eid=(row.get('extraction_id') or '').strip()
            if eid not in target:errors.append(f'Page map row {linenum}: unknown table id');continue
            if eid in used:errors.append(f'Page map row {linenum}: duplicate table id');continue
            if (row.get('source_sha256') or '').strip()!=expected:
                errors.append(f'Page map row {linenum}: SHA256 does not match the input document');continue
            if not raw_page.isdigit() or not (1<=int(raw_page)<=10000):
                errors.append(f'Page map row {linenum}: physical_page must be 1..10000');continue
            note=_one_line(row.get('evidence_note') or '')
            if len(note)<10:
                errors.append(f'Page map row {linenum}: describe how the page was checked (10+ characters)');continue
            printed=(row.get('printed_page') or '').strip()
            if len(printed)>60:errors.append(f'Page map row {linenum}: printed page label too long');continue
            it=target[eid];loc=it['source_location']
            loc['physical_page']=int(raw_page)
            loc['printed_page']=printed or None
            loc['page_number_status']='manual_confirmation_with_document_hash'
            loc['page_evidence_note']=note
            loc['page_reference_source']=path.name
            loc['page_location_confirmed']=True
            it['location_verified']=True
            used.add(eid)
    doc['summary']['page_verified_tables']=len(used)
    doc['summary']['page_map_rejected_entries']=len(errors)
    if errors: doc.setdefault('warnings',[]).extend(errors)
    return errors
