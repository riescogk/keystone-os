"""Read-only OOXML indexer for Excel .xlsx/.xlsm source identity matching.

Uses only Python standard library. NEVER executes macros, formulas, links or external
relationships. Reads cached values as evidence of sheet labels, NOT recalculated truth.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import hashlib, io, posixpath, re, zipfile
import xml.etree.ElementTree as ET

S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/package/2006/relationships'
X='{'+S+'}'
MAX_BOOK_BYTES=130*1024*1024
MAX_SHEET_XML=42*1024*1024
MAX_SSTR_XML=25*1024*1024
MAX_SHEETS=150
MAX_LABELS=450_000
MAX_CELLS_PER_SHEET=300_000
CELL_RE=re.compile(r'^\$?([A-Z]{1,3})\$?(\d{1,7})$',re.I)
RANGE_RE=re.compile(r'^\$?[A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?$',re.I)

def canon(value:str)->str:
    return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9]+',' ',str(value or '').lower())).strip()

def colnum(alpha:str)->int:
    total=0
    for c in alpha.upper(): total=total*26+ord(c)-64
    return total

def colletters(col:int)->str:
    result=''
    while col:
        col,r=divmod(col-1,26);result=chr(65+r)+result
    return result

def point(ref:str)->tuple[int,int]:
    m=CELL_RE.fullmatch(ref)
    if not m:raise ValueError('Invalid cell reference: '+str(ref))
    r=int(m.group(2));c=colnum(m.group(1))
    if not 1<=r<=1048576 or not 1<=c<=16384: raise ValueError('Excel coordinate out of bounds')
    return r,c

def cellref(r:int,c:int)->str:return f'{colletters(c)}{r}'

def parse_range(value:str)->tuple[int,int,int,int]:
    if not RANGE_RE.fullmatch(value):raise ValueError('Invalid Excel range')
    a,*b=value.upper().replace('$','').split(':');r1,c1=point(a);r2,c2=point(b[0]) if b else (r1,c1)
    if r1>r2 or c1>c2:raise ValueError('Reversed Excel range')
    return r1,c1,r2,c2

def a1_range(r1:int,c1:int,r2:int,c2:int)->str:
    return cellref(r1,c1)+(':'+cellref(r2,c2) if r1!=r2 or c1!=c2 else '')

@dataclass
class XLCell:
    address:str
    row:int
    col:int
    value:str
    kind:str
    has_formula:bool=False

@dataclass
class XLSheet:
    name:str
    state:str
    path:str
    cells:dict[tuple[int,int],XLCell]=field(default_factory=dict)
    label_cells:list[XLCell]=field(default_factory=list)
    # Bounds of candidate title search windows only. NOT certified table ranges.
    def window(self, anchor:XLCell, rows:int=28, cols:int=16)->str:
        end_row=min(1048576,anchor.row+rows)
        end_col=min(16384,anchor.col+cols)
        return a1_range(anchor.row,anchor.col,end_row,end_col)

@dataclass
class DefinedRange:
    name:str
    sheet:str
    address:str
    origin:str='workbook_defined_name'

@dataclass
class XLIndex:
    filename:str
    sha256:str
    sheets:list[XLSheet]
    names:list[DefinedRange]
    warnings:list[str]
    metadata:dict

    def sheet_by_name(self,name:str)->XLSheet|None:
        return next((s for s in self.sheets if s.name==name),None)

def _resolve_target(target:str)->str:
    # OOXML /xl/worksheets/sheet1.xml is package absolute; otherwise relative to xl/.
    return posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'xl/'+target)

def _shared_strings(z:zipfile.ZipFile)->list[str]:
    if 'xl/sharedStrings.xml' not in z.namelist():return []
    fi=z.getinfo('xl/sharedStrings.xml')
    if fi.file_size>MAX_SSTR_XML:raise ValueError('SharedStrings XML exceeds safety limit')
    root=ET.fromstring(z.read(fi))
    return [''.join(t.text or '' for t in si.iter(X+'t')) for si in root]

def _sheet_cells(z:zipfile.ZipFile,name:str,state:str,path:str,shared:list[str]):
    fi=z.getinfo(path)
    if fi.file_size>MAX_SHEET_XML:raise ValueError('Sheet XML exceeds safety limit: '+name)
    sheet=XLSheet(name,state,path)
    count=0
    # iterparse through a single expanded sheet; releases row memory continuously.
    with z.open(path) as fh:
        context=ET.iterparse(fh,events=('start','end'))
        stack=[]
        for event,node in context:
            if event=='start':
                stack.append(node)
                continue
            if node.tag==X+'c':
                addr=node.get('r','')
                try:r,c=point(addr)
                except ValueError:
                    stack.pop();continue
                count+=1
                if count>MAX_CELLS_PER_SHEET:raise ValueError('Too many cells in sheet '+name)
                vt=node.get('t','n')
                v=node.find(X+'v');raw=v.text if v is not None and v.text is not None else ''
                formula=node.find(X+'f') is not None
                if vt=='s':
                    try:value=shared[int(raw)]
                    except (IndexError,ValueError):value=''
                elif vt=='inlineStr':value=''.join(t.text or '' for t in node.iter(X+'t'))
                elif vt=='str':value=raw
                elif vt=='e':value=''
                else:value=raw
                if value and len(value)<1000:
                    cell=XLCell(addr,r,c,value,vt,formula)
                    sheet.cells[(r,c)]=cell
                    # Reject formula derived titles as proof of a stable source anchor.
                    if vt in ('s','inlineStr','str') and not formula and len(value.strip())>=3:
                        sheet.label_cells.append(cell)
                stack.pop()
                node.clear()
                continue
            if node.tag==X+'row':
                node.clear()
            if stack:stack.pop()
    return sheet,count

def _defined_ranges(root:ET.Element,sheets:list[XLSheet])->list[DefinedRange]:
    defs=root.find(X+'definedNames');found=[]
    if defs is None:return found
    for entry in defs:
        key=entry.get('name','')
        if not key or key.startswith('_xlnm.'):continue
        src=(entry.text or '').strip()
        # Only direct, single contiguous worksheet ranges. No formulas, unions, external links.
        m=re.fullmatch(r"(?:'((?:[^']|'')+)'|([^'!]+))!([\$A-Za-z0-9:]+)",src)
        if not m:continue
        sheet=(m.group(1) or m.group(2)).replace("''", "'")
        expr=m.group(3)
        try:parse_range(expr)
        except ValueError:continue
        if next((s for s in sheets if s.name==sheet),None):
            found.append(DefinedRange(key,sheet,expr.replace('$','')))
    return found

def open_workbook(path:Path)->XLIndex:
    path=Path(path)
    if path.suffix.lower() not in ('.xlsx','.xlsm'):raise ValueError('Expected .xlsx or .xlsm')
    if path.stat().st_size>MAX_BOOK_BYTES:raise ValueError('Workbook exceeds size limit')
    sha=hashlib.sha256(path.read_bytes()).hexdigest();warn=[]
    with zipfile.ZipFile(path) as z:
        files=z.namelist()
        if len(files)>18000 or 'xl/workbook.xml' not in files:raise ValueError('Invalid or excessive OOXML workbook')
        if 'xl/vbaProject.bin' in files:warn.append('VBA macro bytes are ignored; no macros executed')
        if any('externalLink' in s for s in files):warn.append('External workbook links ignored; cached cells only')
        root=ET.fromstring(z.read('xl/workbook.xml'))
        relroot=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        rels={x.get('Id'):_resolve_target(x.get('Target','')) for x in relroot if x.get('TargetMode')!='External'}
        shroot=root.find(X+'sheets');elements=list(shroot) if shroot is not None else []
        if len(elements)>MAX_SHEETS:raise ValueError('Workbook exceeds sheet limit')
        shared=_shared_strings(z)
        sheets=[];total=0
        for item in elements:
            rid=item.get('{'+R+'}id')
            spath=rels.get(rid,'')
            if not spath.startswith('xl/worksheets/') or spath not in files:continue
            sheet,count=_sheet_cells(z,item.get('name',''),item.get('state','visible'),spath,shared)
            total+=len(sheet.label_cells)
            if total>MAX_LABELS:raise ValueError('Too many label cells')
            sheets.append(sheet)
        named=_defined_ranges(root,sheets)
        return XLIndex(path.name,sha,sheets,named,warn,
                       {'total_sheets':len(sheets),'total_named_simple_ranges':len(named),
                        'total_text_labels':total,'reader':'stdlib OOXML cached values; read-only',
                        'note':'Formula results may be stale; macros and external links never executed'})
