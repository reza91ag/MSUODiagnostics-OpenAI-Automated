import unittest, json, threading, urllib.request, urllib.error
from server import Handler, spans, apply_spans, http, render_reference, search_index, SITE, DOCS, ApiError
from pypdf import PdfReader, PdfWriter
from io import BytesIO
from pypdf.generic import NameObject, DecodedStreamObject

class UnitTests(unittest.TestCase):
 def test_span_replacement_preserves_markup(self):
  original='<p class="pdf-line"><span style="left:1px;transform:scaleX(1)">A &amp; B</span><span style="left:2px;transform:scaleX(1)">C</span></p>'
  self.assertEqual(spans(original),['A & B','C'])
  edited=apply_spans(original,{1:'D < E'},{1:0.9})
  self.assertEqual(spans(edited),['A & B','D < E'])
  self.assertIn('scaleX(0.900000)',edited)
 def test_search_index_pins_commits_and_preserves_edit_indices(self):
  class FakeGit:
   def head(self,repo):return 'site-head' if repo==SITE else 'docs-head'
   def manifest(self,head):
    assert head=='docs-head'
    return [{'page':1,'url':'/','title':'Cover'},{'page':2,'url':'/reference/02-content/','title':'Content'}]
   def file(self,repo,path,head):
    assert head==('site-head' if repo==SITE else 'docs-head')
    if repo==SITE:return b'<html><body>Website text</body></html>'
    if path=='index.html':return b'<span style="left:1px">A &amp; B</span><span style="left:2px">LogicNode</span>'
    raise ApiError(502,'Temporary failure')
  rows=search_index(FakeGit())['pages']
  self.assertEqual(len(rows),5)
  self.assertEqual(rows[0]['source'],'<html><body>Website text</body></html>')
  self.assertEqual(rows[3]['spans'],['A & B','LogicNode'])
  self.assertEqual(rows[3]['key'],'doc:1')
  self.assertTrue(rows[4]['unavailable'])
 def test_unauthenticated_routes(self):
  with http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
   worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
   base=f'http://127.0.0.1:{server.server_port}'
   try:
    with urllib.request.urlopen(base+'/health') as r:self.assertEqual(json.load(r)['status'],'ok')
    with urllib.request.urlopen(base+'/') as r:self.assertIn(b'MSUO',r.read())
    with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(base+'/api/catalog')
    self.assertEqual(err.exception.code,401)
    with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(base+'/api/search-index')
    self.assertEqual(err.exception.code,401)
    req=urllib.request.Request(base+'/api/publish',data=b'{}',headers={'Content-Type':'application/json','Origin':'https://evil.example'})
    with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(req)
    self.assertEqual(err.exception.code,403)
   finally:server.shutdown()

class RenderingTest(unittest.TestCase):
 def test_reference_pdf_replacement(self):
  class FakeGit:
   def file(self,repo,path,head):
    if path.endswith('.css'):
     return b'.paper,.sheet{position:relative;width:612px;height:792px}.pdf-line{position:absolute;margin:0;padding:0}.pdf-line span{position:absolute;display:block;white-space:pre;line-height:1;transform-origin:left center}'
    if path.endswith('.pdf'):
     writer=PdfWriter()
     writer.add_blank_page(width=612,height=792)
     p=writer.add_blank_page(width=612,height=792)
     stream=DecodedStreamObject();stream.set_data(b'0 0 m 100 100 l S')
     p[NameObject('/Contents')]=writer._add_object(stream)
     buf=BytesIO();writer.write(buf);return buf.getvalue()
    raise Exception(path)
  source='<article class="paper"><div class="sheet"><p class="pdf-line" style="left:50px;top:50px"><span style="left:0px;top:0px;font-size:12px;transform:scaleX(1)">Original text</span></p></div></article>'
  updated,pdf=render_reference(FakeGit(),'head',source,{0:'Updated'},1)
  self.assertIn(b'Updated',updated)
  d=PdfReader(BytesIO(pdf))
  self.assertEqual(len(d.pages),2);self.assertIn('Updated',d.pages[0].extract_text());self.assertEqual(d.pages[1].get_contents().get_data(),b'0 0 m 100 100 l S')

if __name__=='__main__':unittest.main()

