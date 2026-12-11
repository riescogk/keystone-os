"""Find actual visible Word tables in a Word-exported PDF, no LibreOffice.

The PDF is a temporary *rendering of the uploaded Word report*, not a
replacement source supplied by a third party. PyMuPDF detects PDF drawing
rules and assigns actual visual grid cells. This supplements embedded Word
vector and native table parsing; it cannot see borderless or raster-only grids.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import re
from table_analysis import extraction_identity
from excel_inventory_m2 import canon


def _cells_from_extraction(rows):
    cleaned=[]
    for row in rows:
        if not isinstance(row,(list,tuple)):continue
        cleaned.append([str(v or '').strip().replace('\n',' ') for v in row])
    return cleaned


def table_signature(rows:list[list[str]])->tuple:
    """Content signature for one displayed table occurrence; not an ID."""
    content=[canon(v) for row in rows for v in row if canon(v)]
    return tuple(content[:30]) if len(content)>=6 else ()


def _preceding_heading(page,bbox):
    """Nearest reasonable text line directly above the table, if any."""
    x0,y0,x1,y1=bbox; candidates=[]
    for block in page.get_text('dict').get('blocks',[]):
        if 'lines' not in block:continue
        for line in block['lines']:
            lx0,ly0,lx1,ly1=line['bbox']
            if ly1>y0+2 or y0-ly1>62 or lx1<x0-55 or lx0>x1+30:continue
            phrase=' '.join(span.get('text','') for span in line.get('spans',[])).strip()
            if not 5<=len(phrase)<=105 or len(phrase.split())>17:continue
            if phrase.lower().startswith(('page ', 'veracity valuation')):continue
            candidates.append((y0-ly1,-len(phrase),phrase))
    return sorted(candidates)[0][2] if candidates else ''


def read_rendered_tables(pdf_path:Path, word_stem:str, *, max_pages:int=500)->tuple[list[dict],dict]:
    try:import fitz
    except ImportError as ex:raise RuntimeError('Install PyMuPDF for rendered Word tables: pip install pymupdf') from ex
    results=[];errors=[];seen=set(); table_count=0
    with fitz.open(str(pdf_path)) as pdf:
        if len(pdf)>max_pages:raise ValueError('Rendered Word report exceeds page safety limit')
        for page_idx,page in enumerate(pdf):
            try:
                groups=page.find_tables(strategy='lines_strict').tables
            except Exception as ex:
                errors.append(f'Page {page_idx+1}: {str(ex)[:120]}');continue
            for tbl in groups:
                try:rows=_cells_from_extraction(tbl.extract())
                except Exception:continue
                if len(rows)<2 or max(map(len,rows),default=0)<2:continue
                nonblank=sum(bool(c) for row in rows for c in row)
                if nonblank<5:continue
                bbox=tuple(round(float(v),2) for v in tbl.bbox)
                k=(page_idx,bbox)
                if k in seen:continue
                seen.add(k)
                title=_preceding_heading(page,bbox)
                first=next((' '.join(c for c in row if c)[:130] for row in rows[:2] if any(row)), '')
                # Many Excel-origin Word tables contain a merged title row.
                # It is more reliable than surrounding narrative text.
                first_row=[v for v in rows[0] if v]
                if len(first_row)==1 and len(canon(first_row[0]))>=6 and any(x.isalpha() for x in first_row[0]):
                    title=first_row[0]
                elif not title or title.lower().startswith(('the following','below is','as shown')):
                    title=first
                table_count+=1
                grid=[[{'row_index':ri,'column_index':ci,'raw_display_text':value}
                       for ci,value in enumerate(row,1) if value]
                      for ri,row in enumerate(rows,1)]
                results.append({'extraction_id':f'{word_stem}-VISUAL-{table_count:04d}',
                    'type':'word_rendered_pdf_table',
                    'status':'visually_rendered_not_independently_certified',
                    'table_classification':'data_table_candidate',
                    'table_identity':extraction_identity(title,rows[0] if rows else []),
                    'reconstructed_grid':{
                        'status':'pdf_rendered_grid','rows':grid,
                        'row_count_hint':len(rows),'column_count_hint':max(map(len,rows)),
                        'boundary_confidence':'detected_from_Word_rendered_drawing_rules',
                        'warning':'PyMuPDF border detection; verify merged/borderless cells visually'},
                    'source_location':{'source_stream':'Word_exported_PDF',
                        'physical_page':page_idx+1,'printed_page':None,
                        'page_number_status':'word_rendered_pdf_page',
                        'page_bbox_points':bbox},
                    'visual_signature':table_signature(rows),
                    'raw_visible_cells':nonblank,
                    'reason':'Table geometry derived from visual Word PDF drawing strokes. Not derived from Excel values.'})
    return results,{'rendered_page_count':page_idx+1 if 'page_idx' in locals() else 0,
        'rendered_table_candidates':len(results),'rendered_extraction_errors':errors[:25]}


def merge_word_tables(doc:dict,visual:list[dict])->tuple[dict,dict]:
    """Word-first inventory: prefer actual rendered grid for one-to-one duplicates.

    Never dedupe repeated Word tables, or title-only matches. A match requires a
    unique identical set of >=6 displayed cells. If uncertain, keep both and
    mark them as independent occurrences rather than claiming an equivalence.
    """
    existing=list(doc.get('tables') or [])
    indexes={}
    for old in existing:
        rows=old.get('raw_vector_rows') or []
        if rows:
            vals=[[str(c.get('text','')) for c in row] for row in rows]
        else:
            rows=(old.get('reconstructed_grid') or {}).get('rows') or []
            vals=[]
            for row in rows:
                if isinstance(row,dict):row=row.get('cells') or []
                vals.append([str(c.get('raw_display_text') or c.get('raw_text') or '') for c in row])
        sig=table_signature(vals)
        if sig:indexes.setdefault(sig,[]).append(old)
    removed=set();unmatched=[];merged=0
    for new in visual:
        signature=new.get('visual_signature')
        candidates=[c for c in indexes.get(signature,[]) if c['extraction_id'] not in removed]
        if len(candidates)==1 and len(indexes[signature])==1:
            old=candidates[0]; removed.add(old['extraction_id']); merged+=1
            new['linked_word_binary_extraction_id']=old['extraction_id']
            # Keep Word graphic title when the visual heading is generic.
            prev=(old.get('table_identity') or {}).get('title') or ''
            now=(new.get('table_identity') or {}).get('title') or ''
            if len(canon(prev))>len(canon(now)) and len(canon(prev))>=7:
                new['table_identity']['title']=prev
            new['word_graphic_evidence']=old.get('source_location')
        unmatched.append(new)
    doc=dict(doc)
    doc['tables']=[item for item in existing if item['extraction_id'] not in removed]+unmatched
    doc['visual_table_evidence']={'rendered_tables':len(visual),
        'linked_binary_visual_tables':merged,
        'additional_visual_table_candidates':len(visual)-merged,
        'total_word_candidates_after_render':len(doc['tables'])}
    return doc,doc['visual_table_evidence']
