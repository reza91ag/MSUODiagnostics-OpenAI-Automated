"""News feed and explicitly opted-in email delivery for the public MSUO website."""
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import format_datetime, parseaddr
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import json
import re
import secrets
import sqlite3
import threading
import time
import xml.etree.ElementTree as ET

BASE = "https://www.msuo-runtime.io"
NEWS = BASE + "/#news"
CONFIRM_LIFETIME = 48 * 3600
RESEND_DELAY = 15 * 60


class NewsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.item = None
        self.field = None
        self.tag = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "").split()
        if tag == "article" and "news-slide" in cls:
            self.item = {"id": a.get("aria-labelledby", ""), "date": "", "url": NEWS}
        if self.item is None:
            return
        if tag == "span" and "news-status" in cls:
            self.field, self.tag = "status", tag
        elif tag in ("h3", "p"):
            self.field, self.tag = ("title" if tag == "h3" else "description"), tag
        elif tag == "time":
            self.item["date"] = a.get("datetime", "")
        elif tag == "a" and a.get("href", "").startswith("https://"):
            self.item["url"] = a["href"]

    def handle_data(self, data):
        if self.item is not None and self.field:
            self.item[self.field] = self.item.get(self.field, "") + data

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.field = self.tag = None
        if self.item is not None and tag == "article":
            item = {key: value.strip() for key, value in self.item.items()}
            if item.get("id") and item.get("title"):
                self.items.append(item)
            self.item = None
            self.field = self.tag = None


def released_news(html):
    parser = NewsParser()
    parser.feed(html)
    result = []
    ids = set()
    for item in parser.items:
        if item.get("status", "").casefold() != "released":
            continue
        if not item["date"]:
            raise ValueError("Released news needs an ISO release date: " + item["id"])
        datetime.strptime(item["date"], "%Y-%m-%d")
        if item["id"] in ids:
            raise ValueError("Duplicate news identifier: " + item["id"])
        ids.add(item["id"])
        result.append(item)
    return sorted(result, key=lambda x: x["date"], reverse=True)


def rss_feed(items):
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    for tag, value in [("title", "MSUO News & Roadmap"), ("link", NEWS), ("description", "MSUO product releases and new features."), ("language", "en")]:
        ET.SubElement(channel, tag).text = value
    for entry in items:
        item = ET.SubElement(channel, "item")
        for key in ("title", "description"):
            ET.SubElement(item, key).text = entry.get(key, "")
        ET.SubElement(item, "link").text = entry["url"]
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = "msuo:" + entry["id"]
        ET.SubElement(item, "pubDate").text = format_datetime(
            datetime.strptime(entry["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc), usegmt=True)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def valid_email(value):
    email = value.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,63}", email, re.I):
        return None
    local, domain = email.rsplit("@", 1)
    if len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local:
        return None
    if any(not label or label.startswith("-") or label.endswith("-") or len(label) > 63 for label in domain.split(".")):
        return None
    return email


def token_url(action, token):
    return BASE + "/newsletter/" + action + "?" + urlencode({"token": token})


class ResendMailer:
    def __init__(self, path):
        cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        self.token = cfg.get("Mail-Service", {}).get("Token", "").strip()
        address = parseaddr(cfg.get("From", ""))[1]
        if not self.token or not valid_email(address):
            raise ValueError("Newsletter sender is not configured.")
        self.sender = "MSUO News <" + address + ">"

    def send(self, job):
        unsubscribe = token_url("unsubscribe", job["unsubscribe_token"])
        headers = {}
        if job["kind"] == "confirm":
            confirm = token_url("confirm", job["token"])
            subject = "Confirm your MSUO News subscription"
            body = "Confirm your email subscription to receive MSUO release announcements:\n" + confirm + "\n\nThis link expires in 48 hours. If you did not request this, ignore this email."
            content = '<p>Confirm your email subscription to receive MSUO release announcements.</p><p><a href="' + escape(confirm, quote=True) + '">Confirm Subscription</a></p><p>This link expires in 48 hours. If you did not request this, ignore this email.</p>'
        else:
            entry = json.loads(job["payload"])
            subject = entry["title"]
            body = subject + "\nReleased " + entry["date"] + "\n\n" + entry.get("description", "") + "\n\n" + entry["url"]
            content = '<h2 style="margin:0 0 15px">' + escape(subject) + '</h2><p>Released ' + escape(entry["date"]) + '</p><p>' + escape(entry.get("description", "")) + '</p><p><a href="' + escape(entry["url"], quote=True) + '">Read More</a></p>'
            headers = {"List-Unsubscribe": "<" + unsubscribe + ">", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        body += "\n\nMSUO News · Sky Digital Dreams\nUnsubscribe: " + unsubscribe
        content = '<div style="font:16px/1.6 system-ui,Arial,sans-serif;max-width:620px;margin:auto;color:#18243a"><h3 style="color:#375d99">MSUO™ News</h3>' + content + '<hr><p style="font-size:13px;color:#65728a">Sky Digital Dreams · <a href="' + escape(unsubscribe, quote=True) + '">Unsubscribe</a></p></div>'
        payload = {"from": self.sender, "to": [job["email"]], "subject": subject,
                   "text": body, "html": content, "reply_to": "support@msuo-runtime.io"}
        if headers:
            payload["headers"] = headers
        req = Request("https://api.resend.com/emails", data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json",
                               "Idempotency-Key": "msuo-news-" + job["id"]}, method="POST")
        with urlopen(req, timeout=20) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError("Mail provider rejected the request")


class Newsletter:
    def __init__(self, directory, items, mailer=None):
        directory = Path(directory)
        self.database = directory / "subscribers.sqlite3"
        self.mailer = mailer if mailer is not None else ResendMailer(directory / "resend.json")
        self.signal = threading.Event()
        self.stop_event = threading.Event()
        with self.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS subscribers (
                email TEXT PRIMARY KEY, state TEXT NOT NULL, confirm_token TEXT UNIQUE,
                confirm_until INTEGER NOT NULL, unsubscribe_token TEXT UNIQUE NOT NULL,
                requested INTEGER NOT NULL, confirmed INTEGER
              );
              CREATE TABLE IF NOT EXISTS releases (id TEXT PRIMARY KEY, date TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS mail_queue (
                id TEXT PRIMARY KEY, email TEXT NOT NULL REFERENCES subscribers(email) ON DELETE CASCADE,
                kind TEXT NOT NULL, payload TEXT NOT NULL, token TEXT NOT NULL,
                state TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0,
                created INTEGER NOT NULL, due INTEGER NOT NULL
              );
            """)
        self.register_releases(items)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.database, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def enqueue(self, db, email, kind, now, payload="", token=""):
        db.execute("INSERT INTO mail_queue(id,email,kind,payload,token,created,due) VALUES(?,?,?,?,?,?,?)",
                   (secrets.token_hex(16), email, kind, payload, token, now, now))

    def register_releases(self, items):
        now = int(time.time())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            initialized = db.execute("SELECT 1 FROM settings WHERE key='initialized'").fetchone()
            for item in reversed(items):
                new = db.execute("INSERT OR IGNORE INTO releases VALUES(?,?)", (item["id"], item["date"])).rowcount
                if initialized and new:
                    for sub in db.execute("SELECT email FROM subscribers WHERE state='active'").fetchall():
                        self.enqueue(db, sub["email"], "release", now, json.dumps(item))
            db.execute("INSERT OR IGNORE INTO settings VALUES('initialized','1')")
        self.signal.set()

    def subscribe(self, value):
        email = valid_email(value)
        if not email:
            return False
        now = int(time.time())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            # Pending confirmations only: no bulk emails or address enumeration from the public endpoint.
            db.execute("DELETE FROM subscribers WHERE state='pending' AND confirm_until < ?", (now,))
            old = db.execute("SELECT * FROM subscribers WHERE email=?", (email,)).fetchone()
            if old and (old["state"] == "active" or now - old["requested"] < RESEND_DELAY):
                return True
            recent = db.execute("SELECT count(*) FROM mail_queue WHERE kind='confirm' AND created >= ?", (now - 3600,)).fetchone()[0]
            if recent >= 100:
                return True
            confirm, unsub = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            if old:
                db.execute("DELETE FROM subscribers WHERE email=?", (email,))
            db.execute("INSERT INTO subscribers VALUES(?,?,?,?,?,?,NULL)", (email, "pending", confirm, now + CONFIRM_LIFETIME, unsub, now))
            self.enqueue(db, email, "confirm", now, token=confirm)
        self.signal.set()
        return True

    def confirm(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token or ""):
            return False
        now = int(time.time())
        with self.db() as db:
            return bool(db.execute("UPDATE subscribers SET state='active',confirm_token=NULL,confirmed=? WHERE state='pending' AND confirm_token=? AND confirm_until>=?",
                                   (now, token, now)).rowcount)

    def unsubscribe(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token or ""):
            return False
        with self.db() as db:
            return bool(db.execute("DELETE FROM subscribers WHERE unsubscribe_token=?", (token,)).rowcount)

    def deliver_one(self):
        now = int(time.time())
        with self.db() as db:
            job = db.execute("""SELECT q.*,s.unsubscribe_token,s.state AS subscription_state,s.confirm_token,s.confirm_until
                         FROM mail_queue q JOIN subscribers s ON q.email=s.email
                         WHERE q.state='pending' AND q.due<=? ORDER BY q.created,q.id LIMIT 1""", (now,)).fetchone()
            if job is None:
                return False
            if (job["kind"] == "release" and job["subscription_state"] != "active") or (
                job["kind"] == "confirm" and (job["subscription_state"] != "pending" or job["confirm_token"] != job["token"] or job["confirm_until"] < now)):
                db.execute("DELETE FROM mail_queue WHERE id=?", (job["id"],))
                return True
        try:
            self.mailer.send(job)
        except Exception as exc:
            attempts = job["attempts"] + 1
            state = "failed" if attempts >= 8 else "pending"
            with self.db() as db:
                db.execute("UPDATE mail_queue SET state=?,attempts=?,due=? WHERE id=?",
                           (state, attempts, now + min(3600, 60 * 2 ** (attempts - 1)), job["id"]))
            # Never log recipient addresses, request headers, tokens or provider response bodies.
            print("Newsletter delivery retry: " + type(exc).__name__, flush=True)
        else:
            with self.db() as db:
                db.execute("UPDATE mail_queue SET state='sent',token='' WHERE id=?", (job["id"],))
        return True

    def worker(self):
        while not self.stop_event.is_set():
            try:
                if self.deliver_one():
                    self.stop_event.wait(1.0)
                    continue
            except Exception as exc:
                print("Newsletter worker: " + type(exc).__name__, flush=True)
            self.signal.wait(15)
            self.signal.clear()

    def start(self):
        threading.Thread(target=self.worker, name="msuo-newsletter", daemon=True).start()


def newsletter_page(title, message, action=None, token=None):
    form = ""
    if action and token and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        form = '<form method="post" action="/newsletter/' + action + '"><input type="hidden" name="token" value="' + escape(token, quote=True) + '"><button type="submit">' + ("Confirm Subscription" if action == "confirm" else "Unsubscribe") + '</button></form>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>' + escape(title) + ' | MSUO News</title><style>body{background:#0c0f14;color:#f0f4fa;font:1rem/1.65 system-ui,sans-serif;margin:0}main{max-width:620px;margin:12vh auto 0;padding:2rem}h1{font-size:clamp(1.5rem,5vw,2.4rem);line-height:1.15}p{color:#abb7c8}a{color:#a0bfff}button{background:#a0bfff;color:#091526;border:0;border-radius:7px;padding:.7rem 1rem;font:inherit;font-weight:700;cursor:pointer}form{margin:1.5rem 0}</style></head><body><main><p>MSUO™ News</p><h1>' + escape(title) + '</h1><p>' + escape(message) + '</p>' + form + '<p><a href="/#news">Back to News &amp; Roadmap</a></p></main></body></html>').encode("utf-8")
