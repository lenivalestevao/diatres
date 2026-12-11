# Deploy targets

Pick the simplest target that fits. For each one: what to confirm first, the typical steps and the health check. Adapt to the project; never assume an address, a user or a path.

## Static site: GitHub Pages / Netlify / Vercel / Cloudflare Pages

- Confirm: build command and output folder (`dist`, `build`, `public`, or the root for plain HTML).
- GitHub Pages: a workflow with `actions/upload-pages-artifact` and `actions/deploy-pages` (needs `pages: write` and `id-token: write`), or the branch/folder setting. The user enables Pages in the repository settings.
- Netlify/Vercel: the provider's Git integration is the safest path; the CLI (`netlify deploy`, `vercel`) needs the user to be logged in already.
- Health check: the public URL returns 200 and shows the new version or a known string.

## Docker on a VPS (SSH)

- Confirm: server access by SSH key, Docker installed, the image registry, the port and reverse proxy.
- Steps: build the image tagged with the release version (never only `latest`), push it to the registry, on the server `docker pull` the tag, `docker compose up -d`, then check logs.
- Keep the previous image tag so rollback is `compose up` with the old tag.
- Health check: container `healthy` status plus an HTTP request through the proxy.

## Laravel / PHP on a VPS or shared hosting

- Confirm: PHP version, document root pointing to `public/`, writable `storage` and `bootstrap/cache`, `.env` created on the server by the user.
- Steps: `git pull` or upload a release archive, `composer install --no-dev --optimize-autoloader`, `php artisan migrate --force` (only after a database backup), `php artisan config:cache route:cache view:cache`.
- Shared hosting without SSH: build locally, upload the archive, never upload `.env` or `vendor` caches built for another PHP version.
- Health check: a route that touches the database returns 200; `storage/logs` has no new errors.

## Node.js on a VPS or PaaS (Fly.io, Render, Railway, Heroku-like)

- Confirm: start command, port from `PORT`, environment variable names, build step.
- VPS: process manager (systemd or pm2) with restart on failure; reverse proxy with TLS.
- PaaS: use the provider's CLI or Git integration; the user logs in beforehand.
- Health check: `/health` or `/` returns 200, and the version endpoint (if any) shows the new tag.

## Python (Django/FastAPI/Flask)

- Confirm: WSGI/ASGI entry point, `ALLOWED_HOSTS`, static files, `DEBUG=False`.
- Steps: install pinned dependencies, `python manage.py migrate` (after backup), `collectstatic`, restart the service.
- Health check: a database-backed endpoint returns 200.

## .NET

- Confirm: runtime on the server (or self-contained publish), IIS or Kestrel behind a proxy, connection string names.
- Steps: `dotnet publish -c Release -o <folder>`, copy to the server, restart the service or app pool; migrations only after backup.
- Health check: a health endpoint or a known page returns 200.

## Mobile apps (Flutter, Android)

Deploy here means **building a signed artifact and handing it to the user**, not publishing to the stores.

- Confirm: version and build number in `pubspec.yaml`, signing keys held by the user (never in the repository).
- Steps: `flutter build appbundle --release` (Android) or `flutter build ipa` (needs macOS and Apple signing).
- Store upload (Play Console, App Store Connect) is done by the user or by their own pipeline. Do not ask for store credentials.
- Health check: install the artifact on a device or emulator and open the main flow.

## Claude Code plugin or library

- Release is the tag plus the repository; users install from the marketplace or the package registry.
- Validate before tagging: `claude plugin validate .` for plugins, the package's own `pack`/`build` for libraries. Registry publishing is the user's command to run.
