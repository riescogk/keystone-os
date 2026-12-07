"""Tests for Word-first rendered table inventory and strict Excel grid comparison."""
from __future__ import annotations
import tempfile,unittest
from pathlib import Path
from excel_inventory_m2 import XLCell,XLSheet,XLIndex
from word_first_grid_compare import compare,_sheet_index
from rendered_word_tables import read_rendered_tables,merge_word_tables


def fixture_table(title='MARKET RENTAL RATES'):
    header=['Unit Type','Size SF','Monthly Rent','Unit Count']
    content=[['1BR-1BA','800','$1,500','4'],['2BR-2BA','1100','$2,000','8'],['3BR-2BA','1400','$2,500','6']]
    rows=[header]+content
    return {'extraction_id':'demo-1','type':'word_rendered_pdf_table',
        'table_identity':{'title':title},
        'reconstructed_grid':{'status':'pdf_rendered_grid','column_count_hint':4,
          'rows':[[{'column_index':j,'raw_display_text':value} for j,value in enumerate(row,1)]
                  for row in rows]},
        'source_location':{'physical_page':4}}


def fixture_excel(changed=False,extra_source=False):
    sh=XLSheet('Rent Roll','visible','sheet1.xml')
    for r,c,value in [(3,2,'MARKET RENTAL RATES'),(4,2,'Unit Type'),(4,3,'Size SF'),
                       (4,4,'Monthly Rent'),(4,5,'Unit Count'),
                       (5,2,'1BR-1BA'),(5,3,'800'),(5,4,'1500' if not changed else '1450'),(5,5,'4'),
                       (6,2,'2BR-2BA'),(6,3,'1100'),(6,4,'2000'),(6,5,'8'),
                       (7,2,'3BR-2BA'),(7,3,'1400'),(7,4,'2500'),(7,5,'6')]:
        cell=XLCell(f'{chr(64+c)}{r}',r,c,value,'s' if any(a.isalpha() for a in value) else 'n')
        sh.cells[(r,c)]=cell
        if cell.kind=='s':sh.label_cells.append(cell)
    if extra_source:
        for r,c,value in [(3,12,'QUOTED RENTAL RATES'),(4,12,'Unit Type'),(4,13,'Size SF'),
                          (4,14,'Monthly Rent'),(4,15,'Unit Count'),
                          (5,12,'1BR-1BA'),(5,13,'800'),(5,14,'1700'),(5,15,'4'),
                          (6,12,'2BR-2BA'),(6,13,'1100'),(6,14,'2200'),(6,15,'8'),
                          (7,12,'3BR-2BA'),(7,13,'1400'),(7,14,'2600'),(7,15,'6')]:
            cell=XLCell(f'{chr(64+c)}{r}',r,c,value,'s' if any(a.isalpha() for a in value) else 'n')
            sh.cells[(r,c)]=cell
            if cell.kind=='s':sh.label_cells.append(cell)
    return XLIndex('demo.xlsx','stub',[sh],[],[],{})


class WordFirstGridTests(unittest.TestCase):
    def test_complete_word_grid_matches_data_values(self):
        xl=fixture_excel()
        got=compare(fixture_table(),xl,index=_sheet_index(xl))
        self.assertEqual(got['compared_cells'],12,got)
        self.assertEqual(got['potential_differences'],0)
        self.assertEqual(got['source']['sheet'],'Rent Roll')

    def test_modified_financial_value_is_detected_without_changing_source(self):
        base=fixture_excel();bad=fixture_excel(changed=True)
        ok=compare(fixture_table(),base,index=_sheet_index(base))
        changed=compare(fixture_table(),bad,index=_sheet_index(bad))
        self.assertEqual([v['excel_cell'] for v in ok['comparisons']],
                         [v['excel_cell'] for v in changed['comparisons']])
        self.assertEqual(changed['potential_differences'],1)
        self.assertEqual(changed['differences'][0]['excel_cell'],'D5')

    def test_adjacent_quoted_vs_market_table_are_not_interchanged(self):
        xl=fixture_excel(extra_source=True)
        got=compare(fixture_table(),xl,index=_sheet_index(xl))
        self.assertEqual(got['compared_cells'],12,got)
        self.assertEqual(got['potential_differences'],0,got)
        self.assertEqual(got['source']['anchor_cell'],'B3')

    def test_no_false_match_if_missing_text_row_identifiers(self):
        xl=fixture_excel()
        item=fixture_table()
        for row in item['reconstructed_grid']['rows'][1:]:row[0]['raw_display_text']=''
        result=compare(item,xl,index=_sheet_index(xl))
        self.assertEqual(result['compared_cells'],0)

    def test_visually_rendered_grid_is_word_first(self):
        try:import fitz
        except ImportError:self.skipTest('PyMuPDF not installed')
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'rendered_from_word.pdf'
            doc=fitz.open();page=doc.new_page(width=600,height=350)
            page.insert_text((55,60),'MARKET RENTAL RATES',fontsize=13)
            xs=[55,200,285,390,500];ys=[80,105,130,155,180]
            for x in xs:page.draw_line((x,ys[0]),(x,ys[-1]),color=(0,0,0),width=1)
            for y in ys:page.draw_line((xs[0],y),(xs[-1],y),color=(0,0,0),width=1)
            for ri,row in enumerate([['Unit Type','Size SF','Monthly Rent','Unit Count'],
                                     ['1BR-1BA','800','$1,500','4'],
                                     ['2BR-2BA','1100','$2,000','8'],
                                     ['3BR-2BA','1400','$2,500','6']]):
                for ci,val in enumerate(row):page.insert_text((xs[ci]+3,ys[ri]+18),val,fontsize=9)
            doc.save(p);doc.close()
            tables,info=read_rendered_tables(p,'report')
            self.assertEqual(len(tables),1,info)
            self.assertEqual(tables[0]['source_location']['physical_page'],1)
            self.assertEqual(tables[0]['reconstructed_grid']['row_count_hint'],4)
            # Detection may split long header text depending on PDF fonts/lines.
            self.assertIn('MARKET RENTAL RATES',tables[0]['table_identity']['title'])

if __name__=='__main__':unittest.main()
