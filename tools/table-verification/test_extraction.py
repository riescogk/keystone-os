"""Offline unit tests. No customer Word files required."""
import io
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from extract_word_tables import clean_field_text, clx_pieces, docx_extract, emf_fragments, safe_csv
from emf_reader import positioned_rows
from table_analysis import native_grid_from_markers, vector_grid, extraction_identity, find_text_anchor, enhance
from alignment_m12 import _sparse_alignment
from word_locations import read_page_map, page_map_rows, add_word_find_evidence

class Tests(unittest.TestCase):
    def test_doc_field_display_values(self):
        self.assertEqual(clean_field_text('Rent: \x13 DOCVARIABLE Rent \x14$1,250\x15'), 'Rent: $1,250')
        self.assertEqual(clean_field_text('raw'), 'raw')

    def test_spreadsheet_injection_guard_for_csv(self):
        self.assertEqual(safe_csv('=HYPERLINK("x")'), "'=HYPERLINK(\"x\")")
        self.assertEqual(safe_csv('harmless'), 'harmless')

    def test_reconstruct_compressed_doc_piece(self):
        content='Rent\rValue\x07$1,250\x07'
        word=bytearray(b'\0'*4096)
        word[:2]=b'\xec\xa5'
        word[0x1a2:0x1aa]=struct.pack('<II',0,21)
        word[0x800:0x800+len(content)]=content.encode('cp1252')
        plc=struct.pack('<II',0,len(content))+b'\0\0'+struct.pack('<I',0x40001000)+b'\0\0'
        table=b'\x02'+struct.pack('<I',len(plc))+plc
        self.assertEqual(clx_pieces(bytes(word),table)[0][2],content)

    def test_docx_native_grid(self):
        xml='''<?xml version="1.0" encoding="UTF-8"?>
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body><w:p><w:r><w:t>Market Rental Rates</w:t></w:r></w:p>
          <w:tbl>
            <w:tr><w:tc><w:p><w:r><w:t>Unit</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Rent</w:t></w:r></w:p></w:tc></w:tr>
            <w:tr><w:tc><w:p><w:r><w:t>1BR</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>$1,250</w:t></w:r></w:p></w:tc></w:tr>
          </w:tbl></w:body></w:document>'''
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'sample.docx'
            with zipfile.ZipFile(p,'w') as z:z.writestr('word/document.xml',xml)
            occ,_=docx_extract(p)
            self.assertEqual(len(occ),1)
            self.assertEqual(occ[0]['raw_rows'][1][1]['raw_text'],'$1,250')
            self.assertIsNone(occ[0]['source_location']['physical_page'])

    def test_positioned_fragments_not_certified_columns(self):
        rows=positioned_rows([{'x':100,'y':20,'text':'A'},{'x':50,'y':20,'text':'B'},{'x':70,'y':30,'text':'C'}])
        self.assertEqual([[v['text'] for v in r] for r in rows],[['B','A'],['C']])
        self.assertNotIn('column',rows[0][0])

    def test_native_grid_parses_double_markers(self):
        sample='Intro\rUnits\x07104\x07\x07Rent\x07$1,250\x07\x07'
        first=sample.index('\x07')
        rows,mode=native_grid_from_markers(sample,first,6)
        self.assertEqual(rows,[['Units','104'],['Rent','$1,250']])
        self.assertEqual(mode,'provisional')

    def test_vector_keeps_sparse_rows_unassigned(self):
        doc={'raw_vector_rows':[
            [{'x':0,'y':0,'text':'MARKET RENTAL RATES'}],
            [{'x':0,'y':15,'text':'Type'},{'x':100,'y':15,'text':'No.'},{'x':220,'y':15,'text':'Rent'}],
            [{'x':0,'y':30,'text':'1BR'},{'x':110,'y':30,'text':'12'},{'x':215,'y':30,'text':'$1,250'}],
            [{'x':0,'y':45,'text':'Total'},{'x':210,'y':45,'text':'$15,000'}]]}
        grid=vector_grid(doc)
        self.assertEqual(grid['column_count_hint'],3)
        self.assertEqual([c['column_index'] for c in grid['rows'][2]['cells']],[1,2,3])
        self.assertEqual([c['column_index'] for c in grid['rows'][3]['cells']],[1,3])
        self.assertEqual(grid['rows'][3]['status'],'provisional_sparse_alignment')

    def test_table_identity_is_not_numerical_signature(self):
        unit=extraction_identity('Unit Summary',['Type','Units','Size SF'])
        rent=extraction_identity('Market Rental Rates - As Complete',['Type','Units','Size SF','Rent'])
        self.assertNotEqual(unit['title'],rent['title'])
        self.assertEqual(rent['scenario'],'as_complete')

    def test_word_page_location_not_invented(self):
        anchor=find_text_anchor('\rUnit Summary\rOther text','Unit Summary')
        self.assertEqual(anchor['status'],'unique_textual_title_candidate_not_graphic_anchor')
        self.assertNotIn('physical_page',anchor)
        self.assertEqual(find_text_anchor('market rent and market rent','market rent')['status'],'ambiguous')

    def test_unknown_raster_not_claimed_to_be_data_table(self):
        output={'occurrences':[{'type':'raster_unclassified','extraction_id':'a','source_location':{'physical_page':None}, 'reason':'Unclassified'}],
                'summary':{},'warnings':[]}
        enhance(output,'')
        self.assertEqual(output['summary']['data_table_candidates'],0)
        self.assertEqual(output['summary']['unresolved_items'],1)

    def test_sparse_ambiguous_not_forced(self):
        mapping,reason,_=_sparse_alignment([{'x':50},{'x':150}],[0,100,200])
        self.assertIsNone(mapping)
        self.assertEqual(reason,'ambiguous_column_candidates')

    def test_sparse_outside_columns_not_forced(self):
        mapping,reason,_=_sparse_alignment([{'x':-500},{'x':100}],[0,100,200])
        self.assertIsNone(mapping)
        self.assertEqual(reason,'no_confident_column_fit')

    def test_word_find_never_claims_page(self):
        doc={'occurrences':[{'type':'vector','table_classification':'data_table_candidate',
                             'table_identity':{'title':'MARKET RENTAL RATES'},
                             'source_location':{'physical_page':None}}]}
        add_word_find_evidence(doc,'Here is MARKET RENTAL RATES in the narrative.')
        loc=doc['occurrences'][0]['source_location']
        self.assertEqual(loc['word_find_status'],'unique_main_document_text')
        self.assertIsNone(loc['physical_page'])

    def test_page_map_hash_validation_and_confirmed_page(self):
        report={'document':{'sha256':'abc123'},
                'tables':[{'extraction_id':'a','table_identity':{'title':'Table A'},
                           'reconstructed_grid':{'row_count_hint':2,'column_count_hint':2},
                           'source_location':{'physical_page':None},'location_verified':False}],
                'summary':{'page_verified_tables':0},'warnings':[]}
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'pages.csv'
            p.write_text('extraction_id,source_sha256,physical_page,printed_page,evidence_note\na,badhash,5,3,Checked manually in Word\n',encoding='utf-8')
            errors=read_page_map(p,report)
            self.assertEqual(len(errors),1)
            self.assertIsNone(report['tables'][0]['source_location']['physical_page'])
            p.write_text('extraction_id,source_sha256,physical_page,printed_page,evidence_note\na,abc123,5,3,Checked manually in Word\n',encoding='utf-8')
            self.assertEqual(read_page_map(p,report),[])
            self.assertEqual(report['tables'][0]['source_location']['physical_page'],5)
            self.assertEqual(report['tables'][0]['source_location']['printed_page'],'3')
            self.assertEqual(report['summary']['page_verified_tables'],1)
            self.assertEqual(len(list(page_map_rows(report))),1)

    def test_reject_random_data_as_emf(self):
        self.assertEqual(emf_fragments(b'not emf'),(None,[]))

if __name__=='__main__':unittest.main()
