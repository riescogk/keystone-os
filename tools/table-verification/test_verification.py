"""Milestone 3 isolated regression: no external dependencies or client fixtures."""
from __future__ import annotations
import unittest
from excel_inventory_m2 import XLCell,XLSheet,XLIndex,point,cellref
from table_verify_m3 import (_compare_values, inspect_table,verify)
from table_matcher_m2 import build

def sample_word(rows=None,table_title='UNIT SUMMARY',key='sample-0001'):
    rows=rows or [
        ['Type','No.','Size (SF)','NRA (SF)'],
        ['1BR-1BA','11','873','9,603'],
        ['1BR-1BA','4','885','3,540'],
        ['2BR-2BA','20','1,000','20,000']]
    word_rows=[{'row_index':1,'status':'title_or_single_value_unassigned',
                'cells':[{'row_index':1,'column_index':None,'raw_display_text':table_title}]}]
    for r,contents in enumerate(rows,2):
        word_rows.append({'row_index':r,'status':'provisional_full_width','cells':[
            {'row_index':r,'column_index':j,'raw_display_text':t} for j,t in enumerate(contents,1)]})
    return {'extraction_id':key,'type':'vector',
            'table_identity':{'title':table_title,'scenario':None,'period_tokens':[]},
            'source_location':{'physical_page':None,'word_find_hint':table_title,'page_number_status':'unknown_without_word_layout'},
            'reconstructed_grid':{'status':'provisional','column_count_hint':len(rows[0]),'rows':word_rows}}

def sample_book(changed=None,neighbor=True):
    sheet=XLSheet('Rent Roll','visible','xl/worksheets/sheet1.xml')
    data={'A5':'UNIT SUMMARY',
          'A7':'Type','B7':'No.','C7':'Size (SF)','D7':'NRA (SF)',
          'A8':'1BR-1BA','B8':'11','C8':'873','D8':'9603',
          'A9':'1BR-1BA','B9':'4','C9':'885','D9':'3540',
          'A10':'2BR-2BA','B10':'20','C10':'1000','D10':'20000'}
    if neighbor:
        data.update({'F5':'QUOTED RENTAL RATES','F7':'Type','G7':'No.','H7':'Size (SF)',
                     'I7':'$/Mo.','J7':'$/SF','F8':'1BR-1BA','G8':'11','H8':'873','I8':'2134','J8':'2.4444'})
    data.update(changed or {})
    for addr,value in data.items():
        r,c=point(addr)
        is_num=(value.replace('.','',1).isdigit())
        cell=XLCell(addr,r,c,value,'n' if is_num else 's',False)
        sheet.cells[(r,c)]=cell
        if not is_num:sheet.label_cells.append(cell)
    return XLIndex('test.xlsm','xlsxhash',[sheet],[],[],{'total_sheets':1})

def fixed_match(occ, word_periods=None, scenarios=None,src=None,status='strong_identity_candidate'):
    return {'extraction_id':occ['extraction_id'], 'word_title':occ['table_identity']['title'],
        'match_status':status,'word_identity':{'periods':word_periods or [],'scenarios':scenarios or []},
        'selected_source':src if src is not None else {'sheet':'Rent Roll','anchor_cell':'A5','anchor_label':'UNIT SUMMARY'},
        'word_source_location':occ['source_location']}

class VerificationTests(unittest.TestCase):
    def test_scientific_excel_number_is_compared_at_display_precision(self):
        self.assertEqual(_compare_values('0.05942', XLCell('M33',33,13,
            '5.9419412016029183E-2','n'))['status'],'equal_display_precision')
        self.assertEqual(_compare_values('4.83%', XLCell('M34',34,13,
            '4.8278272263023711E-2','n'))['status'],'equal_display_precision')

    def test_gross_potential_rent_groups_use_distinct_excel_columns(self):
        display=['1BR-1BA','A','873','11','$2,067','$2.37','$22,738',
                 '0','$0','$0.00','$0','11','$2,067','$2.37','$22,738']
        occ=sample_word(table_title='GROSS POTENTIAL RENT')
        occ['reconstructed_grid']={'status':'provisional','column_count_hint':15,'rows':[
            {'row_index':1,'status':'title_or_single_value_unassigned','cells':[]},
            {'row_index':2,'status':'no_confident_column_fit','cells':[]},
            {'row_index':3,'status':'full_width_position_conflict','cells':[]},
            {'row_index':4,'status':'provisional_full_width','cells':[
                {'column_index':i,'raw_display_text':text} for i,text in enumerate(display,1)]}]}
        sheet=XLSheet('Rent Roll','visible','xl/worksheets/sheet1.xml')
        values={'A5':'GROSS POTENTIAL RENT','F7':'Occupied','L7':'Vacant','R7':'Totals',
                'A8':'Type','B8':'Type','C8':'Size (SF)',
                'A9':'1BR-1BA','B9':'A','C9':'873'}
        group_names=['No.','Rent/Mo','Rent/SF','Total']
        for start,head,vals in [('F',6,['11','2067.0909','2.3678','22738']),
                                ('L',12,['0','0','0','0']),
                                ('R',18,['11','2067.0909','2.3678','22738'])]:
            for i,(label,val) in enumerate(zip(group_names,vals)):
                values[cellref(8,head+i)]=label
                values[cellref(9,head+i)]=val
        for addr,value in values.items():
            r,c=point(addr);is_number=value.replace('.','',1).isdigit()
            cell=XLCell(addr,r,c,value,'n' if is_number else 's')
            sheet.cells[(r,c)]=cell
            if not is_number:sheet.label_cells.append(cell)
        book=XLIndex('gross.xlsm','hash',[sheet],[],[],{})
        m=fixed_match(occ,src={'sheet':'Rent Roll','anchor_cell':'A5','anchor_label':'GROSS POTENTIAL RENT'})
        clean=inspect_table(m,occ,book)
        self.assertEqual(clean['compared_cells'],15)
        self.assertEqual(clean['potential_differences'],0)
        self.assertEqual(clean['bounded_excel_candidate']['header_method'],
                         'grouped_gross_potential_rent_occupied_vacant_totals')
        self.assertEqual([c['excel_cell'] for c in clean['comparisons']],
                         ['A9','B9','C9','F9','G9','H9','I9','L9','M9','N9','O9','R9','S9','T9','U9'])
        sheet.cells[point('L9')].value='9'
        changed=inspect_table(m,occ,book)
        self.assertEqual(changed['compared_cells'],15)
        self.assertEqual({x['excel_cell'] for x in changed['comparisons']},
                         {x['excel_cell'] for x in clean['comparisons']})
        self.assertEqual([x['excel_cell'] for x in changed['comparisons']
                          if x['status']=='potential_difference'], ['L9'])
        sheet.cells[point('L9')].value='0'
        sheet.cells[point('L7')].value='Forecast'  # Wrong group cannot be used as Vacant.
        self.assertEqual(inspect_table(m,occ,book)['compared_cells'],0)

    def test_ancillary_income_requires_the_exact_ttm_heading(self):
        occ=sample_word(table_title='ANCILLARY INCOME (per Unit)')
        occ['reconstructed_grid']={'status':'provisional','column_count_hint':5,'rows':[
            {'row_index':1,'status':'title_or_single_value_unassigned','cells':[]},
            {'row_index':2,'status':'provisional_sparse_alignment','cells':[
                {'column_index':3,'raw_display_text':'TTM June'},
                {'column_index':5,'raw_display_text':'Veracity'}]},
            {'row_index':3,'status':'provisional_sparse_alignment','cells':[
                {'column_index':2,'raw_display_text':'2024'},
                {'column_index':3,'raw_display_text':'2025'},
                {'column_index':4,'raw_display_text':'Budget'},
                {'column_index':5,'raw_display_text':'Projection'}]},
            {'row_index':4,'status':'provisional_full_width','cells':[
                {'column_index':i,'raw_display_text':x}
                for i,x in enumerate(['Parking','132','208','244','250'],1)]}]}
        sheet=XLSheet('SummaryTbls','visible','xl/worksheets/sheet1.xml')
        values={'B3':'ANCILLARY INCOME (per Unit)','F4':'2024','G4':'TTM June 2025',
                'H4':'Budget','I4':'Veracity\nProjection','B5':'Parking',
                'F5':'132.48','G5':'207.81','H5':'244.048','I5':'250'}
        for addr,val in values.items():
            r,c=point(addr);is_number=val.replace('.','',1).isdigit()
            cell=XLCell(addr,r,c,val,'n' if is_number else 's')
            sheet.cells[(r,c)]=cell
            if not is_number:sheet.label_cells.append(cell)
        book=XLIndex('test.xlsm','hash',[sheet],[],[],{})
        m=fixed_match(occ,src={'sheet':'SummaryTbls','anchor_cell':'B3',
                               'anchor_label':'ANCILLARY INCOME (per Unit)'})
        baseline=inspect_table(m,occ,book)
        self.assertEqual(baseline['compared_cells'],5)
        self.assertEqual(baseline['potential_differences'],0)
        sheet.cells[point('G4')].value='TTM July 2025'
        self.assertEqual(inspect_table(m,occ,book)['compared_cells'],0)

    def test_debt_coverage_key_value_uses_separated_numeric_column(self):
        occ=sample_word(table_title='Debt Coverage Ratio Model')
        occ['reconstructed_grid']={'status':'provisional','column_count_hint':2,'rows':[
            {'row_index':1,'status':'title_or_single_value_unassigned','cells':[]}] + [
            {'row_index':i,'status':'provisional_full_width','cells':[
                {'column_index':1,'raw_display_text':label},
                {'column_index':2,'raw_display_text':v}]}
             for i,(label,v) in enumerate([
                 ('Debt Coverage Ratio','1.25'),('Loan Percentage','65%'),
                 ('Mortgage Constant','0.05942'),('Cap Rate Indication','4.83%')],2)]}
        sheet=XLSheet('BOI','visible','xl/worksheets/sheet1.xml')
        values={'J29':'Debt Coverage Ratio Model','J31':'Debt Coverage Ratio',
                'J32':'Loan Percentage','J33':'Mortgage Constant',
                'J34':'Cap Rate Indication','M31':'1.25','M32':'0.65',
                'M33':'5.9419412016029183E-2','M34':'4.8278272263023711E-2'}
        for addr,val in values.items():
            r,c=point(addr);is_number=addr.startswith('M')
            cell=XLCell(addr,r,c,val,'n' if is_number else 's')
            sheet.cells[(r,c)]=cell
            if not is_number:sheet.label_cells.append(cell)
        book=XLIndex('test.xlsm','hash',[sheet],[],[],{})
        m=fixed_match(occ,src={'sheet':'BOI','anchor_cell':'J29',
                               'anchor_label':'Debt Coverage Ratio Model'})
        baseline=inspect_table(m,occ,book)
        self.assertEqual(baseline['compared_cells'],8)
        self.assertEqual(baseline['potential_differences'],0)
        sheet.cells[point('M32')].value='0.55'
        altered=inspect_table(m,occ,book)
        self.assertEqual({x['excel_cell'] for x in altered['comparisons']},
                         {x['excel_cell'] for x in baseline['comparisons']})
        self.assertEqual([c['excel_cell'] for c in altered['comparisons']
                          if c['status']=='potential_difference'], ['M32'])

    def test_currency_rounded_to_word_display(self):
        self.assertEqual(_compare_values('$2.44',XLCell('C1',1,3,'2.444444','n'))['status'],'equal_display_precision')
    def test_integer_rounded_to_word_display(self):
        self.assertEqual(_compare_values('$2,134',XLCell('C1',1,3,'2133.9','n'))['status'],'equal_display_precision')
    def test_percent_scaled_before_comparing(self):
        self.assertEqual(_compare_values('5.00%',XLCell('C1',1,3,'0.05','n'))['status'],'equal_display_precision')
    def test_negative_parentheses(self):
        self.assertEqual(_compare_values('($125.50)',XLCell('C1',1,3,'-125.5','n'))['status'],'equal_display_precision')
    def test_real_numeric_difference(self):
        self.assertEqual(_compare_values('90',XLCell('B10',10,2,'5','n'))['status'],'potential_difference')
    def test_dashes_not_assumed_zero(self):
        self.assertEqual(_compare_values('—',XLCell('B10',10,2,'0','n'))['status'],'unverified')
    def test_unrelated_text_difference(self):
        self.assertEqual(_compare_values('Budget',XLCell('B10',10,2,'Forecast','s'))['status'],'potential_difference')
    def test_malformed_number_not_forced(self):
        self.assertEqual(_compare_values('2-4',XLCell('B10',10,2,'2 - 4','s'))['status'],'equal_text')
    def test_adjacent_tables_are_not_mixed(self):
        occ=sample_word()
        result=inspect_table(fixed_match(occ),occ,sample_book())
        self.assertEqual(result['compared_cells'],12)
        self.assertEqual(result['potential_differences'],0)
        self.assertEqual(result['bounded_excel_candidate']['excel_header_span'],'A7:D7')
        self.assertTrue(all(c['excel_cell'][0] in 'ABCD' for c in result['comparisons']))
        self.assertFalse(result['bounded_excel_candidate']['excel_table_candidate_range'].startswith('F'))
    def test_changed_count_does_not_move_the_row(self):
        occ=sample_word()
        clean=inspect_table(fixed_match(occ),occ,sample_book())
        changed=inspect_table(fixed_match(occ),occ,sample_book({'B9':'5'}))
        self.assertEqual(clean['compared_cells'],changed['compared_cells'])
        self.assertEqual({x['excel_cell'] for x in clean['comparisons']},
                         {x['excel_cell'] for x in changed['comparisons']})
        self.assertEqual(changed['potential_differences'],1)
        self.assertEqual([x['excel_cell'] for x in changed['comparisons'] if x['status']=='potential_difference'],['B9'])
    def test_duplicate_unresolvable_rows_stay_out(self):
        occ=sample_word(rows=[['Type','No.','Size (SF)','NRA (SF)'],
                                   ['1BR-1BA','11','873','9,603'],
                                   ['1BR-1BA','22','873','19,206']])
        xl=sample_book({'A9':'1BR-1BA','C9':'873','B9':'22','D9':'19206'})
        result=inspect_table(fixed_match(occ),occ,xl)
        self.assertEqual(result['compared_cells'],0)
        self.assertEqual(result['comparison_status'],'unverified')
    def test_wrong_scenario_blocks_comparison(self):
        occ=sample_word()
        src={'sheet':'Rent Roll','anchor_cell':'A5','anchor_label':'AS COMPLETE'}
        xl=sample_book({'A5':'AS COMPLETE'})
        outcome=inspect_table(fixed_match(occ,scenarios=['as_is'],src=src),occ,xl)
        self.assertEqual(outcome['comparison_status'],'unverified')
        self.assertTrue(outcome['scenario_validation']['blocking'])
    def test_period_not_in_same_block_blocks_comparison(self):
        occ=sample_word()
        xl=sample_book({'G6':'TTM June 2025','A6':'TTM July 2025'})
        result=inspect_table(fixed_match(occ,word_periods=['ttm june 2025']),occ,xl)
        self.assertTrue(result['period_validation']['blocking'])
        self.assertEqual(result['compared_cells'],0)
    def test_ambiguous_source_never_compared(self):
        occ=sample_word()
        m=fixed_match(occ,status='ambiguous_candidates')
        out=inspect_table(m,occ,sample_book())
        self.assertEqual(out['compared_cells'],0)
        self.assertEqual(out['comparison_status'],'unverified')
    def test_word_grid_ambiguous_never_compared(self):
        occ=sample_word();occ['reconstructed_grid']['status']='needs_alignment_review'
        out=inspect_table(fixed_match(occ),occ,sample_book())
        self.assertEqual(out['compared_cells'],0)
    def test_formula_cache_marked_preliminary(self):
        occ=sample_word();xl=sample_book({'B8':'5'});
        xl.sheets[0].cells[point('B8')].has_formula=True
        r=inspect_table(fixed_match(occ),occ,xl)
        found=[x for x in r['comparisons'] if x['excel_cell']=='B8']
        self.assertTrue(found[0]['excel_has_formula'])
        self.assertEqual(found[0]['status'],'potential_difference')
        self.assertIn('candidate_only',found[0]['certainty'])
    def test_noncontiguous_expense_period_mapping(self):
        occ=sample_word(rows=[['Expense Item','Comps','IREM','2024','2025','Budget','Forecast'],
                                   ['Electricity','136 - 418','54','828','404','899','850']],
                        table_title='OPERATING EXPENSES ($/Unit)')
        # Add an explicit joined period/brand header above the Word full-width header.
        occ['reconstructed_grid']['rows'].insert(1, {'row_index':2,'status':'provisional_sparse_alignment','cells':[
            {'column_index':5,'raw_display_text':'TTM June'},
            {'column_index':7,'raw_display_text':'Veracity'}]})
        # Shift full-width header and body to row 3/4.
        for row in occ['reconstructed_grid']['rows'][2:]:
            row['row_index']+=1
        sheet=XLSheet('ExpenseTbls','visible','xl/worksheets/sheet1.xml')
        entries={'B17':'OPERATING EXPENSES ($/Unit)','B18':'Expense Item','C18':'Expense\nComps',
                 'D18':'IREM','E18':'2022','F18':'2023','G18':'2024','H18':'TTM June 2025',
                 'I18':'Budget','J18':'Unadjusted','K18':'Veracity Forecast',
                 'B19':'Electricity','C19':'136 - 418','D19':'53.6562','E19':'0','F19':'0',
                 'G19':'827.76','H19':'403.69','I19':'899','J19':'0.02','K19':'850'}
        for addr,value in entries.items():
            r,c=point(addr);cell=XLCell(addr,r,c,value,'s' if not value[0].isdigit() else 'n')
            sheet.cells[(r,c)]=cell
            if cell.kind=='s':sheet.label_cells.append(cell)
        book=XLIndex('test.xlsx','hash',[sheet],[],[],{})
        m=fixed_match(occ,src={'sheet':'ExpenseTbls','anchor_cell':'B17','anchor_label':'OPERATING EXPENSES ($/Unit)'})
        clean=inspect_table(m,occ,book)
        self.assertEqual(clean['potential_differences'],0)
        self.assertEqual(clean['compared_cells'],7)
        self.assertEqual(clean['bounded_excel_candidate']['header_method'],
                         'strict_semantic_columns_with_explicit_years_and_periods')
        self.assertIn('H19',{c['excel_cell'] for c in clean['comparisons']})
        self.assertNotIn('E19',{c['excel_cell'] for c in clean['comparisons']})
        sheet.cells[point('H19')].value='500'
        altered=inspect_table(m,occ,book)
        self.assertEqual([x['excel_cell'] for x in altered['comparisons'] if x['status']=='potential_difference'],['H19'])
        sheet.cells[point('H18')].value='TTM July 2025'
        conflict=inspect_table(m,occ,book)
        self.assertEqual(conflict['compared_cells'],0)

    def test_proforma_period_and_per_unit_headers(self):
        occ=sample_word(rows=[['Base Rental Income','$8,673,600','$34,694']],
                        table_title='SUMMARY OF PRO FORMA OPERATIONS')
        occ['reconstructed_grid']['rows'].insert(1,{'row_index':2,'status':'provisional_sparse_alignment','cells':[
            {'column_index':2,'raw_display_text':'FY 2026'},{'column_index':3,'raw_display_text':'$/Unit'}]})
        occ['reconstructed_grid']['rows'][2]['row_index']=3
        sheet=XLSheet('ProForma','visible','xl/worksheets/sheet1.xml')
        for addr,val in {'B6':'SUMMARY OF PRO FORMA OPERATIONS','C7':'2026','D7':'$/Unit',
                         'B8':'INCOME','B9':'Base Rental Income','C9':'8673600','D9':'34694.4'}.items():
            r,c=point(addr);cell=XLCell(addr,r,c,val,'s');sheet.cells[(r,c)]=cell;sheet.label_cells.append(cell)
        xl=XLIndex('test.xlsx','hash',[sheet],[],[],{})
        m=fixed_match(occ,src={'sheet':'ProForma','anchor_cell':'B6','anchor_label':'SUMMARY OF PRO FORMA OPERATIONS'})
        outcome=inspect_table(m,occ,xl)
        self.assertEqual(outcome['compared_cells'],3)
        self.assertEqual(outcome['potential_differences'],0)
        self.assertEqual(outcome['bounded_excel_candidate']['header_method'],'strict_proforma_fiscal_year_per_unit')

    def test_integrated_matching_and_no_pass(self):
        occ=sample_word();xl=sample_book()
        doc={'schema':'keystone-table-extraction-m1.2-direct-v1',
             'document':{'filename':'test.doc','sha256':'wordhash'},'tables':[occ],
             'unresolved_items':[],'excluded_layout_candidates':[],'summary':{}}
        matches=build(doc,xl)
        self.assertEqual(matches['matches'][0]['match_status'],'strong_identity_candidate')
        verified=verify(doc,xl,matches)
        self.assertEqual(verified['summary']['verified_pass_tables'],0)
        self.assertGreater(verified['summary']['compared_cell_candidates'],0)
    def test_repeated_occurrences_remain_distinct(self):
        occ=sample_word(key='t-001');other=sample_word(key='t-002')
        xl=sample_book()
        doc={'schema':'keystone-table-extraction-m1.2-direct-v1',
             'document':{'filename':'test.doc','sha256':'wordhash'},'tables':[occ,other],
             'unresolved_items':[],'excluded_layout_candidates':[],'summary':{}}
        tested=verify(doc,xl,build(doc,xl))
        self.assertEqual({x['extraction_id'] for x in tested['tables']},{'t-001','t-002'})
        self.assertEqual(tested['summary']['verified_pass_tables'],0)

if __name__=='__main__':unittest.main(verbosity=2)
