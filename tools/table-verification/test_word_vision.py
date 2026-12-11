"""Offline validation for explicitly opt-in Word visual-table reading.
No external API requests, no original document changes.
"""
from __future__ import annotations
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from word_vision_inventory import _validate_table,merge_vision_candidates,inventory_pdf,SCHEMA
from rendered_word_tables import table_signature
from word_first_grid_compare import compare,_sheet_index
from test_word_first import fixture_excel


def proposal():
    return {'title':'MARKET RENTAL RATES','bbox_normalized':[20,60,950,600],
            'rows':[['Unit Type','Size SF','Monthly Rent','Unit Count'],
                    ['1BR-1BA','800','$1,500','4'],
                    ['2BR-2BA','1100','$2,000','8'],
                    ['3BR-2BA','1400','$2,500','6']],
            'fully_readable':True,'uncertainties':''}

class VisionWordTests(unittest.TestCase):
    def test_schema_is_strict(self):
        self.assertEqual(set(SCHEMA['required']),set(SCHEMA['properties']))
        self.assertFalse(SCHEMA['additionalProperties'])

    def test_vision_proposal_requires_real_table_geometry(self):
        p=proposal()
        self.assertIsNotNone(_validate_table(p,2,(600,800),'file',1))
        p['bbox_normalized']=[20,60,20,600]
        self.assertIsNone(_validate_table(p,2,(600,800),'file',1))
        p=proposal();p['rows']=[['Narrative only']]
        self.assertIsNone(_validate_table(p,2,(600,800),'file',1))

    def test_vision_word_table_maps_to_excel_without_numeric_source_search(self):
        item=_validate_table(proposal(),4,(600,800),'file',1)
        xl=fixture_excel(changed=True)
        result=compare(item,xl,index=_sheet_index(xl))
        self.assertEqual(result['compared_cells'],12,result)
        self.assertEqual(result['potential_differences'],1)
        self.assertEqual(result['differences'][0]['word_page'],4)

    def test_identical_rendered_grid_deduped_only_on_same_word_page(self):
        item=_validate_table(proposal(),4,(600,800),'file',1)
        prior={'extraction_id':'old-visual','visual_signature':item['visual_signature'],
               'source_location':{'physical_page':4}}
        out,stats=merge_vision_candidates({'tables':[prior]},[item])
        self.assertEqual(len(out['tables']),1)
        self.assertEqual(stats['duplicate_visual_grids_linked'],1)
        prior['source_location']['physical_page']=5
        out,stats=merge_vision_candidates({'tables':[prior]},[item])
        self.assertEqual(len(out['tables']),2)

    def test_raster_table_scan_only_runs_under_invoking_program_control(self):
        try:import fitz
        except ImportError:self.skipTest('PyMuPDF not installed')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'word-export.pdf'
            pdf=fitz.open();page=pdf.new_page(width=600,height=800)
            page.insert_text((40,100),'Visual table test',fontsize=15)
            pdf.save(path);pdf.close()
            with patch('word_vision_inventory._vision_page',return_value={'tables':[proposal()],'comment':''}) as mocked:
                found,info=inventory_pdf(path,'file',api_key='mock-not-sent',max_pages=2)
            self.assertEqual(mocked.call_count,1)
            self.assertEqual(info['vision_table_candidates'],1)
            self.assertEqual(info['pages_scanned'],1)
            self.assertEqual(found[0]['source_location']['physical_page'],1)

if __name__=='__main__':unittest.main()
