"""Keystone Smart Table Audit — read-only Word tables vs exact Excel cells.

M3.1 deterministic checks first. Optional AI evidence mapping reviews other tables;
Python re-reads source cells and tests displayed values. Never claim 100% coverage.
Run: python smart_review.py --word report.doc --excel model.xlsm --out resultdir
Optional: --ai --visual --max-ai-tables 150 [--word-pdf WordExport.pdf]
"""
from __future__ import annotations
import argparse, csv, datetime, html, json, os, tempfile, zipfile
from collections import Counter
from pathlib import Path
from extract_word_tables import extract
from excel_inventory_m2 import open_workbook
from table_matcher_m2 import build as identify
from table_verify_m3 import verify
from match_word_excel import safe_csv
from smart_ai_review import review_item, MODEL_DEFAULT
from strict_vector_review import compare as vector_compare
from matrix_grid_review import compare as matrix_compare
from detail_form_review import compare as detail_compare
from ranges_table_review import compare as ranges_compare
from form_table_review import compare as form_compare
from word_first_grid_compare import compare as word_grid_compare, _sheet_index as word_grid_index
from rendered_word_tables import read_rendered_tables, merge_word_tables
from smart_ai_review import word_fragments
from word_vision_inventory import inventory_pdf, merge_vision_candidates


def _report_csv(path:Path,rows:list[dict]):
    fields=['word_table_id','word_table','word_page_if_known','word_row','word_column_or_fragment',
            'word_value','excel_sheet','excel_cell','excel_cached_value','formula_cached','word_occurrence_count','word_occurrence_ids',
            'status','verification_method','reason']
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for row in rows:writer.writerow({k:safe_csv(row.get(k,'')) for k in fields})


def _flatten_difference(table:dict,c:dict,method:str)->dict:
    return {'word_table_id':table['extraction_id'],'word_table':table.get('word_title',''),
      'word_page_if_known':c.get('word_page'),'word_row':c.get('word_row'),
      'word_column_or_fragment':c.get('word_fragment_id') or c.get('word_column'),
      'word_value':c.get('word_value'), 'excel_sheet':c.get('excel_sheet'),
      'excel_cell':c.get('excel_cell'), 'excel_cached_value':c.get('excel_cached_value'),
      'formula_cached':c.get('excel_has_formula'), 'status':'POTENTIAL_DIFFERENCE',
      'verification_method':method,'reason':c.get('reason') or 'displayed value differs'}


def summary_html(report:dict)->str:
    """Self-contained offline results page (HTML-escaped; no remote JS)."""
    e=lambda x:html.escape(str(x if x is not None else '—'))
    s=report['summary']; diffs=report['differences'];tables=report['tables']
    status='Potential differences for review' if diffs else 'No differences found in checked cells'
    note='UNVERIFIED — this result does not certify the entire Word report or all Excel formulas.'
    trows=[]
    for t in tables:
        ai=t.get('ai_review') or {}
        strict=t.get('strict_review') or {}
        extra=ai.get('compared_cells',0)
        d=t.get('potential_differences',0)+strict.get('potential_differences',0)+ai.get('potential_differences',0)
        if ai.get('compared_cells'):
            reason=ai.get('reason','AI mapping is partial')
        elif strict.get('compared_cells'):
            reason=strict.get('reason','Structured table matching remains partial')
        else:
            reason='; '.join((t.get('warnings') or [])[:1])
            if strict.get('reason') and not reason:reason=strict['reason']
            if ai.get('reason'):reason+='; '+ai['reason']
        title=e(t.get('word_title',''))
        status_txt='Potential difference' if d else ('Partial review' if t.get('compared_cells',0)+strict.get('compared_cells',0)+extra else 'Not compared')
        src=t.get('excel_source') or strict.get('source') or ai.get('source') or {}
        trows.append('<tr>'+''.join(f'<td>{e(v)}</td>' for v in (
           title,t['extraction_id'],t.get('word_page'),src.get('sheet'),t.get('word_readable_fragments'),t.get('compared_cells',0),strict.get('compared_cells',0),extra,d,status_txt,reason[:190]))+'</tr>')
    detail_blocks=[]
    for t in tables:
        all_checks=list(t.get('comparisons') or []) + list((t.get('strict_review') or {}).get('comparisons') or []) + list((t.get('ai_review') or {}).get('comparisons') or [])
        if not all_checks:continue
        cellrows=[]
        for c in all_checks[:3000]:
            cellrows.append('<tr>'+''.join(f'<td>{e(v)}</td>' for v in (
                c.get('word_page') or t.get('word_page'), c.get('word_row'),
                c.get('word_column') or c.get('word_column_fragment') or c.get('word_fragment_id'),
                c.get('word_value'), c.get('excel_sheet'), c.get('excel_cell'),
                c.get('excel_cached_value'),c.get('status'),c.get('method'),
                'yes' if c.get('excel_has_formula') else 'no'))+'</tr>')
        detail_blocks.append('<details class="card" style="margin:12px 0"><summary><strong>'+e(t.get('word_title'))+'</strong> — '+e(len(all_checks))+' compared or unresolved cell records</summary>'
            '<div class="scroll" style="margin-top:12px"><table><thead><tr><th>Word page</th><th>Word row</th><th>Word col/fragment</th><th>Word value</th><th>Excel sheet</th><th>Excel cell</th><th>Excel value</th><th>Result</th><th>Method</th><th>Formula cache?</th></tr></thead><tbody>'+''.join(cellrows)+'</tbody></table></div></details>')
    drows=[]
    for c in diffs:
        drows.append('<tr>'+''.join(f'<td>{e(c.get(k))}</td>' for k in (
            'word_table','word_page_if_known','word_row','word_column_or_fragment','word_value',
            'excel_sheet','excel_cell','excel_cached_value','word_occurrence_count','verification_method'))+'</tr>')
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Keystone • Table Review</title><style>
:root{{--bg:#101a28;--paper:#ffffff;--muted:#64748b;--line:#dde5ef;--ink:#17243a;--blue:#0c528c;}}
*{{box-sizing:border-box}}body{{margin:0;background:#f4f7fb;color:var(--ink);font-family:Inter,'Segoe UI',Arial,sans-serif;line-height:1.5}}
header{{background:var(--bg);color:#fff;padding:28px max(26px,calc((100vw - 1180px)/2));}}header p{{margin:5px 0;color:#c6d0df}}
main{{max-width:1180px;padding:24px;margin:auto}}h1{{margin:0;font-size:27px;letter-spacing:-.02em}}h2{{margin:30px 0 10px;font-size:20px}}
.metric{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:13px;margin:15px 0}}
.card{{background:white;border:1px solid var(--line);border-radius:12px;padding:16px;box-shadow:0 2px 6px #1a2e4810}}
.card strong{{font-size:26px;display:block}}.card small{{font-size:12px;color:var(--muted)}}
.notice{{padding:15px;border:1px solid #d1dae5;background:#fff;border-radius:10px}}
table{{width:100%;border-collapse:collapse;background:white;font-size:12px;}}
th,td{{padding:9px 11px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;overflow-wrap:anywhere}}th{{background:#eaf0f8;font-size:11px;text-transform:uppercase;letter-spacing:.025em}}.scroll{{overflow-x:auto;border:1px solid var(--line);border-radius:10px}}
</style></head><body><header><h1>Keystone / Table Verification</h1><p>{e(report['word_filename'])}  vs  {e(report['excel_filename'])}</p></header><main>
<div class="notice"><strong>{e(status)}</strong><p>{e(note)}</p></div>
<div class="metric"><div class="card"><small>Deterministically checked</small><strong>{s['deterministic_cells']}</strong></div>
<div class="card"><small>Additional structured-table cells</small><strong>{s['structured_cells']}</strong></div><div class="card"><small>AI-reviewed candidate cells</small><strong>{s['ai_cells']}</strong></div>
<div class="card"><small>Potential differences</small><strong>{s['potential_differences']}</strong></div>
<div class="card"><small>Tables with any comparison</small><strong>{s['tables_compared']} / {s['table_candidates']}</strong></div></div>
<p><strong>Word-rendered scan:</strong> {e(s.get('Word_render_status'))}; {e(s.get('Word_visual_table_candidates'))} visible grid candidates. <strong>AI page scan:</strong> {e(s.get('AI_Word_vision_pages_scanned'))} pages scanned. A zero or unavailable scan does not establish absence of tables.</p>
<p>AI mappings are source-backed suggestions and independently compared against the Excel cached cell values. Unknown rows, imagery, formula freshness and unmatched tables are not considered passes.</p>
<h2>Potential differences</h2><div class="scroll"><table><thead><tr><th>Word table</th><th>Word page (if found)</th><th>Row</th><th>Col/fragment</th><th>Word displayed</th><th>Excel sheet</th><th>Excel cell</th><th>Excel cached</th><th>Word occurrences</th><th>Method</th></tr></thead><tbody>{''.join(drows) or '<tr><td colspan="10">None detected in checked cells. This is not a full-document pass.</td></tr>'}</tbody></table></div>
<h2>Cell-by-cell Word versus Excel evidence</h2><p>Expand a table to see the exact Word value against the exact Excel source cell. Use the downloadable CSV for all records. Source values from cached Excel formulas may be stale.</p>{''.join(detail_blocks) or '<p>No cells were safely comparable.</p>'}
<h2>Word-first table inventory and comparison</h2><p>These are table candidates recovered from the Word report before selecting any Excel table. Visual extraction can add rendered Word tables, but borderless and raster-only tables may still be missed. Readable fragments are <em>not</em> proof of complete table-cell recognition. Unmatched means NOT COMPARED.</p><div class="scroll"><table><thead><tr><th>Word table</th><th>Occurrence</th><th>Word page</th><th>Excel sheet</th><th>Readable Word fragments</th><th>Grid checks</th><th>Other checks</th><th>AI checks</th><th>Differences</th><th>Status</th><th>Why unverified</th></tr></thead><tbody>{''.join(trows)}</tbody></table></div>
<p><strong>Important limitations:</strong> {e(s['unresolved_word_objects'])} Word graphic objects remain unclassified (some may be photos); {e(s['formula_cache_cells'])} direct checks used Excel formula caches; no formula recalculation or macros run. Word physical pages are only shown where a visual source independently supports them.</p></main></body></html>'''


def run_review(word:Path,excel:Path,out:Path,*,ai:bool=False,visual:bool=False,render_word:bool=False,
               word_pdf:Path|None=None,model:str=MODEL_DEFAULT,max_ai_tables:int=150,max_ai_pages:int=180,
               progress=None)->dict:
    word=Path(word);excel=Path(excel);out=Path(out)
    if word.suffix.lower() not in ('.doc','.docx') or excel.suffix.lower() not in ('.xlsx','.xlsm'):
        raise ValueError('Expected .doc/.docx Word and .xlsx/.xlsm Excel source')
    if not word.is_file() or not excel.is_file():raise ValueError('Input file not found')
    log=progress or (lambda message:None)
    log('Reading Word table evidence')
    doc=extract(word)
    render_information={'status':'not_requested','rendered_table_candidates':0}
    vision_information={'status':'not_requested','new_vision_table_candidates':0}
    key=os.environ.get('OPENAI_API_KEY','').strip()
    rendered_source=None
    # Table geometry comes from WORD's own rendering (not Excel), on Windows
    # with Microsoft Word installed, or from a PDF exported from the same Word.
    # It does not read narrative or change either original source file.
    from word_visual import word_to_temp_pdf
    with tempfile.TemporaryDirectory(prefix='keystone-word-tables-') as renderdir:
        if render_word or (ai and key and visual):
            if word_pdf is not None and Path(word_pdf).is_file():
                rendered_source=Path(word_pdf)
                log('Using the supplied Word-exported PDF for visual TABLE extraction; Microsoft Word automation bypassed.')
            else:
                rendered_source=Path(renderdir)/'word-rendered.pdf'
                ok,message=word_to_temp_pdf(word,rendered_source)
                log(message)
                if not ok:
                    render_information={'status':'unavailable','reason':message}
                    rendered_source=None
            if rendered_source:
                if render_word:
                    try:
                        visual_tables,info=read_rendered_tables(rendered_source,word.stem)
                        doc,details=merge_word_tables(doc,visual_tables)
                        render_information={'status':'rendered',**info,**details}
                        log(f'Word-first rendered table scan: {info["rendered_table_candidates"]} visual grids; {details["linked_binary_visual_tables"]} linked to binary tables')
                    except (RuntimeError,ValueError,OSError) as exc:
                        render_information={'status':'unavailable','reason':str(exc)[:250]}
                        log('Word-rendered table scan unavailable: '+str(exc)[:190])
                if ai and key and visual:
                    # Explicit user opt-in: read the ACTUAL rendered Word pages
                    # to discover tables pasted as bitmaps, before any Excel
                    # source matching. AI sees Word pages only at this stage.
                    log('AI Word-first visual table inventory (external OpenAI API enabled by user)')
                    try:
                        candidates,vision_info=inventory_pdf(rendered_source,word.stem,
                            api_key=key,model=model,max_pages=max_ai_pages,progress=log)
                        doc,vis_merge=merge_vision_candidates(doc,candidates)
                        vision_information={'status':'scanned',**vision_info,**vis_merge}
                        log(f'Visual Word table scan: {vision_info["vision_table_candidates"]} candidates on {vision_info["pages_scanned"]} pages')
                    except (RuntimeError,ValueError,OSError) as exc:
                        vision_information={'status':'unavailable','reason':str(exc)[:250]}
                        log('AI Word visual inventory unavailable: '+str(exc)[:190])
        if ai and key and visual and not rendered_source:
            vision_information={'status':'unavailable','reason':'No Word-rendered PDF: cannot visually inspect pasted raster tables'}
        # PDF scanning occurs before any Excel source lookup. Temp PDF may
        # be removed after table text and shape geometry are extracted.
    log('Indexing Excel workbook and matching table identities')
    xl=open_workbook(excel)
    m2=identify(doc,xl)
    m3=verify(doc,xl,m2)
    source={a['extraction_id']:a for a in doc['tables']}
    word_index=word_grid_index(xl)
    matches={a['extraction_id']:a for a in m2['matches']}
    if ai and not key:log('AI is NOT running: OPENAI_API_KEY missing. Offline checks continue.')
    ai_requested=bool(ai)
    visuals=None;pdf_path=None
    from word_visual import VisualPages,word_to_temp_pdf
    with tempfile.TemporaryDirectory(prefix='keystone-visual-') as visualdir:
        if ai_requested and key and visual:
            if word_pdf is not None and Path(word_pdf).is_file():pdf_path=Path(word_pdf)
            else:
                pdf_path=Path(visualdir)/'WordReport.pdf'
                ok,msg=word_to_temp_pdf(word,pdf_path)
                log(msg)
                if not ok:pdf_path=None
            if pdf_path:
                try:visuals=VisualPages(pdf_path)
                except (ValueError,RuntimeError) as exc:log(str(exc))
        reviewed=0
        # Prioritize unchecked tables, then partially checked tables, but never
        # remove original deterministic results or silently skip Word candidates.
        ordered=sorted(m3['tables'], key=lambda t:(t['compared_cells']>0, t['compared_cells']))
        for t in ordered:
            item=source[t['extraction_id']]
            t['ai_review']=None
            t['strict_review']=None
            if not t['compared_cells']:
                t['strict_review']=vector_compare(item,xl,matches[t['extraction_id']])
                if not t['strict_review'].get('compared_cells'):
                    t['strict_review']=matrix_compare(item,xl,matches[t['extraction_id']])
                if not t['strict_review'].get('compared_cells'):
                    t['strict_review']=detail_compare(item,xl,matches[t['extraction_id']])
                if not t['strict_review'].get('compared_cells'):
                    t['strict_review']=ranges_compare(item,xl,matches[t['extraction_id']])
                if not t['strict_review'].get('compared_cells'):
                    t['strict_review']=form_compare(item,xl,matches[t['extraction_id']])
                if not t['strict_review'].get('compared_cells'):
                    t['strict_review']=word_grid_compare(item,xl,matches[t['extraction_id']],word_index)
            if not ai_requested or not key or reviewed>=max_ai_tables:continue
            frag_count=len((item.get('raw_vector_rows') or [])) or len((item.get('reconstructed_grid') or {}).get('rows') or [])
            if frag_count<2:continue
            # AI does not retrace fully compared results unless table currently has
            # no strong deterministic mapping; it concentrates on gaps.
            if t['compared_cells']+(t.get('strict_review') or {}).get('compared_cells',0)>=24:continue
            log(f'AI table review {reviewed+1}: {t.get("word_title","")[:50]}')
            img=visuals.locate(item) if visuals else []
            t['ai_review']=review_item(item,xl,matches[t['extraction_id']],api_key=key,model=model,images=img)
            reviewed+=1
        if visuals:visuals.close()
    # Restore original report order for Word-review readability.
    original={a['extraction_id']:i for i,a in enumerate(m3['tables'])}
    ordered.sort(key=lambda t:original[t['extraction_id']])
    for t in ordered:
        it=source[t['extraction_id']]
        t['word_page']=(it.get('source_location') or {}).get('physical_page')
        t['word_readable_fragments']=len(word_fragments(it))
        t['word_source_type']=it.get('type')
    discrepancies=[];formula_cells=0;ai_cells=0;structured_cells=0
    for t in ordered:
        for c in t.get('comparisons',[]):
            if c.get('excel_has_formula') and c.get('status')!='unverified':formula_cells+=1
            if c['status']=='potential_difference':discrepancies.append(_flatten_difference(t,c,'deterministic'))
        strict=t.get('strict_review') or {}
        structured_cells+=strict.get('compared_cells',0)
        for c in strict.get('comparisons',[]):
            if c.get('excel_has_formula') and c.get('status')!='unverified':formula_cells+=1
        for c in strict.get('differences',[]):
            discrepancies.append(_flatten_difference(t,c,c.get('method','structured table matching')))
        a=t.get('ai_review') or {}
        ai_cells+=a.get('compared_cells',0)
        for c in a.get('comparisons',[]):
            if c.get('excel_has_formula') and c.get('status')!='unverified':formula_cells+=1
        for c in a.get('differences',[]):
            # Avoid duplicate discrepancy addresses found by both passes.
            if any(d['word_table_id']==t['extraction_id'] and d['excel_cell']==c['excel_cell'] for d in discrepancies):continue
            discrepancies.append(_flatten_difference(t,c,'AI proposed / Python value checked'))
    # Repeated Word occurrences stay individually identified in per-table coverage,
    # while the overview groups identical source-cell discrepancies.
    grouped={}
    for d in discrepancies:
        sig=tuple(str(d.get(k,'')) for k in ('word_table','word_value','excel_sheet','excel_cell','excel_cached_value'))
        if sig not in grouped:
            d['word_occurrence_count']=0
            d['word_occurrence_ids']=[]
            grouped[sig]=d
        entry=grouped[sig]
        entry['word_occurrence_count']+=1
        entry['word_occurrence_ids'].append(d['word_table_id'])
    discrepancies=list(grouped.values())
    for d in discrepancies:d['word_occurrence_ids']='; '.join(d['word_occurrence_ids'])
    counts={'table_candidates':len(ordered),'tables_compared':sum(bool(t['compared_cells']+(t.get('strict_review') or {}).get('compared_cells',0)+(t.get('ai_review') or {}).get('compared_cells',0)) for t in ordered),
        'deterministic_cells':sum(t['compared_cells'] for t in ordered),'structured_cells':structured_cells,'ai_cells':ai_cells,
        'potential_differences':len(discrepancies),'difference_occurrences':sum(d['word_occurrence_count'] for d in discrepancies),
        'formula_cache_cells':formula_cells,
        'unresolved_word_objects':m3['summary'].get('unresolved_word_objects',0),
        'AI_requested':ai_requested,'AI_key_present':bool(key),'AI_tables_reviewed':reviewed,
        'AI_partial_or_unverified':sum(bool(t.get('ai_review')) and not (t.get('ai_review') or {}).get('mapping_complete') for t in ordered),
        'fully_certified_tables':0,
        'Word_render_status':render_information.get('status'),
        'Word_render_reason':render_information.get('reason',''),
        'Word_visual_table_candidates':render_information.get('rendered_table_candidates',0),
        'AI_Word_vision_tables':vision_information.get('vision_table_candidates',0),
        'AI_Word_vision_pages_scanned':vision_information.get('pages_scanned',0),
        'AI_Word_vision_pages_unscanned':vision_information.get('pages_not_scanned',0)}
    report={'schema':'keystone-smart-table-audit-v1','created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'word_filename':word.name,'excel_filename':excel.name,
         'word_sha256':doc['document']['sha256'],'excel_sha256':xl.sha256,
         'word_rendered_inventory':render_information,
         'vision_word_inventory':vision_information,
         'summary':counts,'differences':discrepancies,'tables':ordered,
         'warning':'NOT A FULL PASS: partial Word visual coverage; cached Excel formulas; unmatched and unclassified Word objects; AI suggestions are independently backchecked but not full certification.'}
    out.mkdir(parents=True,exist_ok=True)
    (out/'table_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    _report_csv(out/'potential_differences.csv',discrepancies)
    with (out/'cell_comparisons.csv').open('w',encoding='utf-8-sig',newline='') as f:
        cols=['word_table_id','word_table','word_page_if_known','word_row','word_col_or_fragment','word_value',
              'excel_sheet','excel_cell','excel_cached_value','result','method','formula_cache','reason']
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
        for t in ordered:
            combos=list(t.get('comparisons') or []) + list((t.get('strict_review') or {}).get('comparisons') or []) + list((t.get('ai_review') or {}).get('comparisons') or [])
            for c in combos:
                record=dict(word_table_id=t['extraction_id'],word_table=t.get('word_title'),
                  word_page_if_known=c.get('word_page') or t.get('word_page'),word_row=c.get('word_row'),
                  word_col_or_fragment=c.get('word_column') or c.get('word_column_fragment') or c.get('word_fragment_id'),
                  word_value=c.get('word_value'),excel_sheet=c.get('excel_sheet'),excel_cell=c.get('excel_cell'),
                  excel_cached_value=c.get('excel_cached_value'),result=c.get('status'),
                  method=c.get('method') or 'deterministic',formula_cache=c.get('excel_has_formula'),reason=c.get('reason'))
                w.writerow({k:safe_csv(v) for k,v in record.items()})
    cover=[]
    for t in ordered:
        a=t.get('ai_review') or {}
        strict=t.get('strict_review') or {}
        cover.append({'table_id':t['extraction_id'],'word_title':t.get('word_title'),
         'word_page':t.get('word_page'),'word_source_type':t.get('word_source_type'),
         'word_readable_fragments':t.get('word_readable_fragments'),
         'matched_excel_sheet':(t.get('excel_source') or strict.get('source') or a.get('source') or {}).get('sheet'),
         'deterministic_cells':t['compared_cells'],'structured_cells':strict.get('compared_cells',0),'AI_cells':a.get('compared_cells',0),
         'potential_differences':t['potential_differences']+strict.get('potential_differences',0)+a.get('potential_differences',0),
         'mapping_coverage_estimate':a.get('coverage'),
         'overall_status':'DIFFERENCES_FOR_REVIEW' if t['potential_differences']+strict.get('potential_differences',0)+a.get('potential_differences',0) else ('PARTIAL_UNVERIFIED' if t['compared_cells']+strict.get('compared_cells',0)+a.get('compared_cells',0) else 'NOT_COMPARED'),
         'notes':(strict.get('reason') if strict.get('compared_cells') else '; '.join((t.get('warnings') or [])[:1]))+'; '+a.get('reason','')})
    with (out/'table_coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=list(cover[0]) if cover else ['table_id','word_title','matched_excel_sheet','deterministic_cells','structured_cells','AI_cells','potential_differences','mapping_coverage_estimate','overall_status','notes']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for c in cover:writer.writerow({k:safe_csv(v) for k,v in c.items()})
    # The inventory is WORD-first: every recovered table candidate is listed,
    # including ones that have no Excel source and received zero checks.
    with (out/'word_table_inventory.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['word_table_id','word_title','source_type','word_page_if_known','readable_word_fragments',
                'excel_sheet_if_matched','cells_compared','potential_differences','review_status','reason_unverified']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for t in ordered:
            a=t.get('ai_review') or {};st=t.get('strict_review') or {}
            n=t['compared_cells']+st.get('compared_cells',0)+a.get('compared_cells',0)
            src=t.get('excel_source') or st.get('source') or a.get('source') or {}
            row=dict(word_table_id=t['extraction_id'],word_title=t['word_title'],
                     source_type=t['word_source_type'],word_page_if_known=t['word_page'],
                     readable_word_fragments=t['word_readable_fragments'],
                     excel_sheet_if_matched=src.get('sheet'),cells_compared=n,
                     potential_differences=t['potential_differences']+st.get('potential_differences',0)+a.get('potential_differences',0),
                     review_status='PARTIAL' if n else 'NOT_COMPARED',
                     reason_unverified=(st.get('reason') if n else '; '.join(t.get('warnings') or [])[:360]))
            w.writerow({k:safe_csv(v) for k,v in row.items()})
    # Images are NOT silently treated as tables or photos. Each uncertain
    # graphic is traceable to the original Word extractor object ID.
    with (out/'unclassified_word_objects.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['word_object_id','type','classification','source_byte_or_xml_part','why_unclassified']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for o in doc.get('unresolved_items') or []:
            w.writerow({k:safe_csv(v) for k,v in dict(
                word_object_id=o.get('extraction_id'),type=o.get('type'),
                classification=o.get('table_classification'),
                source_byte_or_xml_part=o.get('source_location') or o.get('stream_byte_offset'),
                why_unclassified=o.get('reason')).items()})
    (out/'table_audit.html').write_text(summary_html(report),encoding='utf8')
    with zipfile.ZipFile(out/'download_results.zip','w',zipfile.ZIP_DEFLATED) as z:
        for filename in ('table_audit.json','potential_differences.csv','cell_comparisons.csv','table_coverage.csv','word_table_inventory.csv','unclassified_word_objects.csv','table_audit.html'):
            z.write(out/filename,filename)
    log('Done: '+str(counts))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--word',type=Path,required=True);p.add_argument('--excel',type=Path,required=True)
    p.add_argument('--out',type=Path,default=Path.home()/'Keystone'/'TableReview')
    p.add_argument('--ai',action='store_true',help='Send Word table excerpts and Excel snippets to OpenAI')
    p.add_argument('--visual',action='store_true',help='Send rendered Word table page snippets to AI when available')
    p.add_argument('--render-word',action='store_true',help='Extract visual Word table grids from a PDF rendered by Microsoft Word (recommended on Windows; PyMuPDF needed)')
    p.add_argument('--word-pdf',type=Path,help='Optional PDF exported from same Word report for visual review')
    p.add_argument('--model',default=os.environ.get('TABLE_AUDIT_MODEL',MODEL_DEFAULT))
    p.add_argument('--max-ai-tables',type=int,default=150)
    p.add_argument('--max-ai-pages',type=int,default=180,help='Maximum Word pages sent to opt-in AI visual table recognition')
    a=p.parse_args()
    r=run_review(a.word,a.excel,a.out,ai=a.ai,visual=a.visual,word_pdf=a.word_pdf,
                 model=a.model,max_ai_tables=a.max_ai_tables,max_ai_pages=a.max_ai_pages,render_word=a.render_word,progress=lambda m:print(m,flush=True))
    print(json.dumps(r['summary'],indent=2))
    print('Files:',a.out/'download_results.zip')

if __name__=='__main__':main()
