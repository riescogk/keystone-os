"""Local private Keystone Table Audit web app. No cloud uploads by default.

Runs only on 127.0.0.1, not reachable from other computers. Supports large
legacy .doc + .xlsm files without Vercel's request-size limits. No dependencies
for offline mode; optional OpenAI via OPENAI_API_KEY; optional PDF vision via
Microsoft Word on Windows and `pip install pymupdf`.
"""
from __future__ import annotations
from email.parser import BytesParser
from email.policy import default
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from threading import Thread, Lock
from tempfile import TemporaryDirectory
import argparse, io, json, os, secrets, time, traceback, urllib.parse
from smart_review import run_review

MAX_POST=210*1024*1024
JOBS={}
LOCK=Lock()
TOKEN=secrets.token_urlsafe(32)
FORM_HTML=r'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Keystone | Smart Table Audit</title>
<style>
:root{--ink:#182841;--slate:#536982;--line:#dfe7f0;--blue:#185d98}*{box-sizing:border-box}
body{margin:0;background:#f4f7fc;color:var(--ink);font:15px/1.5 'Segoe UI',Arial,sans-serif}
header{background:linear-gradient(112deg,#0d1b2c,#1d3959);color:white;padding:30px 22px}
header>div,main{max-width:1050px;margin:auto}h1{font-size:29px;letter-spacing:-.03em;margin:2px 0}header p{color:#cfdae7;margin:0}
main{padding:27px 20px 60px}.grid{display:grid;grid-template-columns:1.1fr .9fr;gap:18px}@media(max-width:750px){.grid{grid-template-columns:1fr}}
.box{background:white;border:1px solid var(--line);border-radius:14px;padding:24px;box-shadow:0 6px 22px #2942660a}
h2{font-size:19px;margin:0 0 17px}.field{margin:17px 0}label.file{font-weight:600;display:block;margin-bottom:6px}input[type=file]{width:100%;border:1px dashed #afbdd0;padding:14px;border-radius:8px;background:#f9fbfe}
.desc{font-size:12px;color:var(--slate)}.check{display:flex;gap:9px;align-items:flex-start;margin:11px 0}.check input{margin-top:4px}
button{border:0;background:var(--blue);color:#fff;padding:13px 22px;border-radius:9px;font-weight:700;cursor:pointer;font-size:14px}button:disabled{opacity:.55;cursor:not-allowed}
.pill{display:inline-block;border:1px solid #bbcadc;background:#eff4fc;padding:4px 10px;border-radius:99px;font-size:12px;color:#34516e}
#status{white-space:pre-wrap;font-size:13px;line-height:1.6;color:#385171;min-height:50px;max-height:180px;overflow:auto} .subtle{color:var(--slate);font-size:13px}
.metrics{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}.metric{padding:11px 14px;border:1px solid var(--line);border-radius:9px;min-width:128px}.metric b{font-size:23px;display:block}
a{color:#075798;font-weight:600}.warning{border-left:3px solid #cd9950;background:#fff8eb;padding:13px;margin-top:15px;border-radius:6px}
</style></head><body><header><div><span class="pill">PRIVATE • LOCAL REVIEW</span><h1>Keystone Table Verification</h1><p>Compare Word tables with Excel source tables. Nothing outside tables.</p></div></header>
<main><div class="grid"><section class="box"><h2>Start a table review</h2>
<form id="form"><div class="field"><label class="file" for="word">Word appraisal report</label><input id="word" name="word" type="file" accept=".doc,.docx" required></div>
<div class="field"><label class="file" for="excel">Excel calculation workbook</label><input id="excel" name="excel" type="file" accept=".xlsx,.xlsm" required></div>
<div class="field"><label class="file" for="pdf">Optional Word-exported PDF</label><input id="pdf" name="pdf" type="file" accept=".pdf"><p class="desc">For more accurate visual page evidence. The app can try Microsoft Word itself on Windows if this is omitted.</p></div>
<div class="check"><input id="render" name="render" type="checkbox" checked><label for="render"><strong>Read tables as they appear in Word</strong><div class="desc">Recommended. Uses Microsoft Word on Windows to build a temporary visual page representation. Requires PyMuPDF: <code>python -m pip install pymupdf</code>. If unavailable, uses existing native/vector extraction and reports the gap.</div></label></div>
<div class="check"><input id="ai" name="ai" type="checkbox" __AI_DISABLED__><label for="ai"><strong>Use AI on difficult tables</strong><div class="desc">__AI_AVAILABILITY__ Sends approved Word table evidence and corresponding Excel snippets to OpenAI. Only enable with explicit permission for client data; requests may incur charges.</div></label></div>
<div class="check"><input id="visual" name="visual" type="checkbox"><label for="visual"><strong>Visually identify tables on every Word page (AI)</strong><div class="desc">For borderless or pasted-image tables. Requires the AI checkbox and a Word-exported PDF; sends entire rendered Word page images externally, one page at a time. Can incur substantial API costs. Other document content visible on these pages is also transmitted, but not reviewed.</div></label></div>
<div class="field"><label class="file" for="pages">Maximum Word pages sent for AI table recognition</label><input id="pages" type="number" value="180" min="1" max="500" style="padding:8px;width:105px;border:1px solid var(--line);border-radius:7px"><p class="desc">Only applies when the AI visual page option is checked. Pages that were not scanned remain explicitly unverified.</p></div>
<div class="field"><label class="file" for="limit">Maximum AI table calls</label><input id="limit" type="number" value="100" min="1" max="400" style="padding:8px;width:105px;border:1px solid var(--line);border-radius:7px"><p class="desc">Each difficult table can require an API call and incur charges. Unreviewed tables remain listed as not compared.</p></div>
<button id="start">Review Tables</button><p class="desc">The original files are read-only. Macros, formulas and external links are never executed by the comparison code.</p></form></section>
<section class="box"><h2>Review activity</h2><div id="status">Select the two source files and start. The first pass works without AI.</div>
<div id="results" hidden><h2>Results</h2><div class="metrics" id="metrics"></div><p class="warning" id="warning"></p><p><a id="open" target="_blank">Open detailed table report</a></p><p><a id="download">Download JSON + CSV + HTML results</a></p></div>
<hr style="border:0;border-top:1px solid var(--line);margin:24px 0"><h2>Review rules</h2><p class="subtle">Word and Excel table identity comes first, then row/cell comparison. Every difference displays the Word value and actual Excel cell. Unmatched or unreadable tables are clearly listed. Zero differences is never called a full report pass.</p><p class="subtle"><strong>Deployment:</strong> this workstation runs locally so large .doc/.xlsm reports do not cross a web-host upload limit. It is an independent module and does not alter the live Keystone site.</p>
</section></div></main>
<script>
const csrf='__CSRF__',form=document.getElementById('form'),start=document.getElementById('start'),status=document.getElementById('status'),result=document.getElementById('results');
const show=(s)=>{status.textContent=s;status.scrollTop=status.scrollHeight;};
let logs=[];
form.onsubmit=async(ev)=>{
 ev.preventDefault();result.hidden=true;start.disabled=true;logs=['Uploading source files to the local review process...'];show(logs.join('\n'));
 let data=new FormData();data.append('word',document.getElementById('word').files[0]);data.append('excel',document.getElementById('excel').files[0]);
 if(document.getElementById('pdf').files[0])data.append('pdf',document.getElementById('pdf').files[0]);
 data.append('render',document.getElementById('render').checked?'1':'0');data.append('ai',document.getElementById('ai').checked?'1':'0');data.append('visual',document.getElementById('visual').checked?'1':'0');data.append('limit',document.getElementById('limit').value);data.append('pages',document.getElementById('pages').value);
 try{
 let r=await fetch('/api/run',{method:'POST',headers:{'X-Local-Token':csrf},body:data});let j=await r.json();if(!r.ok)throw Error(j.error||'Upload failed');let id=j.id;
 while(true){
  await new Promise(res=>setTimeout(res,1300));r=await fetch('/api/status?id='+encodeURIComponent(id));j=await r.json();
  show((j.logs||[]).join('\n'));
  if(j.status==='failed')throw Error(j.error||'Review failed');
  if(j.status==='done'){
   let s=j.summary;
   document.getElementById('metrics').innerHTML=[['Word tables with checks',s.tables_compared+'/'+s.table_candidates],['Grid-aligned cells',s.deterministic_cells],['Other matched cells',s.structured_cells],['Vision/AI cells',s.ai_cells],['Differences',s.potential_differences],['Visual Word tables',s.Word_visual_table_candidates],['AI visual tables',s.AI_Word_vision_tables]].map(([k,v])=>'<div class="metric"><small>'+k+'</small><b>'+v+'</b></div>').join('');
   let note=s.potential_differences?'Potential discrepancies found; inspect the actual Word/Excel cells.':'No differences detected in checked cells; this is NOT a complete report pass.';
   if(s.Word_render_status!=='rendered')note+=' Word visual table extraction: '+(s.Word_render_reason||s.Word_render_status)+'.';
   if(s.AI_requested&&s.AI_Word_vision_pages_scanned===0)note+=' No AI Word pages were visually scanned.';
   document.getElementById('warning').textContent=note+' Unchecked tables and cached formulas remain unverified.';
   document.getElementById('open').href='/api/report?id='+encodeURIComponent(id);
   document.getElementById('download').href='/api/download?id='+encodeURIComponent(id);
   result.hidden=false;break;
  }
 }
 }catch(e){show(status.textContent+'\nERROR: '+e.message);}finally{start.disabled=false;}
};
</script></body></html>'''


def _job_runner(id:str,files:dict,options:dict):
    job=JOBS[id]
    def progress(text):
        with LOCK:
            job['logs'].append(text[:240])
            if len(job['logs'])>150:job['logs']=job['logs'][-150:]
    try:
        with TemporaryDirectory(prefix='keystone-review-local-') as folder:
            d=Path(folder);paths={}
            for name,obj in files.items():
                p=d/obj['filename'];p.write_bytes(obj['data']);paths[name]=p
            dest=d/'results'
            report=run_review(paths['word'],paths['excel'],dest,
                ai=options['ai'],visual=options['visual'],render_word=options['render'],word_pdf=paths.get('pdf'),
                max_ai_tables=options['limit'],max_ai_pages=options['pages'],progress=progress)
            result_zip=(dest/'download_results.zip').read_bytes()
            html_result=(dest/'table_audit.html').read_bytes()
            with LOCK:
                job.update({'status':'done','summary':report['summary'],
                            'download':result_zip,'html':html_result})
    except Exception as ex:
        progress('Review failed: '+str(ex))
        with LOCK:job.update({'status':'failed','error':str(ex)[:350]})


class Handler(BaseHTTPRequestHandler):
    server_version='KeystonePrivateAudit/1.0'
    def log_message(self,fmt,*args):pass
    def send_data(self,data:bytes,mime:str='application/octet-stream',status:int=200,extra:dict|None=None):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'unsafe-inline' 'self'; script-src 'unsafe-inline' 'self'; object-src 'none'")
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers();self.wfile.write(data)
    def json(self,data,status=200):self.send_data(json.dumps(data).encode(),'application/json; charset=utf-8',status)
    def do_GET(self):
        uri=urllib.parse.urlsplit(self.path);p=uri.path
        if p=='/':return self.send_data(FORM_HTML.replace('__CSRF__',TOKEN).replace('__AI_DISABLED__', '' if os.environ.get('OPENAI_API_KEY') else 'disabled').replace('__AI_AVAILABILITY__', '' if os.environ.get('OPENAI_API_KEY') else 'AI key not configured; set OPENAI_API_KEY and restart.').encode(),'text/html; charset=utf-8')
        params=urllib.parse.parse_qs(uri.query);id=params.get('id',[''])[0]
        with LOCK:job=JOBS.get(id)
        if not job:return self.json({'error':'Unknown or expired review'},404)
        if p=='/api/status':
            with LOCK:body={k:job.get(k) for k in ('status','error','logs','summary')}
            return self.json(body)
        if job.get('status')!='done':return self.json({'error':'Review not finished'},409)
        if p=='/api/download':return self.send_data(job['download'],'application/zip',extra={'Content-Disposition':'attachment; filename="keystone-table-review.zip"'})
        if p=='/api/report':return self.send_data(job['html'],'text/html; charset=utf-8')
        return self.json({'error':'Route not found'},404)
    def do_POST(self):
        if self.path!='/api/run':return self.json({'error':'Route not found'},404)
        origin=self.headers.get('Origin','')
        if origin and origin not in ('http://127.0.0.1:'+str(self.server.server_port), 'http://localhost:'+str(self.server.server_port)):
            return self.json({'error':'Invalid Origin'},403)
        if not secrets.compare_digest(self.headers.get('X-Local-Token',''),TOKEN):return self.json({'error':'Local session token required'},403)
        try:total=int(self.headers.get('Content-Length','0'))
        except ValueError:return self.json({'error':'Invalid request size'},400)
        if not 1<=total<=MAX_POST:return self.json({'error':'Input size limit exceeded (210 MB)'},413)
        ctype=self.headers.get('Content-Type','')
        if 'multipart/form-data' not in ctype or 'boundary=' not in ctype:return self.json({'error':'Expected file upload'},400)
        try:
            message=BytesParser(policy=default).parsebytes(
               b'Content-Type: '+ctype.encode('utf8')+b'\r\nMIME-Version: 1.0\r\n\r\n'+self.rfile.read(total))
            entries={}
            for part in message.iter_parts():
                name=part.get_param('name',header='content-disposition')
                if not name:continue
                entries[name]=(part.get_filename(),part.get_payload(decode=True))
            files={}
            for name,exts in [('word',{'.doc','.docx'}),('excel',{'.xlsm','.xlsx'}),('pdf',{'.pdf'})]:
                filename,blob=entries.get(name,(None,None))
                if blob is None:
                    if name=='pdf':continue
                    return self.json({'error':'Missing '+name+' upload'},400)
                suffix=Path(filename or '').suffix.lower()
                if suffix not in exts:return self.json({'error':f'Unsupported {name} extension'},400)
                if not blob:return self.json({'error':'Empty upload'},400)
                safe_name=Path((filename or '').replace('\\','/')).name
                if not safe_name or '/' in safe_name or '\x00' in safe_name or safe_name in ('.','..'):
                    return self.json({'error':'Invalid filename'},400)
                files[name]={'data':blob,'suffix':suffix,'filename':safe_name}
            options={'render':entries.get('render',(None,b'1'))[1]==b'1',
                     'ai':entries.get('ai',(None,b'0'))[1]==b'1',
                     'visual':entries.get('visual',(None,b'0'))[1]==b'1',
                     'limit':max(1,min(400,int((entries.get('limit',(None,b'100'))[1] or b'100').decode('ascii')))),
                     'pages':max(1,min(500,int((entries.get('pages',(None,b'180'))[1] or b'180').decode('ascii'))))}
        except Exception as exc:return self.json({'error':'Unable to parse upload: '+str(exc)[:180]},400)
        id=secrets.token_urlsafe(15)
        with LOCK:
            if len(JOBS)>20:
                old=next(iter(JOBS));JOBS.pop(old,None)
            JOBS[id]={'status':'running','logs':['Files received locally. Starting read-only review...'],'summary':None,'error':None}
        Thread(target=_job_runner,args=(id,files,options),daemon=True).start()
        return self.json({'id':id},202)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',type=int,default=8765)
    a=p.parse_args()
    if not 1024<=a.port<65535:raise ValueError('Port outside allowed range')
    server=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    print('Keystone Table Audit running at http://127.0.0.1:'+str(a.port),flush=True)
    print('Bound only to your computer. Press Ctrl+C to stop.',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
