"""Offline negative/positive controls for smart AI suggestions and website safety."""
import unittest
from unittest.mock import patch
from excel_inventory_m2 import XLSheet, XLCell, XLIndex
from smart_ai_review import review_item,word_fragments
from smart_review import summary_html


def sample(source_count='5'):
    def cell(r,c,v,kind='s'):
        return XLCell('CDEFGHIJKLMNOPQRSTUVWXYZ'[c-3]+str(r),r,c,str(v),kind,False)
    s=XLSheet('Rent Roll','visible','fake')
    for r,c,v in [(5,3,'MARKET RENTAL RATES'),(6,3,'Type'),(6,4,'No.'),(6,5,'Size (SF)'),
                  (7,3,'1BR-1BA'),(7,4,source_count),(7,5,'873')]:
        o=cell(r,c,v,'n' if r==7 and c>=4 else 's');s.cells[(r,c)]=o
        if o.kind=='s':s.label_cells.append(o)
    xl=XLIndex('fake.xlsx','sha',[s],[],[],{})
    titles=['MARKET RENTAL RATES']
    values=[['MARKET RENTAL RATES'],['Type','No.','Size (SF)'],['1BR-1BA','4','873']]
    rows=[[{'text':v,'x':j*50,'y':i*20} for j,v in enumerate(row)] for i,row in enumerate(values)]
    word={'extraction_id':'T-0001','raw_vector_rows':rows,'table_identity':{'title':'MARKET RENTAL RATES'},
          'reconstructed_grid':{'row_count_hint':3,'column_count_hint':3,'status':'provisional'}}
    source={'sheet':'Rent Roll','anchor_cell':'C5','anchor_label':'MARKET RENTAL RATES',
            'evidence_strength':'strong'}
    match={'selected_source':source,'candidate_sources':[source]}
    proposal={'source_sheet':'Rent Roll','source_title_cell':'C5','same_table':True,
              'reason':'Title and column labels correspond','word_page_in_provided_images':None,
              'mapping_complete':False,'pairs':[{'word_fragment_id':'R3F1','excel_cell':'C7'},
                  {'word_fragment_id':'R3F2','excel_cell':'D7'},
                  {'word_fragment_id':'R3F3','excel_cell':'E7'}],
              'unreadable_or_unmatched':[]}
    return word,xl,match,proposal

class SmartReviewTests(unittest.TestCase):
    def test_real_excel_cache_wins_over_model(self):
        word,xl,match,p=sample('5')
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test')
        self.assertEqual(result['potential_differences'],1)
        self.assertEqual(result['differences'][0]['word_value'],'4')
        self.assertEqual(result['differences'][0]['excel_cached_value'],'5')
        self.assertEqual(result['differences'][0]['excel_cell'],'D7')

    def test_clean_values_no_difference(self):
        word,xl,match,p=sample('4')
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test')
        self.assertEqual(result['potential_differences'],0)
        self.assertEqual(result['compared_cells'],3)
        self.assertIn('UNVERIFIED',result['status'])

    def test_fake_excel_addresses_ignored(self):
        word,xl,match,p=sample()
        p['pairs'].append({'word_fragment_id':'R2F1','excel_cell':'X99999'})
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test')
        self.assertTrue(any('cell_not_in_supplied' in s for s in result['warnings']))

    def test_numeric_only_source_cannot_be_selected(self):
        word,xl,match,p=sample()
        match={'candidate_sources':[],'selected_source':{}}
        p['source_title_cell']='D7'
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test')
        self.assertEqual(result['compared_cells'],0)

    def test_wrong_market_vs_quoted_rejected(self):
        word,xl,match,p=sample()
        xl.sheets[0].cells[(5,3)].value='QUOTED RENTAL RATES'
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test')
        self.assertEqual(result['compared_cells'],0)

    def test_ai_page_number_must_be_in_supplied_images(self):
        word,xl,match,p=sample('5')
        p['word_page_in_provided_images']=999
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test',images=[(4,'base64-placeholder')])
        self.assertIsNone(result['comparisons'][0]['word_page'])

    def test_ai_page_number_from_real_image_evidence(self):
        word,xl,match,p=sample('5')
        p['word_page_in_provided_images']=4
        with patch('smart_ai_review._query_openai',return_value=p):
            result=review_item(word,xl,match,api_key='test',images=[(4,'base64-placeholder')])
        self.assertEqual(result['comparisons'][0]['word_page'],4)

    def test_ai_error_retains_unverified(self):
        word,xl,match,p=sample()
        with patch('smart_ai_review._query_openai',side_effect=RuntimeError('no credits')):
            result=review_item(word,xl,match,api_key='test')
        self.assertEqual(result['potential_differences'],0)
        self.assertEqual(result['status'],'unverified')
        self.assertIn('no credits',result['warnings'][0])

    def test_report_html_escapes_untrusted_text(self):
        fake={'summary':{'deterministic_cells':0,'structured_cells':0,'ai_cells':0,'potential_differences':0,
           'tables_compared':0,'table_candidates':1,'unresolved_word_objects':0,'formula_cache_cells':0},
           'word_filename':'<script>alert(1)</script>.doc','excel_filename':'xlsm',
           'differences':[],'tables':[{'extraction_id':'X-1','word_title':'<img src=x>',
               'warnings':[],'compared_cells':0,'potential_differences':0}]}
        rendered=summary_html(fake)
        self.assertNotIn('<img src=x>',rendered)
        self.assertNotIn('<script>alert(1)</script>',rendered)

if __name__=='__main__':unittest.main(verbosity=2)
