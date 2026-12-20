# MSUO Website Admin
Private, owner-authenticated content console for the public homepage, methodology, SDK getting-started guide and all existing API reference pages.

## Routing
Windows local service: `http://127.0.0.1:8767`. Route `admin.msuo-runtime.io` to that HTTP origin on the existing Cloudflare tunnel. Use HTTPS at the public hostname. Add a Cloudflare Access policy restricted to your account as defense in depth. Do not expose port 8767 on the public IP.

## Access
Create a **fine-grained GitHub PAT** targeting reza91ag, limited to MSUODiagnostics-OpenAI-Automated and MSUO-Developer-API-Documentation, with repository Contents: Read and write (Metadata read is automatic). Choose a short expiration. Paste it only into the console's password field over HTTPS, never chat. The console verifies the owner login, holds tokens in server memory only for one hour, uses HttpOnly SameSite cookies and a CSRF nonce, protects write endpoints, and rejects unauthenticated content access. Signing out clears the session. A database and persistent PAT storage are not required.

## Editing and publishing
- Website and SDK guide: edit existing visible text or full HTML. The sandboxed preview disables JavaScript and forms. Publish checks the loaded revision and commits to main, then existing GitHub Actions deploy the site.
- API reference: edit existing text spans of any original page. To preserve the page geometry, overly long lines are rejected. The console renders the edited page with Chromium, replaces precisely that sheet in the downloadable PDF, checks the replacement text and commits HTML and PDF together. Original unedited sheets are preserved. Structural changes (new pages, whole-document repagination) require a separate documentation migration and are not implemented in this first console version.
- Existing repository/workflow history provides versioning. The console reports commit success, not deployment completion; inspect the linked commit and GitHub Actions.
- No credentials are committed or persisted. An expired/revoked token requires signing in again.
