"""Serve the public MSUO website on a dedicated localhost port."""
from argparse import ArgumentParser
from base64 import b64decode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from struct import pack
from urllib.parse import parse_qs, urlsplit
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from newsletter import Newsletter, newsletter_page, released_news, rss_feed


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--newsletter-dir", type=Path, default=Path(r"C:\MSUO\Newsletter"))
    args = parser.parse_args()
    directory = Path(__file__).parent
    html = "text/html; charset=utf-8"
    methodology = (html, (directory / "methodology.html").read_bytes())
    homepage = (directory / "index.html").read_bytes()
    releases = released_news(homepage.decode("utf-8"))
    newsletter = Newsletter(args.newsletter_dir, releases)
    signup_lock = Lock()
    signup_attempts = defaultdict(deque)
    routes = {
        "/": (html, homepage),
        "/news/rss.xml": ("application/rss+xml; charset=utf-8", rss_feed(releases)),
        "/methodology": methodology,
        "/methodology/": methodology,
    }
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        '  <url><loc>https://www.msuo-runtime.io/</loc></url>\n'
        '  <url><loc>https://www.msuo-runtime.io/methodology/</loc></url>\n'
        '</urlset>\n'
    ).encode("utf-8")
    robots = (
        'User-agent: *\n'
        'Allow: /\n'
        'Sitemap: https://www.msuo-runtime.io/sitemap.xml\n'
    ).encode("utf-8")
    favicon = b64decode((directory / "favicon.png.b64").read_text(encoding="ascii").strip())
    routes["/favicon.png"] = ("image/png", favicon)
    # ICO container with the original 96px PNG; supports legacy icon requests.
    ico = pack("<HHH", 0, 1, 1) + pack("<BBBBHHII", 96, 96, 0, 0, 1, 32, len(favicon), 22) + favicon
    routes["/favicon.ico"] = ("image/x-icon", ico)
    routes["/sitemap.xml"] = ("application/xml; charset=utf-8", sitemap)
    routes["/robots.txt"] = ("text/plain; charset=utf-8", robots)
    for number in range(1, 4):
        name = f"figure-{number}.webp"
        routes[f"/methodology/{name}"] = ("image/webp", (directory / name).read_bytes())

    class HomepageHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *values):
            # Confirmation / unsubscribe links contain private tokens. Do not log them.
            if urlsplit(self.path).path.startswith("/newsletter/"):
                return
            super().log_message(fmt, *values)

        def send_newsletter_page(self, title, description, status=200, action=None, token=None, send_body=True):
            body = newsletter_page(title, description, action, token)
            self.send_response(status)
            self.send_header("Content-Type", html)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def do_GET(self):
            self.serve_page(send_body=True)

        def do_HEAD(self):
            self.serve_page(send_body=False)

        def do_POST(self):
            parts = urlsplit(self.path)
            if parts.path not in ("/newsletter/subscribe", "/newsletter/confirm", "/newsletter/unsubscribe"):
                self.send_error(404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    self.send_newsletter_page("Invalid request", "Please use the subscription form.", 400)
                    return
                fields = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=12)
                if parts.path == "/newsletter/subscribe":
                    # The origin only listens on loopback behind the existing Cloudflare tunnel.
                    # Rate-limit requests per connecting address; confirmation is independently required.
                    address = self.headers.get("CF-Connecting-IP", self.client_address[0])[:64]
                    now = monotonic()
                    with signup_lock:
                        for key in list(signup_attempts):
                            attempts = signup_attempts[key]
                            while attempts and attempts[0] <= now - 3600:
                                attempts.popleft()
                            if not attempts:
                                del signup_attempts[key]
                        can_request = len(signup_attempts) < 4096 and len(signup_attempts[address]) < 5
                        if can_request:
                            signup_attempts[address].append(now)
                    if can_request and not newsletter.subscribe(fields.get("email", [""])[0]):
                        self.send_newsletter_page("Invalid email address", "Please enter a valid email address.", 400)
                        return
                    self.send_newsletter_page("Check your inbox", "If the address can be subscribed, a confirmation email will follow. Your subscription begins only after you confirm.")
                    return
                # One-click unsubscribe clients POST to the token URL; browser forms POST the hidden token.
                token = fields.get("token", [""])[0] or parse_qs(parts.query, max_num_fields=4).get("token", [""])[0]
                if parts.path.endswith("/confirm"):
                    if newsletter.confirm(token):
                        self.send_newsletter_page("Subscription confirmed", "Thank you! You will receive future MSUO release announcements.")
                    else:
                        self.send_newsletter_page("Link expired or already used", "If you have not confirmed, request a new subscription.", 400)
                else:
                    newsletter.unsubscribe(token)
                    self.send_newsletter_page("Unsubscribed", "You will no longer receive the MSUO Newsletter at this subscription address.")
            except (ValueError, UnicodeError):
                self.send_newsletter_page("Invalid request", "Please use the subscription form.", 400)
            except Exception:
                self.send_newsletter_page("Temporarily unavailable", "Please try again later.", 503)

        def serve_page(self, *, send_body):
            parts = urlsplit(self.path)
            path = parts.path
            if path in ("/newsletter/confirm", "/newsletter/unsubscribe"):
                try:
                    token = parse_qs(parts.query, max_num_fields=4).get("token", [""])[0]
                except ValueError:
                    token = ""
                action = path.rsplit("/", 1)[1]
                title = "Confirm your subscription" if action == "confirm" else "Unsubscribe from the MSUO Newsletter"
                self.send_newsletter_page(title, "Select the button below to continue.", action=action, token=token, send_body=send_body)
                return
            if path in ("/getting-started", "/getting-started/"):
                self.send_response(301)
                self.send_header("Location", "https://sdk.msuo-runtime.io/getting-started")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            page = routes.get(path)
            if page is None:
                self.send_error(404)
                return
            content_type, content = page
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if send_body:
                self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", args.port), HomepageHandler) as server:
        newsletter.start()
        server.serve_forever()


if __name__ == "__main__":
    main()
