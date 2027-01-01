# Running and testing it on your computer

You need Docker, [uv](https://docs.astral.sh/uv/) 0.14 or newer, Node.js 24 and the PostgreSQL 18 command line tools.

| What | How |
|---|---|
| Whole system | `packaging/bundle/build.sh`, then `packaging/docker/build.sh dev`, then `.env` with `SERVER_ADDRESS=127.0.0.1` and `ER_VERSION=dev`, then `docker compose up -d` |
| Backend: style, types | In `backend`: `uv run ruff check .`, `uv run mypy` |
| Backend: tests | `docker run -d -p 55432:5432 -e POSTGRES_PASSWORD=super postgres:18.7`, then in `backend`: `uv run pytest` |
| Web page: style, types, tests | In `frontend`: `npm ci`, `npm run lint`, `npx tsc --noEmit`, `npm test` |
| Browser tests, English and Arabic | A new, unused system as above, then in `frontend`: `npx playwright test` |
| Logins with FreeRADIUS | `tests/radius-e2e/run.sh docker` |
| Installer | `tests/installer/container.sh debian:13 <folder with the bundle> fresh again upgrade broken delete` |
| Documents | `python3 tools/check-docs.py` |

GitHub runs all of this for every change ([ci.yml](../.github/workflows/ci.yml)).

## Publishing a version

1. Once, on your own computer: `packaging/release/new-key.sh`. Put the content of the file into the repository secret `RELEASE_SIGNING_KEY`, and keep a copy offline. Installed servers accept only versions signed with this key.
2. Set the version in `backend/pyproject.toml` and write `docs/releases/v<version>.md` in plain words.
3. After the merge, put the tag `v<version>` on `main`. The [release workflow](../.github/workflows/release.yml) builds, tests, signs and publishes everything.
4. The first time, make the three Docker packages public in the settings of GitHub Packages.
