"""Actualizare automată din GitHub Releases.

Fluxul:
  1. check_latest()  -> întreabă GitHub care e ultimul release și ce installer are
  2. is_newer()      -> compară cu versiunea instalată (__version__)
  3. download()      -> descarcă SolarEvidenta-Setup-X.Y.Z.exe într-un folder temporar
  4. run_installer() -> pornește installer-ul în mod silențios; aplicația se închide,
                        Inno Setup o actualizează și o repornește

Merge doar dacă repository-ul (sau cel în care se publică release-urile) e public.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import requests

from . import __version__

DEFAULT_REPO = "MihaiK11/Evidenta-panouri-solare"
API = "https://api.github.com/repos/{repo}/releases/latest"
ASSET_PATTERN = re.compile(r"Setup.*\.exe$", re.IGNORECASE)


class UpdateError(RuntimeError):
    pass


@dataclass
class ReleaseInfo:
    version: str          # "0.4.0"
    tag: str              # "v0.4.0"
    notes: str            # textul release-ului de pe GitHub
    asset_name: str | None
    asset_url: str | None
    asset_size: int | None
    page_url: str


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.3.0' / '0.3' / '0.3.0-beta' -> (0, 3, 0)."""
    nums = re.findall(r"\d+", text.split("-")[0])
    parts = [int(n) for n in nums[:3]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(latest: str, current: str = __version__) -> bool:
    return parse_version(latest) > parse_version(current)


def release_from_json(data: dict) -> ReleaseInfo:
    tag = data.get("tag_name") or ""
    asset = next((a for a in data.get("assets") or [] if ASSET_PATTERN.search(a.get("name", ""))), None)
    return ReleaseInfo(
        version=".".join(map(str, parse_version(tag))),
        tag=tag,
        notes=(data.get("body") or "").strip(),
        asset_name=asset.get("name") if asset else None,
        asset_url=asset.get("browser_download_url") if asset else None,
        asset_size=asset.get("size") if asset else None,
        page_url=data.get("html_url") or "",
    )


def check_latest(repo: str = DEFAULT_REPO, timeout: float = 10.0) -> ReleaseInfo:
    try:
        resp = requests.get(API.format(repo=repo), timeout=timeout, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"SolarEvidenta/{__version__}",
        })
    except requests.RequestException as exc:
        raise UpdateError(f"Nu mă pot conecta la GitHub: {exc}") from exc
    if resp.status_code == 404:
        raise UpdateError("Nu găsesc release-uri. Repository-ul e privat sau nu are încă niciun release.")
    if resp.status_code == 403:
        raise UpdateError("GitHub a refuzat cererea (HTTP 403): prea multe verificări într-o oră "
                          "sau acces blocat de rețea. Încearcă mai târziu.")
    if resp.status_code != 200:
        raise UpdateError(f"GitHub a răspuns cu HTTP {resp.status_code}.")
    return release_from_json(resp.json())


def download(info: ReleaseInfo, progress=None, timeout: float = 30.0) -> Path:
    """Descarcă installer-ul. progress(primit, total) e apelat pe parcurs."""
    if not info.asset_url:
        raise UpdateError("Release-ul nu are un installer (.exe) atașat.")
    dest = Path(tempfile.gettempdir()) / (info.asset_name or f"SolarEvidenta-Setup-{info.version}.exe")
    try:
        with requests.get(info.asset_url, stream=True, timeout=timeout,
                          headers={"User-Agent": f"SolarEvidenta/{__version__}"}) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length") or info.asset_size or 0)
            got = 0
            with open(dest, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=256 * 1024):
                    fh.write(chunk)
                    got += len(chunk)
                    if progress:
                        progress(got, total)
    except requests.RequestException as exc:
        raise UpdateError(f"Descărcarea a eșuat: {exc}") from exc
    return dest


def can_self_update() -> bool:
    """Doar aplicația instalată (.exe făcut cu PyInstaller, pe Windows) se poate actualiza singură."""
    return bool(getattr(sys, "frozen", False)) and sys.platform.startswith("win")


def run_installer(path: Path) -> None:
    """Pornește installer-ul fără întrebări. Inno Setup închide aplicația,
    o actualizează și o repornește (vezi installer/SolarEvidenta.iss)."""
    flags = ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
    creation = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), *flags], creationflags=creation, close_fds=True)
