"""Optional genuine visual Word pages for the AI reviewer, no LibreOffice.

On Windows with desktop Microsoft Word installed, export a *temporary* PDF via
Word COM read-only. No Word/PDF/Excel original is modified. On any OS you can
supply an optional existing PDF exported from the very same Word report.
Requires `pip install pymupdf` only for selecting/rendering visual pages.
"""
from __future__ import annotations
import base64, os, subprocess, tempfile, re
from pathlib import Path
from excel_inventory_m2 import canon

PS_SCRIPT = Path(__file__).with_name('word_to_pdf.ps1')


def word_to_temp_pdf(word:Path,output:Path)->tuple[bool,str]:
    if os.name!='nt':return False,'Microsoft Word visual export requires Windows; optional PDF may be supplied instead.'
    if not PS_SCRIPT.is_file():return False,'Word export script not found'
    try:
        result=subprocess.run(['powershell.exe','-STA','-NoProfile','-NonInteractive',
             '-ExecutionPolicy','Bypass','-File',str(PS_SCRIPT),'-InputFile',str(word.resolve()),
             '-OutputFile',str(output.resolve())],capture_output=True,text=True,timeout=180)
        if result.returncode or not output.is_file():
            detail=(result.stderr or result.stdout or '').strip()
            # Keep the actionable first line; never fill the UI with a
            # truncated PowerShell trace that conceals the failure reason.
            marker='WORD_PDF_EXPORT_FAILED'
            if marker in detail:
                detail=detail[detail.index(marker):].splitlines()[0]
            else:
                detail=' '.join(detail.splitlines()[:2])
            if not detail:
                detail='Word did not produce the temporary PDF.'
            return False, (detail[:260]+'; export the SAME Word report as PDF and upload it in the optional PDF field.')
        return True,'Rendered temporary PDF using Microsoft Word; source unchanged.'
    except subprocess.TimeoutExpired:
        return False,'Word PDF export timed out; open the Word file manually and upload its PDF export.'
    except OSError as ex:
        return False,f'Cannot start PowerShell Word export: {ex}; upload a PDF exported from the same Word file.'


class VisualPages:
    def __init__(self,pdf_path:Path):
        try:import fitz
        except ImportError:
            raise RuntimeError('Install pymupdf to enable visual Word page review: pip install pymupdf')
        self.fitz=fitz
        self.doc=fitz.open(str(pdf_path))
        if len(self.doc)>900:raise ValueError('Excessive PDF page count')
        self.page_texts=[canon(p.get_text('text')) for p in self.doc]

    def locate(self,item:dict,max_pages:int=2)->list[tuple[int,str]]:
        """Page hints are scored, never called verified table anchors."""
        title=canon((item.get('table_identity') or {}).get('title') or '')
        if len(title)<9:return []
        # Restrict to distinctive title words. If repeated, do not guess which
        # occurrence corresponds to a given identical Data-stream image.
        matches=[i for i,t in enumerate(self.page_texts) if title in t]
        if len(matches)>max_pages:return []
        if not matches:
            words=[v for v in title.split() if len(v)>=5]
            if len(words)<2:return []
            scored=[(sum(1 for v in words if v in t),i) for i,t in enumerate(self.page_texts)]
            top=max((n for n,_ in scored),default=0)
            if top<max(2,len(words)-1):return []
            matches=[i for n,i in scored if n==top]
            if len(matches)>max_pages:return []
        result=[]
        for index in matches[:max_pages]:
            page=self.doc[index]
            # Send only a small table-focused crop, never an entire appraisal page.
            title=(item.get('table_identity') or {}).get('title') or ''
            search=page.search_for(title)
            if len(search)!=1:continue
            heading=search[0]
            region=self.fitz.Rect(max(0,heading.x0-25),max(0,heading.y0-15),
                   page.rect.width,min(page.rect.height,heading.y0+520))
            if region.width<150 or region.height<100:continue
            pix=page.get_pixmap(matrix=self.fitz.Matrix(1.65,1.65),clip=region,alpha=False)
            blob=pix.tobytes('png')
            if len(blob)>5_000_000:continue
            result.append((index+1,base64.b64encode(blob).decode('ascii')))
        return result

    def close(self):self.doc.close()
