"""Milestone 3 local Word-table ↔ Excel candidate cell verification (no PASS)."""
from __future__ import annotations
import argparse,csv,json,os,sys
from pathlib import Path
from excel_inventory_m2 import open_workbook
from table_matcher_m2 import build as match_tables
from table_verify_m3 import verify
from match_word_excel import safe_csv

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    src=ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--word',type=Path,help='Original .doc or .docx')
    src.add_argument('--word-json',type=Path,help='Existing Milestone 1.2 tables JSON (same document)')
    ap.add_argument('--excel',type=Path,required=True)
    ap.add_argument('--out',type=Path,default=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Keystone'/'TableVerification'/'output')
    ap.add_argument('--manual-map',type=Path,help='Optional independently reviewed Milestone 2 hash-bound source map')
    args=ap.parse_args()
    if args.word:
        if not args.word.is_file():ap.error('Word document not found')
        from extract_word_tables import extract
        print('Extracting Word tables:',args.word.name,flush=True)
        word=extract(args.word)
        stem=args.word.name
    else:
        if not args.word_json.is_file():ap.error('Word extraction JSON not found')
        word=json.loads(args.word_json.read_text('utf-8'))
        stem=word['document']['filename']
    if not args.excel.is_file():ap.error('Excel workbook not found')
    print('Reading cached Excel cells:',args.excel.name,flush=True)
    xl=open_workbook(args.excel)
    print('Identifying table sources before inspecting values...',flush=True)
    m2=match_tables(word,xl,args.manual_map)
    m3=verify(word,xl,m2)
    args.out.mkdir(parents=True,exist_ok=True)
    basename=stem+'.vs.'+args.excel.name
    full=args.out/(basename+'.verification.json')
    discrep=args.out/(basename+'.potential-differences.csv')
    coverage=args.out/(basename+'.coverage.csv')
    full.write_text(json.dumps(m3,indent=2,ensure_ascii=False),encoding='utf-8')
    with discrep.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['word_table_id','word_table','word_page_UNVERIFIED','word_find_hint','word_row','word_column',
                    'word_displayed_value','excel_sheet','excel_cell','excel_cached_value','excel_formula_cache',
                    'difference_type','certainty'])
        for t in m3['tables']:
            for c in t['comparisons']:
                if c['status']!='potential_difference':continue
                w.writerow([safe_csv(v) for v in (
                    t['extraction_id'],t['word_title'],c['word_page'],c['word_find_hint'],c['word_row'],c['word_column'],
                    c['word_value'],c['excel_sheet'],c['excel_cell'],c['excel_cached_value'],c['excel_has_formula'],
                    c.get('reason'),c['certainty'])])
    with coverage.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['word_table_id','word_title','source_match_status','comparison_status','excel_sheet',
                    'excel_header_span','excel_bounded_candidate_range_NOT_CERTIFIED','uniquely_matched_rows',
                    'cells_compared','potential_differences','unverified_cells','cached_formula_cells_compared','word_page','period_status','reason'])
        for t in m3['tables']:
            src=t.get('excel_source') or {}; bound=t.get('bounded_excel_candidate') or {};
            per=t.get('period_validation') or {};rows=t.get('row_alignment') or {}; loc=t.get('word_location') or {}
            w.writerow([safe_csv(v) for v in (t['extraction_id'],t['word_title'],t['match_status'],t['comparison_status'],
                       src.get('sheet'),bound.get('excel_header_span'),bound.get('excel_table_candidate_range'),
                       rows.get('uniquely_paired_rows'),t['compared_cells'],t['potential_differences'],t['unverified_cells'],
                       sum(bool(c.get('excel_has_formula')) for c in t['comparisons']), loc.get('physical_page'),per.get('status'),'; '.join(t['warnings']))])
    print(json.dumps(m3['summary'],ensure_ascii=False),flush=True)
    print('Saved:',full,discrep,coverage,sep='\n  ',flush=True)
    print('No global PASS: source rendering, Word page, clipped graphics and cached formulas remain unverified.',flush=True)
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except (ValueError,OSError,KeyError,IndexError,RuntimeError,ImportError,TypeError) as ex:
        print('FAILED:',type(ex).__name__,str(ex),file=sys.stderr)
        sys.exit(1)
