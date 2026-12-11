"""Keystone Milestone 2: match Word table identity to Excel source candidates.

Read-only, offline. Does not execute Excel macros or compare numeric values.
"""
from __future__ import annotations
import argparse,csv,json,os,sys,traceback
from pathlib import Path
from excel_inventory_m2 import open_workbook
from table_matcher_m2 import build,review_template_rows,MAP_COLUMNS


def safe_csv(value):
    v='' if value is None else str(value)
    return "'"+v if v.lstrip().startswith(('=','+','-','@','\t','\r')) else v


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    source=ap.add_mutually_exclusive_group(required=True)
    source.add_argument('--word',type=Path,help='The original .doc or .docx (runs M1.2 extractor in memory)')
    source.add_argument('--word-json',type=Path,help='Prior Milestone 1.2 .tables.json result')
    ap.add_argument('--excel',type=Path,required=True,help='Excel .xlsx or .xlsm file')
    ap.add_argument('--out',type=Path,default=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Keystone'/'TableVerification'/'output')
    ap.add_argument('--manual-map',type=Path,default=None,help='Optional reviewer-confirmed table map bound to BOTH SHA256 hashes')
    args=ap.parse_args()
    if not args.excel.is_file():ap.error('Excel file not found')
    if args.word:
        if not args.word.is_file():ap.error('Word document not found')
        from extract_word_tables import extract
        print('Reading Word tables:',args.word.name,flush=True)
        word=extract(args.word)
        suffix=args.word.name
    else:
        if not args.word_json.is_file():ap.error('Word JSON not found')
        word=json.loads(args.word_json.read_text('utf-8'))
        suffix=word['document']['filename']
    print('Indexing Excel source:',args.excel.name,flush=True)
    xl=open_workbook(args.excel)
    result=build(word,xl,args.manual_map)
    args.out.mkdir(parents=True,exist_ok=True)
    stem=suffix+'.vs.'+args.excel.name
    mainpath=args.out/(stem+'.matches.json')
    mainpath.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    filepath=args.out/(stem+'.matches.csv')
    with filepath.open('w',encoding='utf-8-sig',newline='') as fh:
        wr=csv.writer(fh)
        wr.writerow(['extraction_id','word_title','status','excel_sheet','excel_title_cell',
                     'excel_search_window_NOT_table_range','confirmed_excel_range','evidence_strength',
                     'label_matches','candidate_count','word_page','confirmed_source','reason'])
        for m in result['matches']:
            sel=m['selected_source'] or {};p=m['candidate_sources'];loc=m.get('word_source_location') or {}
            wr.writerow([safe_csv(x) for x in (m['extraction_id'],m['word_title'],m['match_status'],sel.get('sheet'),
                        sel.get('anchor_cell'),sel.get('search_window'),sel.get('excel_range'),sel.get('evidence_strength'),
                        sel.get('header_label_match_count'),len(p),loc.get('physical_page'),
                        m['source_identity_confirmed'],m['reason'])])
    templ=args.out/(stem+'.source-map-template.csv')
    with templ.open('w',encoding='utf-8-sig',newline='') as fh:
        wr=csv.DictWriter(fh,fieldnames=MAP_COLUMNS);wr.writeheader()
        for row in review_template_rows(word,xl,result['matches']):wr.writerow({k:safe_csv(v) for k,v in row.items()})
    print(json.dumps(result['summary'],ensure_ascii=False),flush=True)
    print('Saved:',mainpath,filepath,templ,sep='\n  ',flush=True)
    print('No cells compared. No tables marked PASS.',flush=True)
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except (ValueError,OSError,KeyError,IndexError,RuntimeError,ImportError) as e:
        print('FAILED:',type(e).__name__,str(e),file=sys.stderr)
        sys.exit(1)
