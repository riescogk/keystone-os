"""Run nine local Word/Excel pairs plus altered controls; NEVER ship raw client docs.

Checks candidate coverage and that actual changed cells are detected without any
value-driven change to Word-to-Excel source identities or aligned cell addresses.
"""
from __future__ import annotations
import argparse,csv,json,sys,time
from pathlib import Path
from extract_word_tables import extract
from excel_inventory_m2 import open_workbook
from table_matcher_m2 import build
from table_verify_m3 import verify
from regression_m2 import match_pairs, identity_map

CONTROLS={
    '26221':{('Rent Roll','AV57'),('Rent Roll','BA57'),('Rent Roll','BG57')},
    '26196':{('Rent Roll','AV59'),('Rent Roll','AX59')}
}

def addressed(result):
    return {(c['excel_sheet'],c['excel_cell']) for t in result['tables']
            for c in t['comparisons'] if c['status']=='potential_difference'}

def compared_keys(result):
    return {(t['extraction_id'],c['excel_sheet'],c['excel_cell'],c['word_row'],c['word_column'])
            for t in result['tables'] for c in t['comparisons']}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--folder',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    rows=[];fails=[]
    for doc,clean,badgroup in match_pairs(args.folder):
        t=time.monotonic();print('Checking',doc.name,flush=True)
        try:
            word=extract(doc);good_xl=open_workbook(clean)
            gm=build(word,good_xl);gv=verify(word,good_xl,gm)
            summary=gv['summary'];r={'report':doc.name,'workbook':clean.name,
                'word_table_candidates':summary['table_candidates'],
                'compared_cells_clean':summary['compared_cell_candidates'],
                'potential_differences_clean':summary['potential_differences'],
                'verified_pass_tables':summary['verified_pass_tables'],
                'control_workbooks_checked':0,'control_new_differences':0,
                'control_changed_cells_found':0,'control_mapping_invariant':True,
                'control_compared_cell_addresses_invariant':True,
                'elapsed_seconds':None}
            if not summary['table_candidates'] or r['verified_pass_tables']!=0:
                fails.append(f'{doc.name}: unexpected no tables or false PASS')
            for bad in badgroup:
                print('  altered control',bad.name,flush=True)
                bx=open_workbook(bad);bm=build(word,bx);bv=verify(word,bx,bm)
                r['control_workbooks_checked']+=1
                invariant=identity_map(gm)==identity_map(bm)
                comparisons_stable=compared_keys(gv)==compared_keys(bv)
                r['control_mapping_invariant'] &= invariant
                r['control_compared_cell_addresses_invariant'] &= comparisons_stable
                additions=addressed(bv)-addressed(gv)
                r['control_new_differences']+=len(additions)
                expected=CONTROLS.get(doc.name[:5],set())
                r['control_changed_cells_found']+=len(expected & additions)
                if not invariant:fails.append(doc.name+': identity changed on altered book')
                if not comparisons_stable:fails.append(doc.name+': comparison coverage changed on altered book')
                if not expected.issubset(additions):fails.append(doc.name+': missed known control addresses '+str(expected-additions))
            r['elapsed_seconds']=round(time.monotonic()-t,2)
            rows.append(r)
            print('  compared',r['compared_cells_clean'],'clean differences',r['potential_differences_clean'],
                  'new control differences',r['control_new_differences'],flush=True)
        except Exception as exc:
            fails.append(f'{doc.name}: {type(exc).__name__}: {exc}')
            print('  ERROR',type(exc).__name__,exc,flush=True)
    csvpath=args.out/'milestone3-regression-summary.csv'
    if rows:
        with csvpath.open('w',encoding='utf-8-sig',newline='') as f:
            wr=csv.DictWriter(f,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)
    print('Total pairs',len(rows),'controls',sum(r['control_workbooks_checked'] for r in rows),'failures',len(fails))
    for f in fails:print('FAIL:',f)
    print('Saved',csvpath)
    return int(bool(fails) or len(rows)!=9)
if __name__=='__main__':sys.exit(main())
