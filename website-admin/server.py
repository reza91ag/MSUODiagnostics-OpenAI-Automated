"""Private MSUO web content console. GitHub is the canonical store."""
import argparse, base64, html, http.server, json, os, re, secrets, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from http.cookies import SimpleCookie
from collections import deque
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).parent
OWNER='reza91ag'
SITE='MSUODiagnostics-OpenAI-Automated'
DOCS='MSUO-Developer-API-Documentation'
PUBLIC='https://docs.msuo-runtime.io'
PAGES={
 'home':(SITE,'homepage/index.html','MSUO homepage','https://www.msuo-runtime.io/'),
 'methodology':(SITE,'homepage/methodology.html','Methodology','https://www.msuo-runtime.io/methodology/'),
 'guide':(SITE,'license-manager/wwwroot/getting-started.html','SDK getting started','https://sdk.msuo-runtime.io/getting-started'),
}
ORIGINS={'https://admin.msuo-runtime.io','http://127.0.0.1:8767','http://localhost:8767'}
SPAN=re.compile(r'(<span style="left:[^"]+">)(.*?)(</span>)',re.S)
PAPER=re.compile(r'<article class="paper"[^>]*>.*?</article>',re.S)
MAX_BODY=6*1024*1024
SESSIONS={}; LOCK=threading.RLock(); PUBLISH_LOCK=threading.Lock(); LOGIN_ATTEMPTS=deque()

class ApiError(Exception):
 def __init__(self,status,message): super().__init__(message); self.status=status

class GitHub:
 def __init__(self,token):self.token=token
 def req(self,path,method='GET',data=None,raw=False):
  url='https://api.github.com'+path
  headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github.raw+json' if raw else 'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'MSUO-Website-Admin'}
  if data is not None:headers['Content-Type']='application/json'
  request=urllib.request.Request(url,method=method,headers=headers,data=None if data is None else json.dumps(data).encode())
  try:
   with urllib.request.urlopen(request,timeout=45) as response:
    result=response.read(12*1024*1024+1)
    if len(result)>12*1024*1024:raise ApiError(413,'GitHub file exceeds editor size limit.')
    return result if raw else json.loads(result or b'{}')
  except urllib.error.HTTPError as ex:
   # Do not log request details, authorization, or raw GitHub error bodies.
   raise ApiError(409 if ex.code in (409,422) else 502 if ex.code>=500 else 403 if ex.code in (401,403) else 404,f'GitHub returned HTTP {ex.code}. Check repository scope and Contents: Read and write permissions.')
  except (urllib.error.URLError,TimeoutError): raise ApiError(502,'GitHub could not be reached. Try again.')
 def repo(self,repo):return f'/repos/{OWNER}/{repo}'
 def head(self,repo):return self.req(self.repo(repo)+'/git/ref/heads/main')['object']['sha']
 def file(self,repo,path,commit):
  return self.req(self.repo(repo)+'/contents/'+urllib.parse.quote(path,safe='/')+'?ref='+commit,raw=True)
 def manifest(self,commit):
  manifest=json.loads(self.file(DOCS,'page-manifest.json',commit))
  if not isinstance(manifest,list) or not manifest:raise ApiError(500,'Invalid documentation manifest.')
  return manifest
 def commit(self,repo,head,files,message):
  prefix=self.repo(repo)
  if self.head(repo)!=head:raise ApiError(409,'The website changed since you opened it. Reload before publishing.')
  parent=self.req(prefix+'/git/commits/'+head)
  entries=[]
  for path,data in files.items():
   blob=self.req(prefix+'/git/blobs','POST',{'content':base64.b64encode(data).decode(),'encoding':'base64'})
   entries.append({'path':path,'mode':'100644','type':'blob','sha':blob['sha']})
  tree=self.req(prefix+'/git/trees','POST',{'base_tree':parent['tree']['sha'],'tree':entries})
  commit=self.req(prefix+'/git/commits','POST',{'message':message,'tree':tree['sha'],'parents':[head]})
  if self.head(repo)!=head:raise ApiError(409,'A newer commit appeared while publishing. Reload and retry.')
  self.req(prefix+'/git/refs/heads/main','PATCH',{'sha':commit['sha'],'force':False})
  return commit['sha']

def locate(gh,key):
 if key in PAGES:return (*PAGES[key],None)
 if not re.fullmatch(r'doc:\d{1,3}',key or ''):raise ApiError(404,'Unknown editor page.')
 n=int(key[4:]);head=gh.head(DOCS)
 manifest=gh.manifest(head)
 item=next((x for x in manifest if x['page']==n),None)
 if item is None:raise ApiError(404,'Unknown reference page.')
 route=item['url']; path='index.html' if route=='/' else route.strip('/')+'/index.html'
 if not re.fullmatch(r'(?:reference/[a-z0-9-]+/)?index\.html',path):raise ApiError(500,'Invalid reference path.')
 return DOCS,path,item['title'],PUBLIC+route,n

def spans(source):return [html.unescape(m.group(2)) for m in SPAN.finditer(source)]
def search_index(gh):
 """Return only content that the authenticated editor can actually edit, at pinned revisions."""
 heads={repo:gh.head(repo) for repo in (SITE,DOCS)}
 jobs=[(key,repo,path,title,None) for key,(repo,path,title,url) in PAGES.items()]
 for item in gh.manifest(heads[DOCS]):
  n=item['page'];route=item['url'];path='index.html' if route=='/' else route.strip('/')+'/index.html'
  if not re.fullmatch(r'(?:reference/[a-z0-9-]+/)?index\.html',path):raise ApiError(500,'Invalid reference path.')
  jobs.append(('doc:'+str(n),DOCS,path,item['title'],n))
 def get(job):
  key,repo,path,title,n=job
  try:
   source=gh.file(repo,path,heads[repo]).decode()
   return {'key':key,'title':title,'page':n,'head':heads[repo],**({'spans':spans(source)} if n else {'source':source})}
  except (ApiError,UnicodeError):
   return {'key':key,'title':title,'page':n,'unavailable':True}
 with ThreadPoolExecutor(max_workers=6) as pool:
  return {'pages':list(pool.map(get,jobs))}

def apply_spans(source,changes,scales=None):
 matches=list(SPAN.finditer(source));scales=scales or {}; out=[];cursor=0
 for i,m in enumerate(matches):
  if i not in changes:continue
  out.append(source[cursor:m.start()])
  opening=m.group(1)
  if i in scales:opening=re.sub(r'transform:scaleX\([^)]+\)',f'transform:scaleX({scales[i]:.6f})',opening)
  out.append(opening+html.escape(changes[i],quote=False)+m.group(3));cursor=m.end()
 out.append(source[cursor:]);return ''.join(out)

def render_reference(gh,head,source,changes,page_no):
 """Use Chromium's real layout engine; preserve the other PDF pages verbatim."""
 from io import BytesIO
 from pypdf import PdfReader, PdfWriter
 from playwright.sync_api import sync_playwright
 css=gh.file(DOCS,'web-assets/reference.css',head).decode()
 def embed(m):
  asset=m.group(1)
  if not re.fullmatch(r'[a-z0-9-]+\.woff',asset):raise ApiError(500,'Unexpected reference font asset.')
  return "url('data:font/woff;base64,"+base64.b64encode(gh.file(DOCS,'web-assets/'+asset,head)).decode()+"')"
 css=re.sub(r"url\('([^']+\.woff)'\)",embed,css)
 def print_html(s):
  match=PAPER.search(s)
  if not match:raise ApiError(500,'Page has no document layout.')
  paper=match.group()
  def image(m):
   asset=m.group(1)
   if not re.fullmatch(r'page-\d+\.webp',asset):raise ApiError(500,'Unexpected reference graphic asset.')
   return 'src="data:image/webp;base64,'+base64.b64encode(gh.file(DOCS,'web-assets/'+asset,head)).decode()+'"'
  paper=re.sub(r'src="/web-assets/([^"]+)"',image,paper)
  return '<!doctype html><meta charset="utf-8"><style>'+css+'''
   @page{size:Letter;margin:0}html,body{margin:0;padding:0;background:white;min-height:0}
   .paper{margin:0;box-shadow:none;zoom:1.3333333333!important;overflow:hidden}
   @media print{.paper{zoom:1.3333333333!important}}
   </style>'''+paper
 with sync_playwright() as pw:
  browser=pw.chromium.launch(headless=True)
  page=browser.new_page(viewport={'width':816,'height':1056})
  page.route('**/*',lambda route:route.abort())
  page.set_content(print_html(source),wait_until='load')
  page.evaluate('document.fonts.ready')
  widths=page.locator('.pdf-line > span').evaluate_all('(spans)=>spans.map(s=>s.getBoundingClientRect().width)')
  if len(widths)!=len(spans(source)):raise ApiError(500,'Reference line structure mismatch.')
  candidate=apply_spans(source,changes)
  page.set_content(print_html(candidate),wait_until='load');page.evaluate('document.fonts.ready')
  natural=page.locator('.pdf-line > span').evaluate_all('(spans)=>spans.map(s=>({w:s.getBoundingClientRect().width,scale:parseFloat(getComputedStyle(s).transform.split(",")[0].replace("matrix(",""))||1}))')
  scales={}
  for i,t in changes.items():
   if not t.strip():continue
   old=widths[i];cur=natural[i]
   if cur['w']<=0:raise ApiError(400,'A changed line could not be laid out.')
   scale=cur['scale']*min(1.0,old/cur['w'])
   if scale<0.72:raise ApiError(400,f'Line {i+1} is too long for the original page. Shorten it or split the wording across existing lines.')
   scales[i]=scale
  final=apply_spans(source,changes,scales)
  page.set_content(print_html(final),wait_until='load');page.evaluate('document.fonts.ready')
  page.emulate_media(media='print')
  rendered=page.pdf(format='Letter',print_background=True,prefer_css_page_size=True,margin={'top':'0','right':'0','bottom':'0','left':'0'})
  browser.close()
 old_pdf=gh.file(DOCS,'MSUO-Developer-API.pdf',head)
 old=PdfReader(BytesIO(old_pdf));new=PdfReader(BytesIO(rendered))
 if len(new.pages)!=1 or not 1<=page_no<=len(old.pages):raise ApiError(400,'Edited page did not render as a single PDF sheet. Nothing was published.')
 original_size=old.pages[page_no-1].mediabox
 new_size=new.pages[0].mediabox
 if abs(float(new_size.width)-float(original_size.width))>1 or abs(float(new_size.height)-float(original_size.height))>1:raise ApiError(400,'PDF page dimensions changed. Nothing was published.')
 normalized=lambda value:re.sub(r'\s+','',value)
 rendered_text=normalized(new.pages[0].extract_text())
 for i,t in changes.items():
  if t.strip() and normalized(t) not in rendered_text:raise ApiError(400,f'PDF text verification failed for line {i+1}. Nothing was published.')
 writer=PdfWriter(clone_from=old)
 # Retain the original page-tree entry and replace only its visual contents/resources.
 target=writer.pages[page_no-1];replacement=writer.add_page(new.pages[0])
 from pypdf.generic import NameObject
 for name in ('/Contents','/Resources','/MediaBox','/CropBox','/Rotate','/Annots','/StructParents','/Group'):
  k=NameObject(name)
  if k in target:del target[k]
  if k in replacement:target[k]=replacement.raw_get(k)
 del writer.pages[-1]
 buf=BytesIO();writer.write(buf)
 return final.encode(),buf.getvalue()

class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,fmt,*args):pass
 def reply(self,status,body,kind='application/json; charset=utf-8',cookie=None):
  data=body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()
  self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
  self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY')
  self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Robots-Tag','noindex, nofollow')
  self.send_header('Content-Security-Policy',"default-src 'self';script-src 'self';style-src 'self' 'unsafe-inline' https:;img-src 'self' data: https:;font-src 'self' data: https:;frame-src 'self' data: blob:;connect-src 'self';object-src 'none';base-uri 'self';frame-ancestors 'none';form-action 'self'")
  if cookie:self.send_header('Set-Cookie',cookie)
  self.end_headers();self.wfile.write(data)
 def body(self):
  if self.headers.get_content_type()!='application/json':raise ApiError(415,'JSON required.')
  try:n=int(self.headers.get('Content-Length','0'))
  except ValueError:raise ApiError(400,'Invalid request length.')
  if not 0<n<=MAX_BODY:raise ApiError(413,'Request is too large.')
  try:obj=json.loads(self.rfile.read(n))
  except (ValueError,UnicodeError):raise ApiError(400,'Invalid JSON.')
  if not isinstance(obj,dict):raise ApiError(400,'Invalid request.')
  return obj
 def session(self,required=True):
  try:c=SimpleCookie(self.headers.get('Cookie',''));sid=c['msuo_admin'].value
  except (KeyError,ValueError):sid=''
  with LOCK:
   for k,v in list(SESSIONS.items()):
    if v['expiry']<time.monotonic():SESSIONS.pop(k,None)
   s=SESSIONS.get(sid)
  if required and not s:raise ApiError(401,'Sign in to GitHub first.')
  return sid,s
 def origin(self):
  if self.headers.get('Origin') not in ORIGINS:raise ApiError(403,'Request origin is not allowed.')
 def do_GET(self):self.handle_request(False)
 def do_POST(self):self.handle_request(True)
 def handle_request(self,post):
  try:
   u=urllib.parse.urlsplit(self.path);p=u.path
   if not post:
    static={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8'),'/app.css':('app.css','text/css; charset=utf-8')}
    if p in static:
     f,kind=static[p];return self.reply(200,(ROOT/f).read_bytes(),kind)
    if p=='/health':return self.reply(200,{'status':'ok','service':'MSUO Website Admin','authentication':'required'})
    if p=='/robots.txt':return self.reply(200,b'User-agent: *\nDisallow: /\n','text/plain; charset=utf-8')
    if p=='/api/session':
     _,s=self.session(False);return self.reply(200,{'signedIn':bool(s),'csrf':s['csrf'] if s else None})
    _,s=self.session();gh=GitHub(s['token'])
    if p=='/api/catalog':
     manifest=gh.manifest(gh.head(DOCS));return self.reply(200,{'site':[{'key':k,'title':v[2],'url':v[3]} for k,v in PAGES.items()],'reference':[{'key':'doc:'+str(x['page']),'title':x['title'],'url':PUBLIC+x['url'],'page':x['page']} for x in manifest]})
    if p=='/api/search-index':return self.reply(200,search_index(gh))
    if p=='/api/page':
     key=urllib.parse.parse_qs(u.query).get('key',[''])[0];repo,path,title,url,n=locate(gh,key);head=gh.head(repo);source=gh.file(repo,path,head).decode()
     return self.reply(200,{'key':key,'title':title,'url':url,'head':head,'source':source,'spans':spans(source) if n else None,'page':n})
    raise ApiError(404,'Not found.')
   self.origin();data=self.body()
   if p=='/api/login':
    token=data.get('token','')
    if not isinstance(token,str) or not 20<=len(token)<=512:raise ApiError(400,'Enter a valid fine-grained GitHub token.')
    with LOCK:
     now=time.monotonic()
     while LOGIN_ATTEMPTS and LOGIN_ATTEMPTS[0]<now-60:LOGIN_ATTEMPTS.popleft()
     if len(LOGIN_ATTEMPTS)>=12:raise ApiError(429,'Too many sign-in attempts. Try in one minute.')
     LOGIN_ATTEMPTS.append(now)
    gh=GitHub(token);user=gh.req('/user')
    if user.get('login','').lower()!=OWNER:raise ApiError(403,'This console is restricted to the MSUO GitHub owner.')
    for repo in (SITE,DOCS):
     info=gh.req(gh.repo(repo))
     if not info.get('permissions',{}).get('push'):raise ApiError(403,'Token must have write access to both MSUO repositories.')
    sid=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);old,_=self.session(False)
    with LOCK:
     SESSIONS.pop(old,None);SESSIONS[sid]={'token':token,'csrf':csrf,'expiry':time.monotonic()+3600}
    secure='; Secure' if self.headers.get('Origin','').startswith('https:') else ''
    return self.reply(200,{'signedIn':True,'csrf':csrf},cookie='msuo_admin='+sid+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=3600'+secure)
   sid,s=self.session()
   if not secrets.compare_digest(str(self.headers.get('X-CSRF-Token','')),s['csrf']):raise ApiError(403,'Session verification failed.')
   if p=='/api/logout':
    with LOCK:SESSIONS.pop(sid,None)
    return self.reply(200,{'ok':True},cookie='msuo_admin=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
   if p=='/api/publish':
    key=data.get('key');head=data.get('head');gh=GitHub(s['token']);repo,path,title,url,n=locate(gh,key)
    if not isinstance(head,str) or not re.fullmatch(r'[0-9a-f]{40}',head):raise ApiError(400,'Invalid source revision.')
    with PUBLISH_LOCK:
     if gh.head(repo)!=head:raise ApiError(409,'A newer revision exists. Reload your page before publishing.')
     old=gh.file(repo,path,head).decode()
     if n:
      given=data.get('changes')
      if not isinstance(given,dict) or not given:raise ApiError(400,'No reference changes to publish.')
      original=spans(old);updates={}
      for k,v in given.items():
       if not re.fullmatch(r'\d+',k) or not isinstance(v,str) or len(v)>1000 or '\n' in v or '\r' in v:raise ApiError(400,'Reference edits must be single lines under 1,000 characters.')
       i=int(k)
       if i>=len(original):raise ApiError(400,'Unknown reference line.')
       if v!=original[i]:updates[i]=v
      if not updates:raise ApiError(400,'No changes to publish.')
      updated,pdf=render_reference(gh,head,old,updates,n)
      files={path:updated,'MSUO-Developer-API.pdf':pdf}
     else:
      source=data.get('source')
      if not isinstance(source,str) or len(source.encode())>MAX_BODY or '<html' not in source.lower() or '</html>' not in source.lower():raise ApiError(400,'Enter a complete HTML document.')
      if old==source:raise ApiError(400,'No changes to publish.')
      files={path:source.encode()}
     commit=gh.commit(repo,head,files,'Update '+title+' via MSUO Website Admin')
    return self.reply(200,{'commit':commit,'url':url,'github':f'https://github.com/{OWNER}/{repo}/commit/{commit}','message':'Committed to main. Your existing GitHub deployment workflow will publish the change.'})
   raise ApiError(404,'Not found.')
  except ApiError as ex:self.reply(ex.status,{'error':str(ex)})
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception:
   # Do not disclose tokens, filesystem paths, or request details.
   self.reply(500,{'error':'The operation failed safely. No success is recorded; check the GitHub history before retrying.'})

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8767);args=parser.parse_args()
 with http.server.ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as server:server.serve_forever()

