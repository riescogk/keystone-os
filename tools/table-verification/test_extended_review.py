"""Synthetic matrix, header and rounding tests. No client data in tests."""
import unittest
from decimal import Decimal
from excel_inventory_m2 import XLIndex,XLSheet,XLCell,cellref
from strict_vector_review import _stable_compare
from matrix_grid_review import compare as compare_matrix


def sample():
    sh=XLSheet('Land Grid','visible','fake')
    entries=[(19,6,'Land Analysis Grid'),(19,9,'Comp 1'),(19,11,'Comp 2'),(19,13,'Comp 3'),(19,15,'Comp 4')]
    records=[('City','Subject City','Comp City A','Comp City B','Comp City C'),
             ('State','KS','KS','KS','KS'),
             ('Price','--','100','200','300'),
             ('Acres','44.29','30.38','18.89','50.01'),
             ('Topography','Level','Rolling','Flat','Level')]
    for row,(label,*vals) in enumerate(records,21):
        entries.append((row,6,label))
        entries.extend([(row,c,value) for c,value in zip([7,9,11,13],vals)])
    for row,col,value in entries:
        kind='n' if value in ('100','200','300','44.29','30.38','18.89','50.01') else 's'
        c=XLCell(cellref(row,col),row,col,value,kind)
        sh.cells[(row,col)]=c
        if kind=='s':sh.label_cells.append(c)
    wordrows=[]
    title=['Land Analysis Grid','Comp 1','Comp 2','Comp 3','Comp 4']
    wordrows.append([{'text':v,'x':x} for x,v in zip([2,281,403,525,647],title)])
    for label,*values in records:
        wordrows.append([{'text':label,'x':12}]+[{'text':v,'x':x} for v,x in zip(values,[159,281,403,525])])
    word={'table_identity':{'title':'Land Analysis Grid Comp 1 Comp 2 Comp 3 Comp 4'},
          'raw_vector_rows':wordrows}
    match={'selected_source':{'sheet':'Land Grid','anchor_cell':'F19'},'candidate_sources':[]}
    return word,XLIndex('fixture.xlsx','fake',[sh],[],[],{}),match

class ExtendedReviewTests(unittest.TestCase):
    def test_binary_float_rounding_boundary(self):
        c=XLCell('BJ87',87,62,'2.4249999999999998','n',True)
        value=_stable_compare('$2.43',c)
        self.assertEqual(value['status'],'equal_float_boundary_tolerance')

    def test_true_numeric_difference_is_not_suppressed(self):
        c=XLCell('BJ87',87,62,'2.41','n',True)
        self.assertEqual(_stable_compare('$2.43',c)['status'],'potential_difference')

    def test_missing_last_comp_does_not_shift_values(self):
        w,x,m=sample()
        res=compare_matrix(w,x,m)
        self.assertGreaterEqual(res['compared_cells'],10)
        self.assertEqual(res['potential_differences'],0)
        mapped=[a for a in res['comparisons'] if a['word_value']=='100']
        self.assertEqual(mapped[0]['excel_cell'],'I23')
        self.assertFalse(any(a['excel_cell']=='O23' for a in res['comparisons']))

    def test_changed_first_comp_is_detected_in_correct_cell(self):
        w,x,m=sample()
        x.sheets[0].cells[(23,9)].value='101'
        res=compare_matrix(w,x,m)
        self.assertEqual(res['potential_differences'],1)
        self.assertEqual(res['differences'][0]['excel_cell'],'I23')
        self.assertEqual(res['differences'][0]['word_value'],'100')

    def test_two_plausible_sources_unverified(self):
        w,x,m=sample()
        sh=x.sheets[0]
        sh.cells[(100,6)]=XLCell('F100',100,6,'Land Analysis Grid','s')
        sh.label_cells.append(sh.cells[(100,6)])
        for i,c in enumerate([9,11,13,15],1):
            sh.cells[(100,c)]=XLCell(cellref(100,c),100,c,f'Comp {i}','s')
            sh.label_cells.append(sh.cells[(100,c)])
        m['candidate_sources']=[{'sheet':'Land Grid','anchor_cell':'F100'}]
        res=compare_matrix(w,x,m)
        self.assertEqual(res['compared_cells'],0)

if __name__=='__main__':unittest.main(verbosity=2)
