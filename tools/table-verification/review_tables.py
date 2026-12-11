"""Print compact Milestone 1.2 table-extraction summaries (offline)."""
import argparse
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('result_json',type=Path,help='*.tables.json from extractor')
    args=p.parse_args()
    doc=json.loads(args.result_json.read_text(encoding='utf-8'))
    print('Document:',doc['document']['filename'])
    print('Candidate data tables:',doc['summary']['data_table_candidates'])
    print('Unresolved objects:',doc['summary']['unresolved_items'])
    print('Manually confirmed Word pages:',doc['summary']['page_verified_tables'])
    print('Provisional sparse rows aligned:',doc['summary'].get('aligned_sparse_rows',0))
    print('Unresolved vector rows:',doc['summary'].get('unresolved_vector_rows',0))
    print('\nDATA TABLE CANDIDATES (not Word-vs-Excel verified)')
    for item in doc['tables']:
        title=item.get('table_identity',{}).get('title') or '(untitled)'
        gr=item.get('reconstructed_grid',{})
        print(f"  {item['extraction_id'][-4:]}  {item['type']:<20} "
              f"{gr.get('row_count_hint','?'):>3} rows x {gr.get('column_count_hint','?')} columns "
              f"[{gr.get('status','unknown')}] {title[:72]}")
    print('\nNOTE: Word pages are UNKNOWN unless a manually confirmed, hash-bound page map was supplied.')
    print('Coordinates and cell boundaries remain provisional; this is NOT Word-vs-Excel verification.')

if __name__=='__main__':main()
