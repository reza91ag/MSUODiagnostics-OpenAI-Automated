import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET
from newsletter import Newsletter, released_news, rss_feed, valid_email, newsletter_page, ResendMailer

class MockMail:
    def __init__(self): self.sent=[];self.fail=False
    def send(self, job):
        if self.fail: raise RuntimeError("offline")
        self.sent.append(dict(job))

class NewsletterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)
        self.items=released_news((Path(__file__).parent/"index.html").read_text())
        self.mailer=MockMail()
        self.nl=Newsletter(self.path,self.items,self.mailer)
    def tearDown(self): self.temp.cleanup()
    def test_feed_and_baseline(self):
        self.assertTrue(self.items)
        self.assertTrue(all(i["status"].casefold()=="released" for i in self.items))
        self.assertEqual(sorted([i["date"] for i in self.items],reverse=True),[i["date"] for i in self.items])
        feed=ET.fromstring(rss_feed(self.items))
        self.assertEqual(len(self.items),len(feed.findall("./channel/item")))
        upcoming='<article class="news-slide" aria-labelledby="future"><span class="news-status">Upcoming</span><h3>Future</h3></article>'
        self.assertEqual([],released_news(upcoming))
        self.assertFalse(self.nl.deliver_one())
    def test_confirm_new_release_and_unsubscribe(self):
        self.assertFalse(self.nl.subscribe("invalid"))
        self.assertTrue(self.nl.subscribe("person@example.org"))
        self.assertTrue(self.nl.subscribe("PERSON@example.org"))
        self.assertTrue(self.nl.deliver_one())
        self.assertEqual(1,len(self.mailer.sent))
        self.assertEqual("confirm",self.mailer.sent[0]["kind"])
        confirm=self.mailer.sent[0]["token"]
        unsub=self.mailer.sent[0]["unsubscribe_token"]
        self.assertTrue(self.nl.confirm(confirm))
        self.assertFalse(self.nl.confirm(confirm))
        self.assertTrue(self.nl.subscribe("person@example.org"))
        current={"id":"news-new","date":"2027-01-02","title":"New Release","description":"Example","url":"https://www.msuo-runtime.io/"}
        # Restart behaves like the real deployment: send each new release once.
        self.nl=Newsletter(self.path,self.items+[current],self.mailer)
        self.nl.register_releases(self.items+[current])
        self.assertTrue(self.nl.deliver_one())
        self.assertEqual("release", self.mailer.sent[1]["kind"])
        self.assertFalse(self.nl.deliver_one())
        self.assertTrue(self.nl.unsubscribe(unsub))
        self.nl.register_releases(self.items+[current,dict(current,id="news-next")])
        self.assertFalse(self.nl.deliver_one())
        with self.nl.db() as db:
            self.assertEqual(0,db.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0])
    def test_unconfirmed_not_sent_release(self):
        self.nl.subscribe("pending@example.org")
        self.nl.deliver_one()
        self.nl.register_releases([dict(self.items[0],id="new")])
        self.assertFalse(self.nl.deliver_one())
    def test_delivery_retry(self):
        self.nl.subscribe("retry@example.org")
        self.mailer.fail=True
        self.assertTrue(self.nl.deliver_one())
        with self.nl.db() as db:
            job=db.execute("SELECT * FROM mail_queue").fetchone()
            self.assertEqual("pending",job["state"])
            self.assertEqual(1,job["attempts"])
            db.execute("UPDATE mail_queue SET due=0")
        self.mailer.fail=False
        self.assertTrue(self.nl.deliver_one())
        self.assertEqual(job["id"],self.mailer.sent[0]["id"])
    def test_pages(self):
        self.nl.subscribe("page@example.org")
        self.nl.deliver_one()
        page=newsletter_page("Confirm","Continue","confirm",self.mailer.sent[0]["token"]).decode()
        self.assertIn('method="post"', page)
        self.assertIn('/newsletter/confirm',page)
        self.assertNotIn("person@example.org",page)
    def test_provider_payload_mocked(self):
        conf=self.path/"resend.json"
        conf.write_text('{"Mail-Service":{"Token":"fake"},"From":"MSUO <license@msuo-runtime.io>"}')
        mailer=ResendMailer(conf)
        self.nl.subscribe("payload@example.org")
        self.nl.deliver_one()
        class Response:
            status=200
            def __enter__(self): return self
            def __exit__(self,*args): pass
        with patch("newsletter.urlopen",return_value=Response()) as urlopen:
            mailer.send(self.mailer.sent[0])
            req=urlopen.call_args.args[0]
            payload = json.loads(req.data)
            self.assertEqual("MSUO Newsletter <newsletter@msuo-runtime.io>", payload["from"])
            self.assertEqual("support@msuo-runtime.io", payload["reply_to"])
            self.assertEqual("MSUO <license@msuo-runtime.io>", json.loads(conf.read_text())["From"])
            self.assertIn(b"Confirm Subscription",req.data)
            self.assertIn(b"unsubscribe",req.data)
            self.assertEqual(req.full_url,"https://api.resend.com/emails")

if __name__=="__main__": unittest.main()
