"""Publish the rendered grower dashboards as one static site on Dokploy.

The dashboard HTML is a build artifact under
``${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/grower-dashboard/``; this
module never writes it into the repository. What leaves the machine is a zip
built in a temporary directory: a generated index, a ``robots.txt`` that keeps
search engines out, and one folder per grower:

    index.html
    robots.txt
    ia-grower/index.html      (a copy of ia-grower_dashboard.html)

The zip goes to a Dokploy application through the public API's drop
deployment — no git commit of a 7 MB artifact, no registry, no SSH. The
application, project, and domain are created on first run and reused after
that, so republishing is one command.

Usage (from the runtime src, or through scripts/publish-grower-dashboard.sh)::

    python -m scripts.eda.grower_dashboard.publish --dry-run
    python -m scripts.eda.grower_dashboard.publish

Credentials come from the environment or from
``~/.config/my-farm-advisor/publish.env``:

    DOKPLOY_URL=https://dokploy.example.com
    DOKPLOY_API_KEY=...
    DASHBOARD_HOST=dashboard.example.com   (optional)
    DASHBOARD_PROJECT=dashboards           (optional)
    DASHBOARD_APPLICATION=dashboards-web   (optional)
"""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

DEFAULT_PROJECT = "dashboards"
DEFAULT_APPLICATION = "dashboards-web"
DEFAULT_HOST = "dashboard.tillemafarms.com"
DEFAULT_PORT = 80
DEFAULT_ENV_FILE = "~/.config/my-farm-advisor/publish.env"

#: A page rendered without the embedded basemap still has a map panel, but it
#: is a black rectangle with boundaries on it. Refuse to ship that by default.
MIN_HTML_BYTES = 1_000_000
PAYLOAD_MARKER = "const PAYLOAD ="
BASEMAP_MARKER = "data:image/jpeg;base64,"
TITLE_MARKER = "<title>"
ROBOTS = "User-agent: *\nDisallow: /\n"

# Dokploy sits behind Cloudflare, whose bot rules answer a bare
# "Python-urllib" signature with HTTP 403 (error 1010), so identify as a normal
# client and keep the tool name in a suffix.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36 my-farm-advisor-publish/1.0"
)


class PublishError(RuntimeError):
    """A publish cannot continue; the message is meant for the operator."""


# --------------------------------------------------------------------- config


def load_env_file(path: str | os.PathLike[str] | None) -> dict[str, str]:
    """Read simple ``KEY=VALUE`` lines, ignoring blanks and ``#`` comments.

    Values may be wrapped in single or double quotes. A missing file is not an
    error — every key can come from the process environment instead.
    """

    values: dict[str, str] = {}
    if not path:
        return values
    candidate = Path(path).expanduser()
    if not candidate.is_file():
        return values
    for line in candidate.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def settings(env: dict[str, str] | None = None) -> dict[str, str]:
    """Merge the credentials file under the process environment."""

    env = dict(env or {})
    merged = load_env_file(env.get("DASHBOARD_ENV_FILE", DEFAULT_ENV_FILE))
    merged.update({key: value for key, value in env.items() if value})
    merged.setdefault("DASHBOARD_PROJECT", DEFAULT_PROJECT)
    merged.setdefault("DASHBOARD_APPLICATION", DEFAULT_APPLICATION)
    merged.setdefault("DASHBOARD_HOST", DEFAULT_HOST)
    return merged


# ----------------------------------------------------------------------- sites


@dataclass
class Site:
    """One rendered dashboard, ready to be staged."""

    grower: str
    html_path: Path
    manifest_path: Path
    manifest: dict[str, Any] = field(default_factory=dict)
    html_bytes: int = 0

    @property
    def years(self) -> list[int]:
        years = self.manifest.get("years") or []
        return [int(year) for year in years]

    @property
    def field_count(self) -> int | None:
        count = self.manifest.get("field_count")
        return int(count) if count is not None else None

    @property
    def farm_name(self) -> str:
        return str(self.manifest.get("farm") or "")

    @property
    def generated_at(self) -> str:
        return str(self.manifest.get("generated_at") or "")

    @property
    def built_local(self) -> str:
        """Human-readable build time, manifest first, file mtime second."""

        stamp = self.generated_at
        if stamp:
            try:
                moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                return moment.strftime("%Y-%m-%d %H:%M UTC")
            except ValueError:
                pass
        if self.html_path.exists():
            return datetime.fromtimestamp(self.html_path.stat().st_mtime).strftime(
                "%Y-%m-%d %H:%M"
            )
        return "unknown"

    @property
    def url_path(self) -> str:
        return f"{self.grower}/"


def discover_sites(root: str | os.PathLike[str], growers: list[str] | None = None):
    """Find ``<grower>_dashboard.html`` files under ``root``.

    ``growers`` narrows the set; asking for a grower that has not been rendered
    is an error, because publishing a stale or missing page silently is worse
    than stopping.
    """

    root = Path(root)
    if not root.is_dir():
        raise PublishError(f"dashboard output directory not found: {root}")
    wanted = [g for g in (growers or []) if g]
    found: list[Site] = []
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        slug = directory.name
        html_path = directory / f"{slug}_dashboard.html"
        if not html_path.is_file():
            continue
        manifest_path = directory / f"{slug}_dashboard_manifest.json"
        manifest: dict[str, Any] = {}
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise PublishError(f"{manifest_path}: unreadable manifest ({error})") from error
        found.append(
            Site(
                grower=slug,
                html_path=html_path,
                manifest_path=manifest_path,
                manifest=manifest,
                html_bytes=html_path.stat().st_size,
            )
        )
    if wanted:
        missing = sorted(set(wanted) - {site.grower for site in found})
        if missing:
            raise PublishError(
                "no rendered dashboard for: "
                + ", ".join(missing)
                + f". Build it first with python -m scripts.eda.grower_dashboard --grower {missing[0]}"
            )
        found = [site for site in found if site.grower in set(wanted)]
    if not found:
        raise PublishError(f"no *_dashboard.html files under {root}")
    return found


def validate_site(site: Site, *, allow_degraded: bool = False) -> list[str]:
    """Return the reasons this artifact must not be published. Empty is good."""

    errors: list[str] = []
    if not site.html_path.is_file():
        return [f"{site.grower}: {site.html_path.name} is missing"]
    size = site.html_path.stat().st_size
    if size < MIN_HTML_BYTES:
        errors.append(
            f"{site.grower}: html is {size / 1e6:.1f} MB, below the "
            f"{MIN_HTML_BYTES / 1e6:.1f} MB floor — rebuild without "
            "GROWER_DASHBOARD_SKIP_BASEMAP"
        )
    head = site.html_path.read_text(encoding="utf-8", errors="replace")
    if PAYLOAD_MARKER not in head:
        errors.append(f"{site.grower}: html has no embedded PAYLOAD; it is not a dashboard page")
    if not allow_degraded and BASEMAP_MARKER not in head:
        errors.append(
            f"{site.grower}: html has no embedded basemap (the map would be a black "
            "panel) — rebuild without GROWER_DASHBOARD_SKIP_BASEMAP"
        )
    if TITLE_MARKER not in head:
        errors.append(f"{site.grower}: html has no <title>")
    if not site.manifest_path.is_file():
        errors.append(f"{site.grower}: manifest is missing ({site.manifest_path.name})")
        return errors
    manifest = site.manifest
    if str(manifest.get("grower") or "") != site.grower:
        errors.append(
            f"{site.grower}: manifest belongs to {manifest.get('grower')!r}, not this folder"
        )
    if not site.years:
        errors.append(f"{site.grower}: manifest lists no years")
    qa = manifest.get("qa") or {}
    if qa.get("status") != "pass":
        errors.append(f"{site.grower}: manifest QA status is {qa.get('status')!r}, not 'pass'")
    stamp = site.generated_at
    if stamp:
        try:
            built = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        except ValueError:
            built = 0.0
        written = site.html_path.stat().st_mtime
        if built and written < built - 300:
            errors.append(
                f"{site.grower}: html is older than its manifest (page written before "
                "the recorded build) — rerun the dashboard build"
            )
    return errors


# ----------------------------------------------------------------------- index


def _fmt_bytes(size: int) -> str:
    return f"{size / 1e6:.1f} MB"


def render_index(sites: list[Site], host: str) -> str:
    """A small self-contained landing page linking every published grower."""

    cards = []
    for site in sites:
        years = site.years
        span = f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0]) if years else "n/a"
        fields = f"{site.field_count} fields" if site.field_count is not None else "field count n/a"
        cards.append(
            f"""    <a class="card" href="{html.escape(site.url_path)}">
      <span class="grower">{html.escape(site.grower)}</span>
      <span class="farm">{html.escape(site.farm_name or "farm name not recorded")}</span>
      <span class="meta">{html.escape(span)} · {html.escape(fields)}</span>
      <span class="meta">Built {html.escape(site.built_local)} · {_fmt_bytes(site.html_bytes)}</span>
    </a>"""
        )
    body = "\n".join(cards)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Grower dashboards · {html.escape(host)}</title>
<style>
  :root {{ --ink: #1b1b1b; --muted: #5f6368; --line: #e3e3e3; --bg: #fafafa; --green: #2E7D32; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--ink);
         font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
  header {{ background: #fff; border-bottom: 1px solid var(--line); }}
  header .wrap {{ padding: 26px clamp(16px, 5vw, 40px) 18px; max-width: 860px; margin: 0 auto; }}
  h1 {{ margin: 0 0 4px; font-size: clamp(21px, 4.4vw, 27px); letter-spacing: -0.2px; }}
  header p {{ margin: 0; color: var(--muted); font-size: 14px; }}
  main {{ max-width: 860px; margin: 0 auto; padding: 22px clamp(14px, 4vw, 32px) 32px;
          display: grid; gap: 12px; }}
  .card {{ display: grid; gap: 3px; padding: 16px 18px; background: #fff;
           border: 1px solid var(--line); border-radius: 10px; text-decoration: none; color: inherit; }}
  .card:hover, .card:focus-visible {{ border-color: var(--green); background: #F7FBF7; }}
  .grower {{ font-size: 18px; font-weight: 650; letter-spacing: -0.1px; }}
  .farm {{ font-size: 14px; }}
  .meta {{ font-size: 13px; color: var(--muted); }}
  footer {{ padding: 0 clamp(14px, 4vw, 32px) 40px; }}
  footer .wrap {{ max-width: 860px; margin: 0 auto; color: var(--muted); font-size: 12.5px; }}
  code {{ background: #F1F5F9; border-radius: 4px; padding: 1px 5px; }}
</style>
</head>
<body>
<header>
  <div class="wrap">
    <h1>Grower dashboards</h1>
    <p>One page per grower. Field maps, NDVI, soil health, weather, and the month-by-month view.</p>
  </div>
</header>
<main>
{body}
</main>
<footer>
  <div class="wrap">
    <p>This site is public: anyone with the link can read field boundaries, soil, and NDVI.
    Search engines are kept out with <code>robots.txt</code>, not access control.</p>
    <p>Generated index — do not edit by hand. Republish after a dashboard rebuild with
    <code>scripts/publish-grower-dashboard.sh</code>.</p>
  </div>
</footer>
</body>
</html>
"""


def stage_site(sites: list[Site], output_dir: str | os.PathLike[str], host: str) -> Path:
    """Write the site tree and return its root. Existing files are replaced."""

    out = Path(output_dir)
    if out.exists():
        if any(out.iterdir()) and not (out / ".publisher-site").is_file():
            raise PublishError(
                f"refusing to replace {out}: it is not empty and was not staged by this "
                "publisher (delete it yourself or pick another --output-dir)"
            )
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".publisher-site").write_text(host + "\n", encoding="utf-8")
    (out / "index.html").write_text(render_index(sites, host), encoding="utf-8")
    (out / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    for site in sites:
        folder = out / site.grower
        folder.mkdir()
        shutil.copy2(site.html_path, folder / "index.html")
    return out


def build_archive(site_dir: str | os.PathLike[str], archive_path: str | os.PathLike[str]) -> Path:
    """Zip the staged site with the site root at the zip root."""

    site_dir = Path(site_dir)
    archive = Path(archive_path)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for path in sorted(site_dir.rglob("*")):
            if path.is_file() and not path.name.startswith("."):
                bundle.write(path, path.relative_to(site_dir).as_posix())
    return archive


def site_urls(host: str, sites: list[Site]) -> list[tuple[str, int]]:
    """``(path, expected bytes)`` pairs checked after a deploy."""

    pairs = [("/", len(render_index(sites, host).encode("utf-8")))]
    pairs.extend((f"/{site.url_path}", site.html_bytes) for site in sites)
    return pairs


# -------------------------------------------------------------------- dokploy


class Dokploy:
    """The slice of the Dokploy API this publisher needs.

    A transport callable can be injected for tests: it receives
    ``(method, url, headers, body)`` and returns ``(status, bytes)``.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 90.0,
        transport: Callable[[str, str, dict[str, str], bytes | None], tuple[int, bytes]]
        | None = None,
    ):
        if not base_url:
            raise PublishError("DOKPLOY_URL is not set")
        if not api_key:
            raise PublishError("DOKPLOY_API_KEY is not set")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport or self._http

    # -- transport -------------------------------------------------------

    @staticmethod
    def _http(method: str, url: str, headers: dict[str, str], body: bytes | None):
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def _call(self, method: str, route: str, payload: Any = None) -> Any:
        url = f"{self.base_url}/api/{route}"
        headers = {
            "x-api-key": self.api_key,
            "accept": "application/json",
            "user-agent": USER_AGENT,
        }
        body: bytes | None = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["content-type"] = "application/json"
        status, raw = self._transport(method, url, headers, body)
        if status >= 400:
            detail = raw.decode("utf-8", "replace")[:400]
            raise PublishError(f"{route} failed with HTTP {status}: {detail}")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return raw.decode("utf-8", "replace")

    def _upload(self, route: str, fields: dict[str, str], file_field: str, file_path: Path) -> Any:
        url = f"{self.base_url}/api/{route}"
        boundary = f"----mfa{uuid.uuid4().hex}"
        parts: list[bytes] = []
        for name, value in fields.items():
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n".encode("utf-8")
            )
        mime = mimetypes.guess_type(file_path.name)[0] or "application/zip"
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
            f'filename="{file_path.name}"\r\nContent-Type: {mime}\r\n\r\n'.encode("utf-8")
        )
        parts.append(file_path.read_bytes())
        parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)
        headers = {
            "x-api-key": self.api_key,
            "accept": "application/json",
            "user-agent": USER_AGENT,
            "content-type": f"multipart/form-data; boundary={boundary}",
        }
        status, raw = self._transport("POST", url, headers, body)
        if status >= 400:
            detail = raw.decode("utf-8", "replace")[:400]
            raise PublishError(f"{route} failed with HTTP {status}: {detail}")
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return raw.decode("utf-8", "replace")

    # -- resources -------------------------------------------------------

    def projects(self) -> list[dict]:
        return self._call("GET", "project.all") or []

    def ensure_project(self, name: str) -> tuple[str, str]:
        """Return ``(project_id, environment_id)``, creating the project if needed."""

        project = next((item for item in self.projects() if item.get("name") == name), None)
        if project is None:
            created = self._call("POST", "project.create", {"name": name}) or {}
            project_id = created.get("projectId") or created.get("id")
            if not project_id:
                # Some Dokploy versions answer with only the new project's
                # name, so re-read the list instead of guessing a key.
                project = next(
                    (item for item in self.projects() if item.get("name") == name), None
                )
            else:
                project = {"projectId": project_id, "environments": created.get("environments") or []}
        if project is None:
            raise PublishError(f"project {name!r} was not returned by the API")
        project_id = project.get("projectId")
        environments = project.get("environments") or []
        environment = next((e for e in environments if e.get("isDefault")), None)
        if environment is None and environments:
            environment = environments[0]
        if environment is None:
            detail = self._call("GET", f"project.one?projectId={project_id}") or {}
            environments = detail.get("environments") or []
            environment = next((e for e in environments if e.get("isDefault")), None) or (
                environments[0] if environments else None
            )
        if not environment:
            raise PublishError(f"project {name!r} has no environment")
        return project_id, environment["environmentId"]

    def find_application(self, name: str) -> dict | None:
        for project in self.projects():
            for environment in project.get("environments") or []:
                for application in environment.get("applications") or []:
                    if application.get("name") == name:
                        application["environmentId"] = environment.get("environmentId")
                        return application
        return None

    def ensure_application(self, name: str, environment_id: str, host: str) -> dict:
        application = self.find_application(name)
        if application is None:
            created = self._call(
                "POST",
                "application.create",
                {"name": name, "environmentId": environment_id, "sourceType": "drop"},
            ) or {}
            application_id = created.get("applicationId") or created.get("id")
            if application_id:
                application = {"applicationId": application_id, "environmentId": environment_id}
            else:
                application = self.find_application(name)
        if application is None:
            raise PublishError(f"application {name!r} was not returned by the API")
        application_id = application.get("applicationId")
        if not application_id:
            raise PublishError(f"application {name!r} has no id")

        # Static build: Dokploy serves the dropped tree with its nginx image.
        self._call(
            "POST",
            "application.saveBuildType",
            {
                "applicationId": application_id,
                "buildType": "static",
                "dockerfile": None,
                "dockerContextPath": None,
                "dockerBuildStage": None,
                "herokuVersion": None,
                "railpackVersion": None,
                "publishDirectory": None,
                "isStaticSpa": False,
            },
        )
        self.ensure_domain(application_id, host)
        return application

    def domains(self, application_id: str) -> list[dict]:
        return self._call("GET", f"domain.byApplicationId?applicationId={application_id}") or []

    def ensure_domain(self, application_id: str, host: str) -> None:
        for domain in self.domains(application_id):
            if domain.get("host") == host:
                return
        self._call(
            "POST",
            "domain.create",
            {
                "host": host,
                "applicationId": application_id,
                "domainType": "application",
                "port": DEFAULT_PORT,
                # Cloudflare terminates TLS at the edge and the tunnel speaks
                # plain HTTP to Traefik's :443 entrypoint; no ACME is needed on
                # the origin (same arrangement as the coder host).
                "https": True,
                "certificateType": "none",
                "path": "/",
                "internalPath": "/",
                "stripPath": False,
            },
        )

    # -- deployments -----------------------------------------------------

    def deploy(self, application_id: str, archive: Path) -> Any:
        return self._upload(
            "application.dropDeployment", {"applicationId": application_id}, "zip", archive
        )

    def deployments(self, application_id: str) -> list[dict]:
        payload = self._call("GET", f"deployment.all?applicationId={application_id}") or []
        if isinstance(payload, dict):
            payload = payload.get("deployments") or []
        return payload if isinstance(payload, list) else []

    def wait_for_deploy(self, application_id: str, timeout: float, poll: float = 4.0) -> dict:
        deadline = time.monotonic() + timeout
        record: dict = {}
        while time.monotonic() < deadline:
            entries = self.deployments(application_id)
            if entries:
                record = entries[0]
                status = str(record.get("status") or record.get("deploymentStatus") or "").lower()
                if status in {"done", "success", "completed"}:
                    return record
                if status in {"error", "failed", "cancelled"}:
                    raise PublishError(
                        f"deployment {status}: {record.get('deploymentId', 'unknown')} — "
                        "see Dokploy → Deployments for the log"
                    )
            time.sleep(poll)
        raise PublishError(
            f"deployment did not finish within {int(timeout)} s; check Dokploy → Deployments"
        )


# -------------------------------------------------------------------- verify


def fetch(url: str, timeout: float = 30.0) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def verify(
    base_url: str,
    expect: list[tuple[str, int]],
    *,
    timeout: float = 180.0,
    poll: float = 5.0,
    fetch: Callable[[str], tuple[int, bytes]] = fetch,
) -> list[str]:
    """Check every published path; return the failures (empty means good).

    Retries until ``timeout`` because the tunnel, Traefik, and the container
    take a few seconds to notice a new deployment.
    """

    failures: list[str] = []
    deadline = time.monotonic() + timeout
    pending = list(expect)
    # Always check once, even with a zero timeout: a bad timeout should not
    # turn into a silent pass.
    while pending:
        failures = []
        remaining: list[tuple[str, int]] = []
        for path, size in pending:
            url = f"{base_url.rstrip('/')}{path}"
            try:
                status, body = fetch(url)
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                failures.append(f"{url}: {error}")
                remaining.append((path, size))
                continue
            if status != 200:
                failures.append(f"{url}: HTTP {status}")
                remaining.append((path, size))
                continue
            if len(body) < max(1024, int(size * 0.9)):
                failures.append(f"{url}: {len(body)} bytes, expected about {size}")
                remaining.append((path, size))
        pending = remaining
        if not pending or time.monotonic() >= deadline:
            break
        time.sleep(poll)
    return failures


# ----------------------------------------------------------------------- main


def _default_site_dir(runtime_root: str | None) -> Path:
    if runtime_root:
        return Path(runtime_root) / "data-pipeline" / "shared" / "eda" / "grower-dashboard"
    return (
        Path.home()
        / "my-farm-advisor-runtime"
        / "data-pipeline"
        / "shared"
        / "eda"
        / "grower-dashboard"
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="publish-grower-dashboard",
        description="Stage the rendered grower dashboards as one static site and publish it on Dokploy.",
    )
    parser.add_argument("--grower", action="append", default=[], help="publish only this grower (repeatable)")
    parser.add_argument("--site-dir", help="directory holding <grower>/<grower>_dashboard.html")
    parser.add_argument("--output-dir", help="stage the site here instead of a temporary directory")
    parser.add_argument("--dry-run", action="store_true", help="validate and stage, then stop before uploading")
    parser.add_argument(
        "--allow-degraded",
        action="store_true",
        help="publish even when a page has no embedded basemap",
    )
    parser.add_argument("--skip-verify", action="store_true", help="do not check the live URLs afterwards")
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds to wait for the deploy and its URLs")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, env: dict[str, str] | None = None) -> int:
    args = parse_args(argv)
    config = settings(env if env is not None else dict(os.environ))
    runtime_root = config.get("DATA_PIPELINE_DATA_ROOT")
    site_dir = Path(args.site_dir).expanduser() if args.site_dir else _default_site_dir(runtime_root)
    host = config.get("DASHBOARD_HOST", DEFAULT_HOST)

    try:
        sites = discover_sites(site_dir, args.grower)
    except PublishError as error:
        print(f"publish: {error}", file=sys.stderr)
        return 2

    errors: list[str] = []
    for site in sites:
        errors.extend(validate_site(site, allow_degraded=args.allow_degraded))
    if errors:
        print("publish: refusing to publish —", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 2

    keep_staging = bool(args.output_dir) or args.dry_run
    staging = (
        Path(args.output_dir).expanduser()
        if args.output_dir
        else Path(tempfile.mkdtemp(prefix="grower-dashboard-site-"))
    )
    try:
        stage_site(sites, staging, host)
        for site in sites:
            print(
                f"  staged {site.grower:<14} {site.html_bytes / 1e6:5.2f} MB  "
                f"{len(site.years)} years  {site.field_count} fields"
            )
        urls = site_urls(host, sites)
        if args.dry_run:
            print(f"publish: dry run — site staged at {staging} (kept for inspection)")
            for path, size in urls:
                print(f"  https://{host}{path}  ({size / 1e3:.0f} kB)")
            return 0

        application_name = config.get("DASHBOARD_APPLICATION", DEFAULT_APPLICATION)
        project_name = config.get("DASHBOARD_PROJECT", DEFAULT_PROJECT)
        client = Dokploy(
            config.get("DOKPLOY_URL", ""),
            config.get("DOKPLOY_API_KEY", ""),
        )
        try:
            _, environment_id = client.ensure_project(project_name)
            application = client.ensure_application(application_name, environment_id, host)
            application_id = application["applicationId"]
        except PublishError as error:
            print(f"publish: {error}", file=sys.stderr)
            return 1

        archive = Path(str(staging) + ".zip")
        build_archive(staging, archive)
        print(f"publish: uploading {archive.stat().st_size / 1e6:.2f} MB to {application_name}")
        try:
            client.deploy(application_id, archive)
            record = client.wait_for_deploy(application_id, args.timeout)
        except PublishError as error:
            print(f"publish: {error}", file=sys.stderr)
            return 1
        print(f"publish: deployment {record.get('deploymentId', '')} finished")

        if not args.skip_verify:
            failures = verify(f"https://{host}", urls, timeout=args.timeout)
            if failures:
                print("publish: the deploy finished but the site did not answer —", file=sys.stderr)
                for failure in failures:
                    print(f"  - {failure}", file=sys.stderr)
                return 1
            for path, _ in urls:
                print(f"  ok https://{host}{path}")
        print(f"publish: live at https://{host}/")
        return 0
    finally:
        if not keep_staging and Path(staging).exists():
            shutil.rmtree(staging, ignore_errors=True)
            archive = Path(str(staging) + ".zip")
            if archive.exists():
                archive.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
