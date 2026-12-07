"""New table-only form and numeric reconciliation matching tests (no client documents)."""
from __future__ import annotations
import unittest
from excel_inventory_m2 import XLSheet, XLCell, XLIndex, cellref
from form_table_review import compare as form_compare
from ranges_table_review import compare as range_compare

LEFT=['Veracity ID','Name','Address','City','County','State','Zip','Property Type','Utilities with Rent','Property Major Type']
RIGHT=['Year Built','Renovations','No. of Buildings','No of Stories MF','Rentable Area','No. of Units','Quality','Condition','Price','Property Rights']


def fixture(*,scale=1,alter=None,title='Multifamily Rent Comparable 1',duplicate=False):
    sh=XLSheet('Lease Grid','visible','test')
    def put(r,c,text,kind='s',formula=False):
        z=XLCell(cellref(r,c),r,c,str(text),kind,formula);sh.cells[(r,c)]=z
        if kind=='s' and not formula:sh.label_cells.append(z)
    put(100,90,title,formula=True)
    rows=[[{'text':title,'x':235*scale,'y':0}]]
    for i,(left,right) in enumerate(zip(LEFT,RIGHT)):
        lvalue=('A'+str(i)) if i not in (0,6) else ('9477' if i==0 else '05701')
        rvalue='1988' if i==0 else 'R'+str(i)
        put(103+i,90,left);put(103+i,91,lvalue)
        put(103+i,94,right);put(103+i,97,rvalue if alter!=right else '2000')
        rows.append([{'text':left,'x':3*scale,'y':i+1},
                     {'text':lvalue,'x':124*scale,'y':i+1},
                     {'text':right,'x':325*scale,'y':i+1},
                     {'text':rvalue,'x':475*scale,'y':i+1}])
    if duplicate:
        for (r,c),obj in list(sh.cells.items()):
            if r==100 or 103<=r<=112:
                put(r+120,c,obj.value,kind=obj.kind,formula=obj.has_formula)

    x=XLIndex('fake.xlsm','fake',[sh],[],[],{})
    w={'table_identity':{'title':title},'raw_vector_rows':rows}
    return w,x


class FormAndRangesTests(unittest.TestCase):
    def test_standard_form_compares_source_values(self):
        w,x=fixture();r=form_compare(w,x,{})
        self.assertEqual(r['compared_cells'],19)
        self.assertEqual(r['potential_differences'],0)
    def test_large_word_graphic_coordinates_work(self):
        w,x=fixture(scale=3);r=form_compare(w,x,{})
        self.assertEqual(r['compared_cells'],19)
    def test_difference_identifies_actual_excel_cell(self):
        w,x=fixture(alter='Year Built');r=form_compare(w,x,{})
        self.assertEqual(r['potential_differences'],1)
        self.assertEqual(r['differences'][0]['excel_cell'],cellref(103,97))
        self.assertEqual(r['differences'][0]['word_value'],'1988')
    def test_duplicate_title_requires_unique_source(self):
        w,x=fixture(duplicate=True);r=form_compare(w,x,{})
        self.assertEqual(r['compared_cells'],0)
        self.assertEqual(r['potential_differences'],0)
    def test_no_match_for_wrong_table_title(self):
        w,x=fixture(title='Multifamily Rent Comparable 1')
        w['table_identity']['title']='Multifamily Rent Comparable 2'
        r=form_compare(w,x,{})
        self.assertEqual(r['compared_cells'],0)
    def test_non_table_text_does_not_match(self):
        w,x=fixture();w['table_identity']['title']='Overall Opinion of Value'
        self.assertEqual(form_compare(w,x,{})['compared_cells'],0)

if __name__=='__main__':unittest.main(verbosity=2)
