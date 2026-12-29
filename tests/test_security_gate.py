import copy,hashlib,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import security_gate as gate
from stage_pages import GateError
ROOT=Path(__file__).resolve().parents[1]
class GateTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)/'candidate';self.root.mkdir()
  self.before=gate.validate(ROOT)
  for n,b in self.before.items():
   p=self.root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
 def edit(self,name,change):
  p=self.root/name;p.write_text(change(p.read_text()))
 def rejected(self):
  with self.assertRaises((GateError,ValueError,TypeError,KeyError,OSError)):gate.validate(self.root,True)
 def test_public_snapshot(self):
  public=gate.validate(self.root,True)
  self.assertEqual(set(public),set(self.before)-gate.CATALOG)
  self.assertEqual(len([x for x in public if x.startswith('posts/')]),len(json.loads(self.before['data/posts.json'])['posts']))
  for n,b in public.items():
   if n.endswith('.html'):
    self.assertIn(b'Content-Security-Policy',b);self.assertIn(b'no-referrer',b);self.assertNotIn(b'href="http://',b)
  self.assertEqual(gate.validate(self.root,True),public)
  self.assertEqual(gate.validate(self.root),self.before)
 def test_reject_added_script(self):
  self.edit('index.html',lambda s:s.replace('</body>','<script>/* fixture only */</script></body>'));self.rejected()
 def test_reject_script_change(self):
  self.edit('index.html',lambda s:s.replace('card.hidden = !show','card.hidden = false'));self.rejected()
 def test_reject_unknown_json_field(self):
  def mutate(s):
   d=json.loads(s);d['posts'][0]['unexpected']='synthetic';return json.dumps(d)
  self.edit('data/posts.json',mutate);self.rejected()
 def test_reject_event(self):
  self.edit('index.html',lambda s:s.replace('<h1>','<h1 onclick="/* fixture */">',1));self.rejected()
 def test_reject_remote_src(self):
  self.edit('index.html',lambda s:s.replace('</body>','<img src="https://example.org/example.png"></body>',1));self.rejected()
 def test_reject_meta_refresh(self):
  self.edit('index.html',lambda s:s.replace('</head>','<meta http-equiv="refresh" content="0"></head>',1));self.rejected()
 def test_reject_external_css(self):
  self.edit('index.html',lambda s:s.replace('</style>','/* fixture */</style>',1));self.rejected()
 def test_reject_nonpublic_target(self):
  self.edit('index.html',lambda s:s.replace('href="https://t.me/KI_Superintelligenz"','href="https://127.0.0.1/"',1));self.rejected()
 def test_reject_private_email(self):
  self.edit("index.html",lambda s:s.replace("</main>","<p>fixture@example.org</p></main>",1));self.rejected()
 def test_reject_unconverted_singlequoted_http(self):
  self.edit("index.html",lambda s:s.replace('href="https://t.me/KI_Superintelligenz"', "href='http://example.org/'",1));self.rejected()
 def test_reject_unconverted_encoded_http(self):
  self.edit("index.html",lambda s:s.replace('href="https://t.me/KI_Superintelligenz"', 'href="&#104;ttp://example.org/"',1));self.rejected()
 def test_reader_homepage_controls(self):
  body=gate.validate(self.root,True)['index.html'].decode()
  for required in ['href="https://t.me/KI_Superintelligenz"','href="https://t.me/AI_Superintelligence"','href="tools/"','href="glossar/"','id="share"','id="results"','aria-live="polite"','navigator.share','navigator.clipboard.writeText','content="website"']:
   self.assertIn(required,body)
  self.assertNotIn('http://',body.split('<header>',1)[0])
 def test_reader_attrs_are_homepage_only(self):
  path=next((self.root/'posts').glob('*.html')).relative_to(self.root).as_posix()
  self.edit(path,lambda s:s.replace('</header>','<nav class="cta-grid"></nav></header>',1));self.rejected()
 def test_reader_rejects_new_script(self):
  self.edit('index.html',lambda s:s.replace("typeof navigator.share === 'function'","true",1));self.rejected()
 def test_reject_url_credential(self):
  self.edit('index.html',lambda s:s.replace('href="https://t.me/KI_Superintelligenz"','href="https://example.org/?token=synthetic"',1));self.rejected()
 def test_reject_inline_json_inconsistency(self):
  self.edit('tools/index.html',lambda s:s.replace('"partner_url": ""','"partner_url": "synthetic"',1));self.rejected()
 def test_redirect_check(self):
  for url in ['javascript:fixture','//example.org/','http://192.168.0.1/','https://user:pass@example.org/','https://example.org/?key=synthetic']:
   with self.assertRaises((GateError,ValueError)):gate.safe_url(url)
  self.assertEqual(gate.safe_url('http://phys.org/story'),'https://phys.org/story')
if __name__=='__main__':unittest.main()
