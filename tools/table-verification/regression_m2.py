"""Optional real-client fixture regression, read-only; requires locally held test documents.

Does not ship fixture documents or write them to Git. Intended for internal validation.
"""
from __future__ import annotations
import argparse,csv,json,re,sys,time
from pathlib import Path
from collections import Counter
from extract_word_tables import extract
from excel_inventory_m2 import open_workbook
from table_matcher_m2 import build

PREFIXES=['25124','25181','25203','25211','26112','26177','26186','26196','26221']

def match_pairs(folder:Path):
    available=[p for p in folder.iterdir() if p.is_file()]
    for prefix in PREFIXES:
        words=[p for p in available if p.name.startswith(prefix) and p.suffix.lower() in ('.doc','.docx')]
        good=[p for p in available if p.name.startswith(prefix) and p.suffix.lower() in ('.xlsm','.xlsx') and not any(x in p.stem.lower() for x in ('_bad','-bad','bad_test'))]
        bad=[p for p in available if p.name.startswith(prefix) and p.suffix.lower() in ('.xlsm','.xlsx') and any(x in p.stem.lower() for x in ('_bad','-bad','bad_test'))]
        if len(words)!=1 or len(good)!=1:
            print('SKIP',prefix, 'expected one Word and one clean workbook; found',len(words),len(good),flush=True)
            continue
        yield words[0],good[0],bad

def identity_map(doc:dict):
    return {m['extraction_id']:(m['match_status'], (m['selected_source'] or {}).get('sheet'), (m['selected_source'] or {}).get('anchor_cell')) for m in doc['matches']}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--folder',type=Path,required=True)
    ap.add_argument('--out',type=Path,default=Path.home()/'keystone-m2-regression-output')
    args=ap.parse_args()
    if not args.folder.is_dir():ap.error('Folder not found')
    args.out.mkdir(parents=True,exist_ok=True)
    rows=[];failed=0
    for word_path,good_path,bad_paths in match_pairs(args.folder):
        t=time.monotonic()
        print('Checking:',word_path.name,'vs',good_path.name,flush=True)
        try:
            word=extract(word_path)
            xl=open_workbook(good_path)
            result=build(word,xl)
            clean_map=identity_map(result)
            row={'report':word_path.name,'workbook':good_path.name,'table_candidates':len(result['matches']),
                 'strong':result['summary']['match_statuses'].get('strong_identity_candidate',0),
                 'tentative':result['summary']['match_statuses'].get('tentative_candidate',0),
                 'ambiguous':result['summary']['match_statuses'].get('ambiguous_candidates',0),
                 'unmatched':result['summary']['match_statuses'].get('unmatched',0),
                 'unresolved_word_objects':result['summary']['word_unresolved_objects'],
                 'control_workbooks_checked':0,'invariant_mapping':True,'seconds':None}
            for bad_path in bad_paths:
                print('  Checking altered-workbook control:',bad_path.name,flush=True)
                changed=build(word,open_workbook(bad_path))
                row['control_workbooks_checked']+=1
                if identity_map(changed)!=clean_map:
                    row['invariant_mapping']=False
                    print('  WARNING: candidate identity changed in altered-workbook control!',flush=True)
                    failed+=1
            row['seconds']=round(time.monotonic()-t,2)
            rows.append(row)
            print('  ',{k:v for k,v in row.items() if k in ('strong','tentative','ambiguous','unmatched','unresolved_word_objects','invariant_mapping')},flush=True)
        except Exception as exc:
            failed+=1;print('  FAILED:',type(exc).__name__,str(exc),file=sys.stderr,flush=True)
    summary=args.out/'milestone2-regression-summary.csv'
    if rows:
        with summary.open('w',newline='',encoding='utf-8-sig') as f:
            wr=csv.DictWriter(f,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)
    print('Reports:',len(rows),'failures:',failed,'file:',summary,flush=True)
    return int(bool(failed) or len(rows)!=len(PREFIXES))

if __name__=='__main__':sys.exit(main())
