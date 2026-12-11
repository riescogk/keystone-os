"""Deterministic offline M2 tests: no Excel, Word or external services required."""
import csv, hashlib, io, json, tempfile, unittest, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
from excel_inventory_m2 import (XLIndex,XLSheet,XLCell,open_workbook,parse_range,point,canon)
from table_matcher_m2 import build,word_structure,review_template_rows,apply_manual_map


def occ(title,table_id='w-0001',rows=None,scen=None):
    if rows is None:rows=[[title],['Type','No.','Size (SF)'],['1BR-1BA','11','873']]
    return {'type':'vector','extraction_id':table_id,'sha256':'graphic',
            'table_identity':{'title':title,'scenario':scen},
            'source_location':{'physical_page':None},
            'reconstructed_grid':{'status':'provisional','rows':[{'row_index':i+1,'cells':[
              {'row_index':i+1,'column_index':j+1,'raw_display_text':t} for j,t in enumerate(row)]}
              for i,row in enumerate(rows)],'column_count_hint':max(map(len,rows))}}

def source(name,entries,state='visible'):
    sheet=XLSheet(name,state,'xl/worksheets/sheet1.xml')
    for addr,v in entries:
        r,c=point(addr);x=XLCell(addr,r,c,str(v),'s' if isinstance(v,str) else 'n')
        sheet.cells[(r,c)]=x
        if isinstance(v,str):sheet.label_cells.append(x)
    return sheet

def wd(*items):
    return {'schema':'keystone-table-extraction-m1.2-direct-v1','document':{'sha256':'wsha','filename':'file.doc'},
            'tables':list(items),'unresolved_items':[{'extraction_id':'missing-image'}],
            'excluded_layout_candidates':[{'extraction_id':'layout'}],'summary':{'page_verified_tables':0}}

def book(*sheets):return XLIndex('test.xlsm','esha',list(sheets),[],[],{'total_sheets':len(sheets)})

class MatchingTest(unittest.TestCase):
    def setUp(self):
        self.quoted=occ('QUOTED RENTAL RATES')
        self.quoted_sheet=source('Rent Roll',[('AZ73','QUOTED RENTAL RATES'),('AZ75','Type'),('BA75','No.'),('BB75','Size (SF)'),('AZ76','1BR-1BA'),('BA76','11'),('BB76','873')])
        self.market_sheet=source('Rent Roll',[('BF73','MARKET RENTAL RATES'),('BF75','Type'),('BG75','No.'),('BH75','Size (SF)'),('BF76','1BR-1BA'),('BG76','11'),('BH76','873')])
    def test_unique_title_plus_headers(self):
        x=build(wd(self.quoted),book(self.quoted_sheet))['matches'][0]
        self.assertEqual(x['match_status'],'strong_identity_candidate')
        self.assertEqual(x['selected_source']['anchor_cell'],'AZ73')
        self.assertFalse(x['source_identity_confirmed'])
    def test_different_purposes_not_substitutable(self):
        r=build(wd(self.quoted),book(self.market_sheet))['matches'][0]
        self.assertEqual(r['match_status'],'unmatched')
    def test_same_values_do_not_create_match(self):
        not_labeled=source('Rent Roll',[('AZ76','1BR-1BA'),('BA76','11'),('BB76','873')])
        r=build(wd(self.quoted),book(not_labeled))['matches'][0]
        self.assertEqual(r['match_status'],'unmatched')
    def test_duplicate_title_stays_ambiguous(self):
        sheet2=source('Other',[('C2','QUOTED RENTAL RATES'),('C3','Type'),('D3','No.'),('E3','Size (SF)')])
        r=build(wd(self.quoted),book(self.quoted_sheet,sheet2))['matches'][0]
        self.assertEqual(r['match_status'],'ambiguous_candidates')
        self.assertIsNone(r['selected_source'])
    def test_repeated_occurrences_not_deduplicated(self):
        a=occ('QUOTED RENTAL RATES','w-0001');b=occ('QUOTED RENTAL RATES','w-0002')
        r=build(wd(a,b),book(self.quoted_sheet))['matches']
        self.assertEqual(len(r),2);self.assertNotEqual(r[0]['extraction_id'],r[1]['extraction_id'])
    def test_missing_word_objects_are_preserved(self):
        r=build(wd(self.quoted),book(self.quoted_sheet))
        self.assertEqual(r['summary']['word_unresolved_objects'],1)
        self.assertEqual(len(r['unresolved_word_objects']),1)
    def test_scenario_conflict(self):
        word=occ('MARKET RENTAL RATES AS COMPLETE',scen='as_complete')
        sheet=source('Rent Roll',[('B5','MARKET RENTAL RATES AS IS'),('B6','Type'),('C6','No.'),('D6','Size (SF)')])
        self.assertEqual(build(wd(word),book(sheet))['matches'][0]['match_status'],'unmatched')
    def test_adjacent_tables_do_not_cross_match(self):
        both=source('Rent Roll',[(c.address,c.value) for c in self.quoted_sheet.label_cells]+[(c.address,c.value) for c in self.market_sheet.label_cells])
        word_market=occ('MARKET RENTAL RATES','w-0002')
        r=build(wd(self.quoted,word_market),book(both))['matches']
        self.assertEqual([x['selected_source']['anchor_cell'] for x in r],['AZ73','BF73'])
    def test_numbers_altered_still_same_source(self):
        sheet1=self.quoted_sheet
        sheet2=source('Rent Roll',[(c.address, '999999' if c.address=='BA76' else c.value) for c in sheet1.cells.values()])
        first=build(wd(self.quoted),book(sheet1))['matches'][0]
        second=build(wd(self.quoted),book(sheet2))['matches'][0]
        self.assertEqual(first['selected_source']['anchor_cell'],second['selected_source']['anchor_cell'])
    def test_formula_cached_numbers_are_never_matching_evidence(self):
        # Numeric cached values cannot manufacture a source title.
        sheet=source('Rent Roll',[('AZ73','Other Table'),('BA76','2134'),('BB76','873')])
        x=build(wd(self.quoted),book(sheet))['matches'][0]
        self.assertEqual(x['match_status'],'unmatched')
    def test_generic_comparable_name_not_auto_accepted(self):
        w=occ('Comparable 1',rows=[['Comparable 1'],['Sale Price','Gross Rent','Location'],['Foo','Bar','Baz']])
        sh=source('Sales Grid',[('A1','Comparable 1'),('A2','Sale Price'),('B2','Gross Rent'),('C2','Location')])
        result=build(wd(w),book(sh))['matches'][0]
        self.assertEqual(result['match_status'],'tentative_candidate')
    def test_source_range_is_not_fabricated(self):
        result=build(wd(self.quoted),book(self.quoted_sheet))['matches'][0]
        self.assertFalse(result['excel_range_certified'])
        self.assertIn('NOT_exact_table_range',result['selected_source']['search_window_status'])
        self.assertNotIn('excel_range',result['selected_source'])
    def test_different_ttm_months_do_not_match(self):
        word=occ('HISTORICAL & PRO FORMA OPERATING ANALYSIS',rows=[
            ['HISTORICAL & PRO FORMA OPERATING ANALYSIS'],
            ['TTM June 2025','Budget','Projection'],
            ['Total','per Unit'],
            ['Income','Base Rental Income']])
        sheet=source('OpSummary',[
            ('D25','HISTORICAL & PRO FORMA OPERATING ANALYSIS'),
            ('D26','TTM July 2025'),('E26','Budget'),('F26','Projection'),
            ('D27','Total'),('E27','per Unit'),('D28','Income'),('D29','Base Rental Income')])
        x=build(wd(word),book(sheet))['matches'][0]
        self.assertEqual(x['match_status'],'unmatched')
    def test_distinct_asis_and_ascomplete(self):
        word_a=occ('MARKET RENTAL RATES - AS COMPLETE',table_id='w-ascomplete',scen='as_complete')
        word_b=occ('MARKET RENTAL RATES - AS IS',table_id='w-asis',scen='as_is')
        sheet=source('Rent Roll',[
            ('BF53','MARKET RENTAL RATES - AS IS'),('BF55','Type'),('BG55','No.'),('BH55','Size (SF)'),
            ('BT53','MARKET RENTAL RATES - AS COMPLETE'),('BT55','Type'),('BU55','No.'),('BV55','Size (SF)')])
        matches=build(wd(word_a,word_b),book(sheet))['matches']
        self.assertEqual(matches[0]['selected_source']['anchor_cell'],'BT53')
        self.assertEqual(matches[1]['selected_source']['anchor_cell'],'BF53')
    def test_docx_native_word_table_supported(self):
        from extract_word_tables import extract
        pfx='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'synthetic.docx'
            xml=f'<w:document xmlns:w="{pfx}"><w:body><w:p><w:r><w:t>UNIT SUMMARY</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Type</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>No.</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>1BR-1BA</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>11</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>2BR-2BA</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>20</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'
            with zipfile.ZipFile(p,'w') as z:z.writestr('word/document.xml',xml)
            doc=extract(p)
            self.assertTrue(doc['tables'])
            self.assertEqual(doc['tables'][0]['table_identity']['title'],'UNIT SUMMARY')
            self.assertEqual(doc['document']['filename'],'synthetic.docx')
            self.assertFalse(doc['tables'][0]['location_verified'])

    def test_real_ooxml_fixture(self):
        """Tiny, synthetic XLSX validates shared strings, relationship paths and no formula evaluation."""
        pfx='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'synthetic.xlsx'
            files={
                'xl/workbook.xml':f'<workbook xmlns="{pfx}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Rent Roll" sheetId="1" r:id="rId1"/></sheets><definedNames><definedName name="UnitSummary">Rent Roll!$AU$73:$AX$76</definedName></definedNames></workbook>',
                'xl/_rels/workbook.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/></Relationships>',
                'xl/sharedStrings.xml':f'<sst xmlns="{pfx}"><si><t>UNIT SUMMARY</t></si><si><t>Type</t></si><si><t>No.</t></si><si><t>Size (SF)</t></si></sst>',
                'xl/worksheets/sheet1.xml':f'<worksheet xmlns="{pfx}"><sheetData><row r="73"><c r="AU73" t="s"><v>0</v></c></row><row r="75"><c r="AU75" t="s"><v>1</v></c><c r="AV75" t="s"><v>2</v></c><c r="AW75" t="s"><v>3</v></c></row><row r="76"><c r="AU76" t="inlineStr"><is><t>1BR-1BA</t></is></c><c r="AV76"><f>10+1</f><v>11</v></c></row></sheetData></worksheet>'}
            with zipfile.ZipFile(target,'w') as z:
                for k,v in files.items():z.writestr(k,v)
            index=open_workbook(target)
            self.assertEqual(index.sheets[0].cells[(73,47)].value,'UNIT SUMMARY')
            self.assertEqual(index.sheets[0].cells[(76,48)].value,'11')
            self.assertTrue(index.sheets[0].cells[(76,48)].has_formula)
            self.assertEqual(index.names[0].address,'AU73:AX76')
            word=occ('UNIT SUMMARY')
            self.assertEqual(build(wd(word),index)['matches'][0]['match_status'],'strong_identity_candidate')

    def test_range_validation(self):
        self.assertEqual(parse_range("$BH$87:$BJ$87"),(87,60,87,62))
        with self.assertRaises(ValueError):parse_range('A0:B1')
    def test_manual_hash_rejected(self):
        r=build(wd(self.quoted),book(self.quoted_sheet))['matches'];w=wd(self.quoted);xl=book(self.quoted_sheet)
        row=review_template_rows(w,xl,r)[0]
        row.update({'excel_range':'AZ73:BD102','evidence_note':'Visually checked this exact Excel source table','reviewer_confirmed':'yes','excel_sha256':'stale'})
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'map.csv'
            with p.open('w',newline='') as f:
                cw=csv.DictWriter(f,fieldnames=list(row));cw.writeheader();cw.writerow(row)
            with self.assertRaises(ValueError):apply_manual_map(p,w,xl,r)
    def test_manual_with_review_can_confirm_only_source(self):
        w=wd(self.quoted);xl=book(self.quoted_sheet);r=build(w,xl)['matches']
        row=review_template_rows(w,xl,r)[0]
        row.update({'excel_range':'AZ73:BD76','evidence_note':'I opened Excel and checked this titled table','reviewer_confirmed':'yes'})
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'map.csv'
            with p.open('w',newline='') as f:
                cw=csv.DictWriter(f,fieldnames=list(row));cw.writeheader();cw.writerow(row)
            apply_manual_map(p,w,xl,r)
        self.assertEqual(r[0]['match_status'],'reviewer_confirmed_source')
        self.assertTrue(r[0]['source_identity_confirmed'])
        self.assertFalse(r[0]['word_grid_certified'])
        self.assertFalse(r[0]['comparison_performed'])

if __name__=='__main__':unittest.main(verbosity=2)
