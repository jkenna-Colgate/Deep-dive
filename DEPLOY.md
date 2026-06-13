# Deployment

Production target: **Fly.io** with a persistent volume holding the SQLite DB and EPUB files.
`render.yaml` is a committed, **inert** fallback config — not actively deployed.

---

## Fly.io (production)

### One-time setup

```sh
# 1. Authenticate
fly auth login

# 2. Create the app (matches `app = "reading-companion"` in fly.toml)
fly apps create reading-companion

# 3. Create the persistent volume (mounted at /app/data per fly.toml [mounts])
fly volumes create reading_companion_data --region ewr --size 1
```

### Secrets

Never commit secrets. Set them as Fly.io secrets (encrypted, injected as env vars at runtime):

```sh
# Passphrase: store the BCRYPT HASH, never plaintext.
# Generate the hash locally:
python -c "import bcrypt; print(bcrypt.hashpw(b'YOUR-PASSPHRASE', bcrypt.gensalt()).decode())"

fly secrets set APP_PASSPHRASE_HASH='<paste-the-hash>'
fly secrets set ANTHROPIC_API_KEY='sk-ant-...'
fly secrets set MW_DICTIONARY_KEY='<merriam-webster-key>'
```

Non-secret config (`DB_PATH`, `BOOKS_DIR`, `COOKIE_SECURE`, `MONTHLY_TOKEN_CAP`) lives in
`fly.toml [env]` — these point storage at the volume and turn on the `Secure` cookie flag.

### Deploy

```sh
fly deploy
```

HTTPS is automatic (`force_https = true` on port 80 in fly.toml). Because `COOKIE_SECURE=true`
in production, the session cookie carries the `Secure` attribute and is only sent over HTTPS.

### Redeploy safety

The SQLite DB and book files live on the `reading_companion_data` volume mounted at `/app/data`.
`fly deploy` replaces the app image but leaves the volume intact, so library + history survive.

---

## Verification (post-deploy, from iPad Safari)

End-to-end happy path against the public `https://reading-companion.fly.dev` URL:

1. Login with the correct passphrase → reader loads. Wrong passphrase → rejected (401).
2. Import a public-domain EPUB (upload or URL).
3. Open the book, read a chapter.
4. Highlight a word → tap **Define** → definition appears.
5. Redeploy (`fly deploy`) → confirm the imported book is still there.

---

## Render (fallback only — NOT actively running)

`render.yaml` is a pre-configured escape hatch if Fly.io becomes problematic. To activate:

1. Create a Render Blueprint from this repo (`render.yaml` is auto-detected).
2. Set the same secrets in the Render dashboard (`sync: false` env vars):
   `APP_PASSPHRASE_HASH`, `ANTHROPIC_API_KEY`, `MW_DICTIONARY_KEY`.
3. The disk (`reading-companion-data`, mounted at `/var/data`) provides persistence;
   `DB_PATH`/`BOOKS_DIR` already point there in `render.yaml`.

Storage paths differ from Fly (`/var/data` vs `/app/data`) — that's expected; each platform sets
its own `DB_PATH`/`BOOKS_DIR` env values. Do not run both deployments against the same data.
