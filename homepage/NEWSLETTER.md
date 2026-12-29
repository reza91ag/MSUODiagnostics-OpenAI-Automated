# MSUO Newsletter

The homepage exposes an RSS feed at `/news/rss.xml` and an opt-in email subscription under News & Roadmap.

To publish a release, add an article to the existing News & Roadmap slider (or change an upcoming article to Released). Keep each article's unique `aria-labelledby` value stable, set the status to Released, and include a `<time datetime="YYYY-MM-DD">` release date. Keep the slide navigation in the same order. The server reads these articles directly: the RSS feed includes releases only, and the next homepage deployment queues newly released IDs for confirmed subscribers. The first deployment seeds existing releases without sending historical announcements. An existing release ID is not mailed again merely because its text changes.

Email uses the existing Resend API token on the Windows runner, without changing the existing configuration. Newsletter messages use `MSUO Newsletter <newsletter@msuo-runtime.io>` as From and `support@msuo-runtime.io` as Reply-To. License mail continues to use its original sender. The newsletter stores only its own subscriber records, release history and delivery queue in `C:\MSUO\Newsletter\subscribers.sqlite3`, outside the public directory. Preserve that database across redeployments and back it up securely. The deployment does not change license records. Confirmation links expire after 48 hours; recipients can unsubscribe at any time.

The queue retries transient failures and uses a stable provider idempotency key. A failure after eight attempts is retained for operator review. No automatic replay of sent mail is performed. The tests mock email delivery.

Run tests from the homepage directory: `python -m unittest -v test_newsletter.py`.
