# Containers and CI

## Run with Docker

Install and start Docker Engine or Docker Desktop with Linux containers. From
the extracted source directory:

```powershell
docker compose build --progress plain
docker compose up -d
docker compose ps
```

Open http://127.0.0.1:8765. The named `audit-data` volume holds private consent,
saved results and response receipts. Stop the app with `docker compose down`;
do not add `--volumes` unless you intend to delete that data. The container runs
as UID 10001. It listens on all container interfaces, while Compose publishes
the port only on host loopback. Host, session-token and Origin checks remain
active. Keep the published port and application port both 8765.

API keys already set in your shell, or a private local `.env`, are forwarded for
the explicitly listed services. The Docker build excludes `.env`, local data,
Git metadata and build caches. No credentials are baked into the image. Optional
SMTP configuration is described in EMAIL-AUDIT.md; it is not provided by the
default Compose file.

To inspect the CLI and run acceptance inside the built image:

```powershell
docker compose run --rm unincognito python -m unincognito --help
docker compose run --rm unincognito python scripts/check_ci.py
```

The second command runs tests and the synthetic offline evaluator. It does not
run a volunteer study or make live subject requests.

## CI and the equivalent local command

`.github/workflows/ci.yml` runs on pushes and pull requests across Python 3.11
and 3.12 on Ubuntu and Windows. Its commands are:

```powershell
python -m pip install -r requirements-lock.txt .
python scripts/check_ci.py
```

The runner invokes `python -m unittest discover -s tests -v`, enrolls the labelled
synthetic roster into a temporary directory, then runs the offline evaluator
against `fixtures/ground-truth.synthetic.json` and `fixtures/synthetic`. It
requires evaluator artifacts to exist and propagates failing exit codes.
Temporary evaluation data is discarded after the command finishes.

## Acceptance limits

Compose configuration validates on this Windows host. An actual Docker build
was attempted and failed before any build step because the Docker Linux engine
pipe was missing. `docker desktop start --detach` also failed: Docker Desktop's
Windows registry entry was unavailable. No successful image build, container
startup or in-container test result is claimed. Local CI-equivalent execution
is a separate check and does not establish that GitHub Actions has run.
