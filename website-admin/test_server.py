import unittest, json, threading, urllib.request, urllib.error
from server import Handler, spans, apply_spans, http, render_reference
import fitz

class UnitTests(unittest.TestCase):
 def test_span_replacement_preserves_markup(self):
  original='<p class="pdf-line"><span style="left:1px;transform:scaleX(1)">A &amp; B</span><span style="left:2px;transform:scaleX(1)">C</span></p>'
  self.assertEqual(spans(original),['A & B','C'])
  edited=apply_spans(original,{1:'D < E'},{1:0.9})
  self.assertEqual(spans(edited),['A & B','D < E'])
  self.assertIn('scaleX(0.900000)',edited)
 def test_unauthenticated_routes(self):
  with http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
   worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
   base=f'http://127.0.0.1:{server.server_port}'
   try:
    with urllib.request.urlopen(base+'/health') as r:self.assertEqual(json.load(r)['status'],'ok')
    with urllib.request.urlopen(base+'/') as r:self.assertIn(b'MSUO',r.read())
    with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(base+'/api/catalog')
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
     with fitz.open() as pdf:
      pdf.new_page(width=612,height=792).insert_text((50,50),'Original')
      pdf.new_page(width=612,height=792).insert_text((50,50),'Must stay unchanged')
      return pdf.tobytes()
    raise Exception(path)
  source='<article class="paper"><div class="sheet"><p class="pdf-line" style="left:50px;top:50px"><span style="left:0px;top:0px;font-size:12px;transform:scaleX(1)">Original text</span></p></div></article>'
  updated,pdf=render_reference(FakeGit(),'head',source,{0:'Updated'},1)
  self.assertIn(b'Updated',updated)
  with fitz.open(stream=pdf,filetype='pdf') as d:
   self.assertEqual(len(d),2);self.assertIn('Updated',d[0].get_text());self.assertIn('Must stay unchanged',d[1].get_text())

if __name__=='__main__':unittest.main()
