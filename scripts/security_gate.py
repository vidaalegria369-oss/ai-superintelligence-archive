#!/usr/bin/env python3
"""Independent fail-closed public content gate; no network or credentials."""
from __future__ import annotations
import argparse,base64,hashlib,html,ipaddress,json,re,subprocess,sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from stage_pages import validated_files,need,GateError,assert_internal_links,parse_json

CATALOG={'data/tool_catalog.json','data/glossary_catalog.json'}
MAX_FILES=10000
MAX_TOTAL=100*1024*1024
MAX_TEXT=20000
KEYS={
 'post':set('lang id channel date title text links sources url'.split()),
 'tool':set('id name category pricing summary_de summary_en url partner_url post_url added_date'.split()),
 'term':set('id term_de term_en category explain_de explain_en example_post_url added_date'.split()),
}
TAG_ATTRS={
'html':{'lang'},'head':set(),'meta':{'name','content','charset','property'},'title':set(),'link':{'rel','href'},'style':set(),'body':set(),'header':set(),'h1':{'hidden','data-de','data-en'},'p':{'data-sum-de','data-de','data-en','data-sum-en','class','id','hidden'},'div':{'aria-label','class','id'},'input':{'aria-label','data-placeholder-en','id','type','placeholder','data-placeholder-de'},'button':{'data-price','data-lang','aria-pressed','data-cat','data-filter','type'},'a':{'rel','data-de','data-en','href','hidden'},'main':{'id'},'article':{'data-pricing','data-lang','data-search','data-en-term','class','id','data-category','data-de-term'},'h2':set(),'footer':set(),'script':{'id','type'},'span':{'data-de','data-cat-en','data-price-en','data-price-de','data-cat-de','data-en','data-term-de','data-term-en','hidden'},'br':set(),'ul':{'class'},'li':set()}
INDEX_ATTRS={'h2':{'class'},'nav':{'class','aria-label'},'p':{'lang','role','aria-live'},'button':{'id','lang'},'a':{'lang'}}
APPROVED={
 'index.html':('1f7f30d2a409bcf23ca257b812d724fec62d43be1ddbaa227ec73c4cb2f1187b','0ea9b61ac76405e955f21c18b9bb1415e963b86d32f4d732a25ba49ea1d18563',None),
 'tools/index.html':('091f631f3c5885ccf6be370e0316e5d3f5ade2c609114906755c7e382a52d22a','d05a5cb6d129112349e41a959a4d2c50612a27c6601f5b7a2e1cf71a57b84f0f','tools-data'),
 'glossar/index.html':('5eb92ad575ecf7d2599db7466427b0f1d6b95e6dca862e3a9bbad24168b2bc5c','88423f60cff667910a43418c7607672e6a1fb2c59a731b07fd65bfc0a4440a59','glossary-data'),
}
ART=('77fe7f877eaf99ab43c96f7baed2585f7c161664a4206242926a366eb2eb3ecb',None,None)
SECRET_QUERY={'token','access_token','refresh_token','api_key','apikey','key','secret','password','auth','authorization','sig','signature'}
EXTRA_PATTERNS=(re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b'),re.compile(r'(?i)\bbearer [a-z0-9_.~-]{24,}\b'),re.compile(r'(?i)(?:api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|password|passwd|private[_-]?key)\s*["\']?\s*[:=]\s*["\'][A-Za-z0-9_./+=-]{12,}["\']'),re.compile(r'(?i)https?://(?:drive|docs)\.google\.com/'),re.compile(r'\bCH\d{2}(?:[\s-]?\d){5}(?:[\s-]?[A-Z0-9]){12}\b'),re.compile(r'\b756[ .-]?\d{4}[ .-]?\d{4}[ .-]?\d{2}\b'),re.compile(r'(?<!\d)(?:\+41|0041)\s?[1-9]\d(?:[\s.-]?\d){7}(?!\d)'),re.compile(r'(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b'))
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def csp_hash(h):return "'sha256-"+base64.b64encode(bytes.fromhex(h)).decode()+"'"
def safe_url(value,relative=False):
 need(type(value) is str and 0<len(value)<=4096 and not re.search(r'[\x00-\x20\x7f\\]',value),'invalid URL')
 u=urlsplit(value)
 if not u.scheme and not u.netloc:
  need(relative and not value.startswith('//'),'non-absolute URL');return value
 need(u.scheme in {'https','http'} and u.hostname and not u.username and not u.password and u.port in {None,80,443},'unsafe URL scheme/authority')
 host=u.hostname.rstrip('.').lower()
 need('.' in host and not host.endswith(('.local','.internal','.localhost')),'nonpublic hostname')
 try:
  address=ipaddress.ip_address(host)
 except ValueError:
  need(bool(re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z0-9-]+',host)) and not re.fullmatch(r'[0-9.]+',host) and not re.fullmatch(r'(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*',host),'invalid hostname')
 else:need(address.is_global,'nonpublic IP')
 need(not any(k.lower() in SECRET_QUERY for k,_ in parse_qsl(u.query,max_num_fields=100)),'credential-like URL query key')
 if u.scheme=='http':
  # Existing publishers retain original record; outgoing browser target is HTTPS.
  need(u.port in {None,80},'insecure nonstandard port')
  return 'https://'+u.hostname+(u.path or '')+('?' + u.query if u.query else '')+('#' + u.fragment if u.fragment else '')
 return value
def string(value,maxlen=MAX_TEXT):
 need(type(value)is str and len(value)<=maxlen and not any(ord(c)<32 and c not in '\n\r\t' for c in value),'invalid string')
def rows(obj,label,top,fields,optional=set()):
 need(set(obj)==top,'unexpected top-level schema: '+label)
 values=obj[label];need(type(values)is list and 0<len(values)<=MAX_FILES,'invalid row count')
 for k,v in obj.items():
  if k!=label:string(v)
 ids=set()
 for row in values:
  need(type(row)is dict and fields<=set(row)<=fields|optional,'unexpected record schema: '+label)
  ident=(row.get('lang'),row['id']) if label=='posts' else row['id']
  need(ident not in ids,'duplicate ID: '+label);ids.add(ident)
  for k,v in row.items():
   if k=='id' and label=='posts':need(type(v)is int and 0<v<=2**53-1,'invalid post ID')
   elif k in {'links','sources','aliases','alias_regex'}:
    need(type(v)is list and len(v)<=250,'invalid list: '+k)
    for item in v:
     string(item,4096)
     if k in {'links','sources'}:safe_url(item)
   elif k in {'ignore_hashtags','prefer_alias'}:need(type(v)is bool,'invalid bool')
   else:
    string(v)
    if k in {'url','post_url','example_post_url'}:safe_url(v)
    if k=='partner_url':need(v=='','affiliate URL is prohibited')
 return values
def schemas(files):
 p=parse_json(files['data/posts.json'],'data/posts.json')
 posts=rows(p,'posts',{'generated_at','site_url','posts'},KEYS['post'])
 urls={x['url'] for x in posts}
 for x in posts:need(set(x['sources'])<=set(x['links']),'source missing from links')
 tools=rows(parse_json(files['data/tools.json'],'data/tools.json'),'tools',{'generated_at','note_de','tools'},KEYS['tool'])
 terms=rows(parse_json(files['data/glossary.json'],'data/glossary.json'),'terms',{'generated_at','terms'},KEYS['term'])
 for t in tools:need(t['post_url'] in urls,'tool references unknown post')
 for t in terms:need(t['example_post_url'] in urls,'term references unknown post')
 rows(parse_json(files['data/tool_catalog.json'],'data/tool_catalog.json'),'tools',{'note','tools'},KEYS['tool']|{'aliases'})
 rows(parse_json(files['data/glossary_catalog.json'],'data/glossary_catalog.json'),'terms',{'note','terms'},KEYS['term']-{'example_post_url','added_date'}|{'aliases'},{'status','alias_regex','prefer_alias','ignore_hashtags'})
 return {'tools-data':tools,'glossary-data':terms}
class Page(HTMLParser):
 def __init__(self,filename,data):
  super().__init__(convert_charrefs=True);self.filename=filename;self.data=data;self.active=None;self.hashes=[];self.jsonblocks=[];self.style=[];self.links=[]
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  allowed=TAG_ATTRS.get(t)
  if self.filename=='index.html' and t in INDEX_ATTRS:
   allowed=(allowed or set())|INDEX_ATTRS[t]
  need(allowed is not None and len(attrs)==len(a) and set(a)<=allowed,'unexpected HTML tag/attribute: '+self.filename)
  if 'lang' in a:need(a['lang'] in {'de','en'},'unexpected language')
  if 'role' in a:need(a['role']=='status','unexpected role')
  if 'aria-live' in a:need(a['aria-live']=='polite','unexpected live region')
  if t=='meta':
   need(set(a) in ({'charset'},{'name','content'},{'property','content'}),'invalid meta')
   need(a.get('name') in {None,'viewport','description','robots'} and a.get('property') in {None,'og:type','og:title','og:description','og:url'},'unexpected metadata')
  if t=='link':need(a.get('rel')=='canonical','unexpected link rel')
  if t in {'a','link'}:
   val=a.get('href');self.links.append((val,safe_url(val,relative=True)))
  if t in {'style','script'}:
   need(self.active is None,'nested active block')
   self.active=(t,a,[])
 def handle_data(self,d):
  if self.active:self.active[2].append(d)
 def handle_endtag(self,t):
  need(t in TAG_ATTRS or (self.filename=='index.html' and t in INDEX_ATTRS),'unexpected closing tag')
  if t in {'script','style'}:
   need(self.active and self.active[0]==t,'unbalanced active block')
   _,a,parts=self.active;s=''.join(parts);self.active=None
   if t=='style':need(not a,'unexpected style attrs');self.style.append(digest(s))
   elif not a:self.hashes.append(digest(s))
   else:
    need(a.get('type')=='application/json' and set(a)=={'type','id'} and a['id']in self.data,'unexpected script metadata')
    need(json.loads(s)==self.data[a['id']],'inline JSON differs from validated public registry')
    self.jsonblocks.append(a['id'])
 def handle_startendtag(self,t,a):self.handle_starttag(t,a);self.handle_endtag(t)
 def finish(self):
  style,script,j=APPROVED.get(self.filename,ART)
  need(self.active is None and self.style==[style] and self.hashes==([script]if script else []) and self.jsonblocks==([j]if j else []),'unapproved executable/style/data block: '+self.filename)
  return style,script
class PublishedLinks(HTMLParser):
 def handle_starttag(self,t,attrs):
  for key,value in attrs:
   if key in {'href','src'} and value:
    need(urlsplit(value.strip()).scheme.lower()!='http','insecure URL remained after public rewrite')
 def handle_startendtag(self,t,attrs):self.handle_starttag(t,attrs)

def secure_html(name,raw,data):
 text=raw.decode();p=Page(name,data);p.feed(text);p.close();style,script=p.finish()
 for original,secure in p.links:
  if original!=secure:
   text=text.replace('href="'+html.escape(original,quote=True)+'"','href="'+html.escape(secure,quote=True)+'"')
 policy="default-src 'none'; script-src "+(csp_hash(script)if script else "'none'")+"; style-src "+csp_hash(style)+"; base-uri 'none'; form-action 'none'; object-src 'none'; connect-src 'none'; img-src 'none'; font-src 'none'; media-src 'none';"
 marker='<meta charset="utf-8">'
 need(text.count(marker)==1,'unexpected charset marker')
 text=text.replace(marker,marker+'\n  <meta http-equiv="Content-Security-Policy" content="'+html.escape(policy,quote=True)+'">\n  <meta name="referrer" content="no-referrer">',1)
 check=PublishedLinks();check.feed(text);check.close()
 return text.encode()
def secure_json(path,raw):
 obj=parse_json(raw,path)
 for row in obj.get('posts',[]):
  for key in ('links','sources'):row[key]=list(dict.fromkeys(safe_url(v) for v in row[key]))
 return (json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
def validate(root,publication=False):
 files=validated_files(root)
 need(len(files)<=MAX_FILES and sum(map(len,files.values()))<=MAX_TOTAL,'archive size limit')
 for name,raw in files.items():need(not any(x.search(raw.decode())for x in EXTRA_PATTERNS),'additional sensitive-pattern gate: '+name)
 data=schemas(files)
 result={}
 for name,raw in files.items():
  if name.endswith('.html'):secured=secure_html(name,raw,data)
  elif name=='data/posts.json':secured=secure_json(name,raw)
  else:secured=raw
  if publication and name in CATALOG:continue
  result[name]=secured if publication else raw
 if publication:assert_internal_links(result)
 return result
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--mode',choices=['repo','pages','apply','verify-commit'],required=True);p.add_argument('--candidate',type=Path);p.add_argument('--commit')
 a=p.parse_args()
 try:
  if a.mode=='verify-commit':
   need(a.commit is not None and re.fullmatch(r'[0-9a-f]{40}',a.commit) and a.out is None,'invalid commit SHA')
   root=a.root.resolve(strict=True);candidate=a.candidate.resolve(strict=True) if a.candidate else root
   files=validate(candidate)
   if candidate!=root:
    actual={str(p.relative_to(candidate))for p in candidate.rglob('*')if p.is_file()}
    need(actual==set(files),'unexpected candidate file')
   for name,raw in files.items():
    committed=subprocess.check_output(['git','show',a.commit+':'+name],cwd=root)
    need(committed==raw,'candidate/committed bytes differ: '+name)
  elif a.mode=='apply':
   need(a.candidate is not None and a.out is None,'candidate required')
   root=a.root.resolve(strict=True);candidate=a.candidate.resolve(strict=True)
   need(not candidate.is_relative_to(root),'candidate must be outside repository')
   files=validate(candidate)
   actual={str(p.relative_to(candidate))for p in candidate.rglob('*')if p.is_file()}
   need(actual==set(files),'unexpected candidate file')
   # Verify current checkout and all candidate bytes before writing.
   previous=validate(root)
   need(set(previous)<=set(files),'candidate dropped previous public file')
   for catalogue in CATALOG:need(previous[catalogue]==files[catalogue],'unexpected catalogue change')
   for name,raw in files.items():
    target=root/name;target.parent.mkdir(parents=True,exist_ok=True)
    need(target.resolve().is_relative_to(root) and not target.is_symlink(),'unsafe apply target')
    target.write_bytes(raw)
  else:
   need(a.out is not None and a.candidate is None,'output required')
   root=a.root.resolve(strict=True);out=a.out.resolve();need(not out.exists() and not out.is_relative_to(root),'output must be fresh outside input')
   files=validate(root,a.mode=='pages')
   out.mkdir(parents=True)
   for name,raw in files.items():
    target=out/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
  print('PASS: '+a.mode+' '+str(len(files))+' validated files');return 0
 except (GateError,ValueError,TypeError,OSError,KeyError,subprocess.CalledProcessError)as exc:
  print('STOP: '+type(exc).__name__+': '+str(exc));return 1
if __name__=='__main__':sys.exit(main())
