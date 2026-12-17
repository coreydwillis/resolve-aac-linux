#!/usr/bin/env python3
"""Manage DaVinci Resolve Studio AAC playback and export plugins on Linux.

Designed for Bazzite Linux (davincibox / Distrobox), other immutable distros,
and traditional Linux installations using only the Python 3.8+ standard library.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
import urllib.error
import urllib.request

APP_NAME = "resolve-aac"
APP_VERSION = "0.1.0"
DEFAULT_ROOT = "/opt/resolve"
FLATPAK_APP_ID = "com.blackmagic.ResolveStudio"

SDK_SUBPATH = "Developer/CodecPlugin/Examples/x264_encoder_plugin"
SDK_FILES = [
    "include/IOPluginDefs.h",
    "include/IOPluginProps.h",
    "wrapper/host_api.h",
    "wrapper/host_api.cpp",
    "wrapper/plugin_api.h",
    "wrapper/plugin_api.cpp",
]
BUNDLE_NAMES = ["aac_decoder_probe", "aac_fdk_plugin"]

DEFAULT_SOURCES: Dict[str, object] = {
    "schema": 1,
    "upstream": {
        "name": "hexitnz/resolve-linux-aac-full",
        "repo_url": "https://github.com/hexitnz/resolve-linux-aac-full.git",
        "github_repo": "hexitnz/resolve-linux-aac-full",
        "ref": "4308eb6",
        "license": "GPL-2.0-only",
    },
    "verified_resolve_versions": [
        "21.0.4.0005",
        "21.1.1.0010",
        "21.2.1",
        "21.2.2",
        "21.2.6",
    ],
    "fallback_upstreams": [
        "https://github.com/hexitnz/resolve-linux-aac-full",
        "https://github.com/GloriousEggroll/dvcp-aac",
    ],
}


class CliError(RuntimeError):
    """User-facing error with a clean exit message."""


@dataclass
class DistroboxContainer:
    container_id: str
    name: str
    status: str
    image: str

    @property
    def running(self) -> bool:
        return self.status.strip().lower().startswith("up")

    @property
    def is_davincibox(self) -> bool:
        return self.name.lower() == "davincibox" or "davincibox" in self.image.lower()


@dataclass
class Target:
    mode: str  # "distrobox", "native", "flatpak"
    root: str = DEFAULT_ROOT
    container: Optional[str] = None
    container_status: Optional[str] = None
    resolve_version: Optional[str] = None
    has_sdk: bool = False
    writable: bool = False
    inside_container: bool = False

    def display_name(self) -> str:
        if self.mode == "distrobox" and self.container:
            status = f" ({self.container_status})" if self.container_status else ""
            return f"distrobox:{self.container}{status} [{self.root}]"
        if self.mode == "flatpak":
            return f"flatpak:{FLATPAK_APP_ID}"
        return f"native [{self.root}]"

    def wrap_command(self, cmd: Sequence[str], use_sudo: bool = False) -> List[str]:
        inner = (["sudo"] if use_sudo else []) + list(cmd)
        if self.mode == "distrobox" and self.container:
            return ["distrobox", "enter", self.container, "--"] + inner
        return inner


@dataclass
class PluginStatus:
    name: str
    bundle_exists: bool
    binary_exists: bool
    executable: bool
    sha256: Optional[str] = None
    expected_sha256: Optional[str] = None

    @property
    def checksum_matches(self) -> Optional[bool]:
        if self.expected_sha256 is None or self.sha256 is None:
            return None
        return self.sha256 == self.expected_sha256


@dataclass
class DoctorReport:
    os_name: str
    immutable_host: bool
    inside_container: bool
    container_runtime: Optional[str]
    target: Optional[Target]
    resolve_running_pids: List[str] = field(default_factory=list)
    patcher_warnings: List[str] = field(default_factory=list)
    plugins: List[PluginStatus] = field(default_factory=list)
    install_record_present: bool = False
    cached_release: Optional[Path] = None
    signature_check_passed: Optional[bool] = None
    signature_check_output: str = ""
    skipped_stopped_containers: List[str] = field(default_factory=list)


def data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base.resolve() / APP_NAME


def cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base.resolve() / APP_NAME


def releases_dir() -> Path:
    return data_dir() / "releases"


def current_state_path() -> Path:
    return data_dir() / "current.json"


def format_cmd(cmd: Sequence[str]) -> str:
    return " ".join(shlex.quote(str(part)) for part in cmd)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_sources(explicit_path: Optional[Path] = None) -> Dict[str, object]:
    candidates: List[Path] = []
    if explicit_path is not None:
        if not explicit_path.is_file():
            raise CliError(f"Sources manifest not found: {explicit_path}")
        candidates.append(explicit_path)
    else:
        candidates.append(Path(__file__).resolve().parent / "sources.json")
        candidates.append(data_dir() / "sources.json")

    for candidate in candidates:
        if candidate.is_file():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise CliError(f"Failed to parse {candidate}: {exc}") from exc
    return json.loads(json.dumps(DEFAULT_SOURCES))


def read_os_release(path: Path = Path("/etc/os-release")) -> Tuple[str, bool]:
    info: Dict[str, str] = {}
    if path.is_file():
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            info[key] = val.strip().strip('"')
    pretty = info.get("PRETTY_NAME") or info.get("NAME") or platform.platform()
    version = info.get("VERSION_ID")
    if version and version not in pretty:
        pretty = f"{pretty} {version}"
    os_id = info.get("ID", "").lower()
    variant = info.get("VARIANT_ID", "").lower()
    immutable_markers = {"bazzite", "aurora", "bluefin", "silverblue", "kinoite", "steamos"}
    is_immutable = (
        os_id in immutable_markers
        or variant in immutable_markers
        or Path("/run/ostree-booted").exists()
    )
    return pretty, is_immutable


def is_inside_container() -> bool:
    return bool(os.environ.get("CONTAINER_ID")) or Path("/run/.containerenv").exists()


def detect_container_runtime(preferred: Optional[str] = None) -> Optional[str]:
    candidates = [preferred] if preferred else ["podman", "docker"]
    for candidate in candidates:
        if not candidate or not shutil.which(candidate):
            continue
        res = subprocess.run(
            [candidate, "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if res.returncode == 0:
            return candidate
    return None


def parse_distrobox_list(output: str) -> List[DistroboxContainer]:
    containers: List[DistroboxContainer] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or "|" not in line:
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) < 4:
            continue
        if parts[0].upper() == "ID" and parts[1].upper() == "NAME":
            continue
        containers.append(
            DistroboxContainer(
                container_id=parts[0],
                name=parts[1],
                status=parts[2],
                image=parts[3],
            )
        )
    return containers


def list_distrobox_containers() -> List[DistroboxContainer]:
    if not shutil.which("distrobox"):
        return []
    res = subprocess.run(
        ["distrobox", "list", "--no-color"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    if res.returncode != 0:
        return []
    return parse_distrobox_list(res.stdout)


def parse_resolve_version(text: str) -> Optional[str]:
    match = re.search(r"DaVinci Resolve(?:\s+Studio)?\s+([0-9]+(?:\.[0-9]+)+)", text)
    return match.group(1) if match else None


def _probe_script(root: str) -> str:
    sdk_rel = json.dumps(SDK_SUBPATH)
    sdk_files = json.dumps(SDK_FILES)
    bundles = json.dumps(BUNDLE_NAMES)
    return (
        "import hashlib, json, os\n"
        "from pathlib import Path\n"
        f"root = Path({json.dumps(root)})\n"
        "out = {'has_resolve': (root / 'bin' / 'resolve').is_file(), 'writable': os.access(str(root), os.W_OK)}\n"
        "version = None\n"
        "for rel in ('docs/Welcome.txt', 'docs/ReadMe.html', 'docs/ReadMe.txt'):\n"
        "    p = root / rel\n"
        "    if p.is_file():\n"
        "        out['version_text'] = p.read_text(encoding='utf-8', errors='replace')[:2000]\n"
        "        break\n"
        f"sdk_dir = root / {sdk_rel}\n"
        f"out['has_sdk'] = all((sdk_dir / f).is_file() for f in {sdk_files})\n"
        "pids = []\n"
        "target_exe = str((root / 'bin' / 'resolve').resolve()) if out['has_resolve'] else None\n"
        "if target_exe:\n"
        "    for item in Path('/proc').iterdir():\n"
        "        if not item.name.isdigit(): continue\n"
        "        try:\n"
        "            exe = os.readlink(str(item / 'exe'))\n"
        "        except OSError:\n"
        "            continue\n"
        "        if exe.endswith(' (deleted)'): exe = exe[:-10]\n"
        "        try:\n"
        "            if str(Path(exe).resolve()) == target_exe: pids.append(item.name)\n"
        "        except OSError:\n"
        "            pass\n"
        "out['running_pids'] = pids\n"
        "warnings = []\n"
        "bin_dir = root / 'bin'\n"
        "if bin_dir.is_dir():\n"
        "    for cand in sorted(bin_dir.iterdir()):\n"
        "        name = cand.name.lower()\n"
        "        if name.startswith('resolve.') and any(tok in name for tok in ('bak', 'orig', 'aacfix', 'patch')):\n"
        "            warnings.append(f'Found possible binary-patcher backup: {cand}')\n"
        "out['patcher_warnings'] = warnings\n"
        "state_path = root / '.aac-plugin-install.json'\n"
        "expected = {}\n"
        "out['install_record_present'] = state_path.is_file()\n"
        "if state_path.is_file():\n"
        "    try:\n"
        "        st = json.loads(state_path.read_text(encoding='utf-8'))\n"
        "        for rec in st.get('plugins', []):\n"
        "            expected[rec.get('path', '')] = rec.get('sha256')\n"
        "    except Exception:\n"
        "        pass\n"
        "plugins = []\n"
        f"for name in {bundles}:\n"
        "    bundle_rel = f'IOPlugins/{name}.dvcp.bundle'\n"
        "    bundle = root / bundle_rel\n"
        "    binary = bundle / 'Contents' / 'Linux-x86-64' / f'{name}.dvcp'\n"
        "    digest = None\n"
        "    if binary.is_file():\n"
        "        h = hashlib.sha256()\n"
        "        with binary.open('rb') as fh:\n"
        "            for chunk in iter(lambda: fh.read(1024 * 1024), b''): h.update(chunk)\n"
        "        digest = h.hexdigest()\n"
        "    plugins.append({\n"
        "        'name': name,\n"
        "        'bundle_exists': bundle.is_dir(),\n"
        "        'binary_exists': binary.is_file(),\n"
        "        'executable': binary.is_file() and os.access(str(binary), os.X_OK),\n"
        "        'sha256': digest,\n"
        "        'expected_sha256': expected.get(bundle_rel),\n"
        "    })\n"
        "out['plugins'] = plugins\n"
        "print(json.dumps(out))\n"
    )


def probe_context(root: str, container: Optional[str] = None) -> Optional[Dict[str, object]]:
    cmd = ["python3", "-c", _probe_script(root)]
    if container:
        cmd = ["distrobox", "enter", container, "--"] + cmd
    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    if res.returncode != 0:
        return None
    # distrobox enter can emit notice lines before stdout; parse the last JSON line.
    for line in reversed(res.stdout.splitlines()):
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                continue
    return None


def detect_flatpak_resolve() -> bool:
    if not shutil.which("flatpak"):
        return False
    res = subprocess.run(
        ["flatpak", "info", FLATPAK_APP_ID],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return res.returncode == 0


def detect_target(
    root: str = DEFAULT_ROOT,
    container: Optional[str] = None,
    native_only: bool = False,
) -> Tuple[Optional[Target], Optional[Dict[str, object]], List[str]]:
    """Detect Resolve Studio without waking stopped unrelated Distrobox containers."""
    in_box = is_inside_container()
    skipped_stopped: List[str] = []

    if native_only and container:
        raise CliError("Cannot combine --native with --container.")

    if container:
        probe = probe_context(root, container=container)
        if not probe or not probe.get("has_resolve"):
            raise CliError(
                f"DaVinci Resolve executable not found at {root}/bin/resolve inside container '{container}'."
            )
        target = Target(
            mode="distrobox",
            root=root,
            container=container,
            resolve_version=parse_resolve_version(str(probe.get("version_text", ""))),
            has_sdk=bool(probe.get("has_sdk")),
            writable=bool(probe.get("writable")),
            inside_container=in_box,
        )
        return target, probe, skipped_stopped

    if not native_only and not in_box:
        containers = list_distrobox_containers()
        davinci_boxes = [c for c in containers if c.is_davincibox]
        other_running = [c for c in containers if not c.is_davincibox and c.running]
        skipped_stopped = [c.name for c in containers if not c.is_davincibox and not c.running]

        for box in davinci_boxes + other_running:
            probe = probe_context(root, container=box.name)
            if probe and probe.get("has_resolve"):
                target = Target(
                    mode="distrobox",
                    root=root,
                    container=box.name,
                    container_status=box.status,
                    resolve_version=parse_resolve_version(str(probe.get("version_text", ""))),
                    has_sdk=bool(probe.get("has_sdk")),
                    writable=bool(probe.get("writable")),
                    inside_container=in_box,
                )
                return target, probe, skipped_stopped

    probe = probe_context(root, container=None)
    if probe and probe.get("has_resolve"):
        target = Target(
            mode="native",
            root=root,
            resolve_version=parse_resolve_version(str(probe.get("version_text", ""))),
            has_sdk=bool(probe.get("has_sdk")),
            writable=bool(probe.get("writable")),
            inside_container=in_box,
        )
        return target, probe, skipped_stopped

    if not native_only and detect_flatpak_resolve():
        return Target(mode="flatpak", root=root, inside_container=in_box), None, skipped_stopped

    return None, None, skipped_stopped


def verify_release_package(release_dir: Path) -> None:
    manifest = release_dir / "SHA256SUMS"
    if not manifest.is_file():
        raise CliError(f"Release directory is missing SHA256SUMS: {release_dir}")
    if not (release_dir / "install.py").is_file():
        raise CliError(f"Release directory is missing install.py: {release_dir}")
    if not (release_dir / "tools" / "check-resolve").is_file():
        raise CliError(f"Release directory is missing tools/check-resolve: {release_dir}")

    for raw in manifest.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if "  " not in line:
            raise CliError(f"Malformed SHA256SUMS line in {manifest}: {line}")
        expected, rel = line.split("  ", 1)
        rel_path = Path(rel)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            raise CliError(f"Unsafe path in SHA256SUMS: {rel}")
        full = release_dir / rel_path
        if not full.is_file() or full.is_symlink():
            raise CliError(f"Missing or invalid file listed in SHA256SUMS: {rel}")
        actual = sha256_file(full)
        if actual != expected:
            raise CliError(f"Checksum mismatch for {rel}: expected {expected}, got {actual}")


def safe_extract_tarball(archive: Path, dest: Path) -> Path:
    """Safely extract a release .tar.gz and return the extracted release root."""
    with tarfile.open(str(archive), "r:*") as tar:
        members = tar.getmembers()
        if not members:
            raise CliError(f"Archive is empty: {archive}")
        for member in members:
            parts = Path(member.name).parts
            if member.name.startswith("/") or ".." in parts:
                raise CliError(f"Refusing unsafe archive member path: {member.name}")
            if not (member.isdir() or member.isfile()):
                raise CliError(f"Refusing non-regular archive member: {member.name}")
        tar.extractall(str(dest))

    if (dest / "SHA256SUMS").is_file():
        return dest
    subdirs = [p for p in dest.iterdir() if p.is_dir()]
    if len(subdirs) == 1 and (subdirs[0] / "SHA256SUMS").is_file():
        return subdirs[0]
    raise CliError(f"Could not find SHA256SUMS inside extracted archive: {archive}")


def save_current_release(release_path: Path, meta: Dict[str, object]) -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    payload = dict(meta)
    payload["release_dir"] = str(release_path.resolve())
    payload["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp = current_state_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, current_state_path())


def get_cached_release() -> Optional[Path]:
    state_file = current_state_path()
    if not state_file.is_file():
        return None
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        candidate = Path(state["release_dir"])
        if candidate.is_dir() and (candidate / "install.py").is_file():
            return candidate
    except (OSError, KeyError, json.JSONDecodeError):
        return None
    return None


def cache_release_dir(source_release: Path, label: str, meta: Dict[str, object]) -> Path:
    verify_release_package(source_release)
    releases_dir().mkdir(parents=True, exist_ok=True)
    safe_label = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-") or "release"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target_dir = releases_dir() / f"{safe_label}-{stamp}"
    shutil.copytree(source_release, target_dir)
    # Ensure helper tools remain executable after copy.
    for rel in [
        "install.py",
        "tools/check-resolve",
        "aac_decoder_probe.dvcp.bundle/Contents/Linux-x86-64/aac_decoder_probe.dvcp",
        "aac_fdk_plugin.dvcp.bundle/Contents/Linux-x86-64/aac_fdk_plugin.dvcp",
    ]:
        p = target_dir / rel
        if p.is_file():
            p.chmod(p.stat().st_mode | 0o755)
    save_current_release(target_dir, meta)
    return target_dir


def download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, dest.open("wb") as out:
            shutil.copyfileobj(resp, out)
    except urllib.error.URLError as exc:
        raise CliError(f"Failed to download {url}: {exc}") from exc


def fetch_prebuilt_release(github_repo: str, tag: Optional[str], dry_run: bool) -> Path:
    api_url = (
        f"https://api.github.com/repos/{github_repo}/releases/tags/{tag}"
        if tag
        else f"https://api.github.com/repos/{github_repo}/releases/latest"
    )
    if dry_run:
        print(f"[dry-run] Would query GitHub release metadata: {api_url}")
        return releases_dir() / "dry-run-prebuilt"

    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            release_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise CliError(
            f"Could not fetch GitHub release from {api_url} (HTTP {exc.code}). "
            "Try building from source with `resolve-aac install --build`."
        ) from exc
    except urllib.error.URLError as exc:
        raise CliError(f"Network error contacting GitHub API: {exc}") from exc

    assets = release_data.get("assets", [])
    tar_asset = next(
        (a for a in assets if str(a.get("name", "")).endswith(".tar.gz")),
        None,
    )
    if not tar_asset:
        raise CliError(
            f"Release {release_data.get('tag_name', '(unknown)')} in {github_repo} "
            "does not publish a .tar.gz plugin archive. Use `resolve-aac install --build` instead."
        )

    sha_asset = next(
        (a for a in assets if a.get("name") == f"{tar_asset['name']}.sha256"),
        None,
    )
    release_tag = str(release_data.get("tag_name") or "prebuilt")

    with tempfile.TemporaryDirectory(prefix="resolve-aac-prebuilt-") as tmp:
        tmp_path = Path(tmp)
        archive_path = tmp_path / tar_asset["name"]
        print(f"Downloading prebuilt release {release_tag} ({tar_asset['name']})...")
        download_file(tar_asset["browser_download_url"], archive_path)

        if sha_asset:
            sha_path = tmp_path / sha_asset["name"]
            download_file(sha_asset["browser_download_url"], sha_path)
            expected = sha_path.read_text(encoding="utf-8").strip().split()[0]
            actual = sha256_file(archive_path)
            if actual != expected:
                raise CliError(
                    f"Downloaded archive checksum mismatch: expected {expected}, got {actual}"
                )
            print("Verified release archive SHA-256 checksum.")

        extract_root = tmp_path / "extracted"
        extract_root.mkdir()
        release_root = safe_extract_tarball(archive_path, extract_root)
        return cache_release_dir(
            release_root,
            label=f"prebuilt-{release_tag}",
            meta={
                "source": "prebuilt",
                "github_repo": github_repo,
                "tag": release_tag,
                "asset": tar_asset["name"],
            },
        )


def import_archive(archive_path: Path, dry_run: bool) -> Path:
    resolved = archive_path.expanduser().resolve()
    if not resolved.is_file():
        raise CliError(f"Archive not found: {resolved}")
    if dry_run:
        print(f"[dry-run] Would extract, verify SHA256SUMS, and cache: {resolved}")
        return releases_dir() / "dry-run-archive"

    sha_sidecar = resolved.with_name(resolved.name + ".sha256")
    if sha_sidecar.is_file():
        expected = sha_sidecar.read_text(encoding="utf-8").strip().split()[0]
        actual = sha256_file(resolved)
        if actual != expected:
            raise CliError(f"Archive checksum mismatch against {sha_sidecar.name}")
        print(f"Verified archive against {sha_sidecar.name}.")

    with tempfile.TemporaryDirectory(prefix="resolve-aac-archive-") as tmp:
        tmp_path = Path(tmp)
        release_root = safe_extract_tarball(resolved, tmp_path)
        return cache_release_dir(
            release_root,
            label=resolved.stem.replace(".tar", ""),
            meta={"source": "archive", "archive": str(resolved)},
        )


def extract_sdk_files(target: Target, dest_sdk: Path) -> None:
    """Copy only the 6 required Resolve CodecPlugin SDK files into dest_sdk."""
    if target.mode == "native":
        src_sdk = Path(target.root) / SDK_SUBPATH
        for rel in SDK_FILES:
            src_file = src_sdk / rel
            if not src_file.is_file():
                raise CliError(f"Missing Resolve SDK file: {src_file}")
            dst_file = dest_sdk / rel
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
        return

    if target.mode == "distrobox" and target.container:
        src_sdk = Path(target.root) / SDK_SUBPATH
        copy_script = (
            "import shutil\n"
            "from pathlib import Path\n"
            f"src = Path({json.dumps(str(src_sdk))})\n"
            f"dst = Path({json.dumps(str(dest_sdk))})\n"
            f"for rel in {json.dumps(SDK_FILES)}:\n"
            "    s = src / rel\n"
            "    if not s.is_file():\n"
            "        raise SystemExit(f'Missing Resolve SDK file: {s}')\n"
            "    d = dst / rel\n"
            "    d.parent.mkdir(parents=True, exist_ok=True)\n"
            "    shutil.copy2(s, d)\n"
        )
        cmd = target.wrap_command(["python3", "-c", copy_script], use_sudo=False)
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        if res.returncode != 0:
            err = (res.stderr or res.stdout).strip()
            raise CliError(f"Failed to extract Resolve SDK files from {target.container}: {err}")
        for rel in SDK_FILES:
            if not (dest_sdk / rel).is_file():
                raise CliError(f"SDK file failed to copy out of {target.container}: {rel}")
        return

    raise CliError(f"Cannot extract SDK files for target mode: {target.mode}")


def build_from_source(
    target: Target,
    repo_url: str,
    ref: str,
    source_dir: Optional[Path],
    runtime_pref: Optional[str],
    decode_only: bool,
    jobs: Optional[int],
    keep_builder_image: bool,
    dry_run: bool,
) -> Path:
    if target.inside_container:
        raise CliError(
            "You appear to be running inside a container. Run `resolve-aac install --build` "
            "from your Linux/Bazzite host terminal so Podman or Docker can run the builder container."
        )

    runtime = detect_container_runtime(runtime_pref)
    if not runtime:
        if dry_run:
            runtime = runtime_pref or "podman"
        else:
            raise CliError(
                "A working Podman or Docker engine is required on the host to build from source. "
                "Alternatively, pass --prebuilt or --archive <file.tar.gz>."
            )

    if not target.has_sdk and not dry_run:
        raise CliError(
            f"Resolve CodecPlugin SDK files not found under {target.root}/{SDK_SUBPATH}. "
            "Ensure DaVinci Resolve Studio is installed, or use --prebuilt / --archive."
        )

    if dry_run:
        if source_dir:
            print(f"[dry-run] Would use existing upstream source directory: {source_dir}")
        else:
            print(f"[dry-run] Would clone {repo_url} at ref {ref} into a temporary directory")
        print(f"[dry-run] Would extract {len(SDK_FILES)} SDK files from {target.display_name()} into temp dir")
        if keep_builder_image:
            print(f"[dry-run] Would pre-pull pinned Rocky Linux 8 builder image via {runtime} so it is preserved")
        build_cmd = [
            "python3",
            "build.py",
            "--runtime",
            runtime,
            "--sdk",
            "<temp-sdk-dir>",
            "--output",
            "<temp-release-dir>",
        ]
        if decode_only:
            build_cmd.append("--decode-only")
        if jobs:
            build_cmd.extend(["--jobs", str(jobs)])
        print(f"[dry-run] Would run: {format_cmd(build_cmd)}")
        print(f"[dry-run] Would verify SHA256SUMS, cache output under {releases_dir()}, and delete temp SDK copy")
        return releases_dir() / "dry-run-build"

    if not source_dir and not shutil.which("git"):
        raise CliError("git is required to clone the upstream plugin source. Install git or pass --source-dir.")

    work_base = cache_dir()
    work_base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="work-", dir=str(work_base)) as tmp:
        tmp_path = Path(tmp)
        sdk_dir = tmp_path / "sdk"
        sdk_dir.mkdir()
        build_out = tmp_path / "aac-plugin-release"

        if source_dir:
            src_root = source_dir.expanduser().resolve()
            if not (src_root / "build.py").is_file():
                raise CliError(f"build.py not found in source directory: {src_root}")
            commit_label = f"local-{src_root.name}"
        else:
            src_root = tmp_path / "upstream"
            print(f"Cloning {repo_url} (ref: {ref})...")
            subprocess.run(["git", "clone", "--quiet", repo_url, str(src_root)], check=True)
            subprocess.run(["git", "-C", str(src_root), "checkout", "--quiet", ref], check=True)
            sha = subprocess.check_output(
                ["git", "-C", str(src_root), "rev-parse", "--short", "HEAD"],
                universal_newlines=True,
            ).strip()
            commit_label = f"build-{sha}"

        if keep_builder_image:
            lock_path = src_root / "sources.lock.json"
            if lock_path.is_file():
                image = json.loads(lock_path.read_text(encoding="utf-8")).get("image")
                if image:
                    inspect = subprocess.run(
                        [runtime, "image", "inspect", image],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    if inspect.returncode != 0:
                        print(f"Pre-pulling builder image so it stays cached: {image}")
                        subprocess.run(
                            [runtime, "pull", "--platform", "linux/amd64", image],
                            check=True,
                        )

        print(f"Extracting {len(SDK_FILES)} Resolve SDK files from {target.display_name()}...")
        extract_sdk_files(target, sdk_dir)

        build_cmd = [
            sys.executable,
            str(src_root / "build.py"),
            "--runtime",
            runtime,
            "--sdk",
            str(sdk_dir),
            "--output",
            str(build_out),
        ]
        if decode_only:
            build_cmd.append("--decode-only")
        if jobs:
            build_cmd.extend(["--jobs", str(jobs)])

        print(f"Building AAC plugin(s) with {runtime} (Rocky Linux 8 container)...")
        subprocess.run(build_cmd, cwd=str(src_root), check=True)

        cached = cache_release_dir(
            build_out,
            label=commit_label,
            meta={
                "source": "build",
                "repo_url": str(src_root) if source_dir else repo_url,
                "ref": ref,
                "decode_only": decode_only,
                "runtime": runtime,
            },
        )
        print(f"Cached verified release package at: {cached}")
        return cached


def run_target_installer(
    target: Target,
    release_dir: Path,
    action: str,
    dry_run: bool,
) -> subprocess.CompletedProcess:
    use_sudo = (action in ("install", "uninstall")) and (not target.writable)
    cmd = target.wrap_command(
        ["python3", str(release_dir / "install.py"), action, "--root", target.root],
        use_sudo=use_sudo,
    )
    if dry_run:
        print(f"[dry-run] Would run: {format_cmd(cmd)}")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    return subprocess.run(cmd, cwd=str(release_dir))


def run_check_resolve(target: Target, release_dir: Path) -> Tuple[bool, str]:
    checker = release_dir / "tools" / "check-resolve"
    if not checker.is_file():
        return False, f"Missing checker binary: {checker}"
    cmd = target.wrap_command([str(checker), f"{target.root}/bin/resolve"], use_sudo=False)
    res = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    return res.returncode == 0, res.stdout.strip()


def tail_resolve_logs(max_lines: int = 25) -> List[str]:
    log_path = Path.home() / ".local" / "share" / "DaVinciResolve" / "logs" / "ResolveDebug.txt"
    if not log_path.is_file():
        return [f"Resolve log not found at {log_path}"]
    pattern = re.compile(r"aac_fdk|aac_decoder|IOPlugins|AAC bridge", re.IGNORECASE)
    matches = [
        line
        for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if pattern.search(line)
    ]
    if not matches:
        return [f"No AAC/IOPlugins entries found in {log_path}"]
    return matches[-max_lines:]


def build_doctor_report(
    root: str,
    container: Optional[str],
    native_only: bool,
    runtime_pref: Optional[str],
) -> DoctorReport:
    os_name, immutable = read_os_release()
    in_box = is_inside_container()
    runtime = detect_container_runtime(runtime_pref)
    target, probe, skipped = detect_target(root=root, container=container, native_only=native_only)
    cached = get_cached_release()

    report = DoctorReport(
        os_name=os_name,
        immutable_host=immutable,
        inside_container=in_box,
        container_runtime=runtime,
        target=target,
        cached_release=cached,
        skipped_stopped_containers=skipped,
    )

    if probe:
        report.resolve_running_pids = [str(p) for p in probe.get("running_pids", [])]
        report.patcher_warnings = [str(w) for w in probe.get("patcher_warnings", [])]
        report.install_record_present = bool(probe.get("install_record_present"))
        for item in probe.get("plugins", []):
            report.plugins.append(
                PluginStatus(
                    name=str(item["name"]),
                    bundle_exists=bool(item["bundle_exists"]),
                    binary_exists=bool(item["binary_exists"]),
                    executable=bool(item["executable"]),
                    sha256=item.get("sha256"),
                    expected_sha256=item.get("expected_sha256"),
                )
            )

    if target and target.mode in ("distrobox", "native") and cached:
        ok, out = run_check_resolve(target, cached)
        report.signature_check_passed = ok
        report.signature_check_output = out

    return report


def cmd_doctor(args: argparse.Namespace) -> int:
    report = build_doctor_report(
        root=args.root,
        container=args.container,
        native_only=args.native,
        runtime_pref=args.runtime,
    )

    print(f"{APP_NAME} {APP_VERSION} - Environment Doctor")
    print("=" * 48)
    host_note = " (immutable)" if report.immutable_host else ""
    box_note = " [running inside container]" if report.inside_container else ""
    print(f"Host OS:           {report.os_name}{host_note}{box_note}")
    print(f"Container runtime: {report.container_runtime or 'none found (needed only for --build)'}")

    if report.skipped_stopped_containers:
        print(f"Ignored stopped:   {', '.join(report.skipped_stopped_containers)} (not woken)")

    if not report.target:
        print(f"Resolve target:    NOT FOUND (checked davincibox, running containers, and {args.root}/bin/resolve)")
        if Path(args.root).exists() and not (Path(args.root) / "bin" / "resolve").is_file():
            print(f"  Note: {args.root} exists on the host but does not contain bin/resolve.")
        return 1

    t = report.target
    print(f"Resolve target:    {t.display_name()}")
    if t.mode == "flatpak":
        print("  Note: Flatpak Resolve detected. See docs/flatpak.md for Flatpak extension packaging.")
        return 0

    print(f"Resolve version:   {t.resolve_version or 'unknown'}")
    print(f"CodecPlugin SDK:   {'present' if t.has_sdk else 'missing'}")
    print(f"Write access:      {'direct (no sudo needed)' if t.writable else 'requires sudo'}")
    print(
        f"Resolve running:   {'YES (PIDs: ' + ', '.join(report.resolve_running_pids) + ')' if report.resolve_running_pids else 'no'}"
    )
    print(f"Cached release:    {report.cached_release or 'none yet'}")

    print("\nInstalled IOPlugins:")
    for plugin in report.plugins:
        if not plugin.bundle_exists:
            status = "not installed"
        elif not plugin.binary_exists:
            status = "BROKEN (bundle exists, .dvcp binary missing)"
        elif not plugin.executable:
            status = "WARNING (missing +x execute bit)"
        elif plugin.checksum_matches is False:
            status = "WARNING (binary differs from .aac-plugin-install.json)"
        elif plugin.checksum_matches is True:
            status = "installed (verified)"
        else:
            status = "installed (untracked / manual copy)"
        print(f"  - {plugin.name}.dvcp.bundle: {status}")

    if report.patcher_warnings:
        print("\nCompatibility warnings:")
        for warn in report.patcher_warnings:
            print(f"  ! {warn}")
        print("  ! Do not stack resolve-linux-aac-full with binary patchers like resolve-aacfix.")

    if report.signature_check_passed is not None:
        sig_label = "PASS" if report.signature_check_passed else "FAIL"
        print(f"\nSignature check (cached check-resolve): {sig_label}")
        if report.signature_check_output:
            for line in report.signature_check_output.splitlines():
                print(f"  {line}")

    if args.logs:
        print("\nRecent ResolveDebug.txt AAC/IOPlugins lines:")
        for line in tail_resolve_logs():
            print(f"  {line}")
        launch_cmd = t.wrap_command(
            ["env", "RESOLVE_AAC_LOG=/tmp/resolve-aac.log", f"{t.root}/bin/resolve"]
        )
        print("\nTo capture detailed bridge logs on launch:")
        print(f"  {format_cmd(launch_cmd)}")

    return 0


def cmd_install(args: argparse.Namespace) -> int:
    sources = load_sources(args.sources_file)
    upstream = sources.get("upstream", {})
    if not isinstance(upstream, dict):
        raise CliError("Invalid sources.json: 'upstream' must be an object.")

    target, probe, _ = detect_target(
        root=args.root,
        container=args.container,
        native_only=args.native,
    )
    if not target:
        raise CliError(
            f"Could not locate DaVinci Resolve Studio (checked davincibox, running Distrobox containers, and {args.root}/bin/resolve)."
        )
    if target.mode == "flatpak":
        raise CliError(
            f"Flatpak {FLATPAK_APP_ID} detected. Direct IOPlugins install does not apply to Flatpak; "
            "see docs/flatpak.md for Flatpak extension packaging."
        )

    print(f"Target: {target.display_name()} (Resolve {target.resolve_version or 'unknown'})")

    if probe and probe.get("patcher_warnings") and not args.force:
        for warn in probe["patcher_warnings"]:
            print(f"WARNING: {warn}", file=sys.stderr)
        raise CliError(
            "Possible binary patcher detected. Restore stock Resolve files before installing, "
            "or pass --force only if you are certain Resolve is unpatched."
        )

    if not args.skip_install and probe and probe.get("running_pids") and not args.dry_run:
        pids = ", ".join(str(p) for p in probe["running_pids"])
        raise CliError(f"DaVinci Resolve is running (PID {pids}). Save and fully quit Resolve first.")

    release_dir: Path
    if args.archive:
        release_dir = import_archive(args.archive, dry_run=args.dry_run)
    elif args.release_dir:
        src_rel = args.release_dir.expanduser().resolve()
        if args.dry_run:
            print(f"[dry-run] Would verify and cache release directory: {src_rel}")
            release_dir = src_rel
        else:
            release_dir = cache_release_dir(
                src_rel,
                label=src_rel.name,
                meta={"source": "local-release-dir", "origin": str(src_rel)},
            )
    elif args.prebuilt:
        gh_repo = args.github_repo or str(upstream.get("github_repo", ""))
        if not gh_repo:
            raise CliError("No GitHub repository configured for --prebuilt.")
        release_dir = fetch_prebuilt_release(gh_repo, tag=args.release_tag, dry_run=args.dry_run)
    else:
        cached = get_cached_release()
        use_cache = (
            cached is not None
            and not args.build
            and not args.rebuild
            and not args.repo
            and not args.ref
            and not args.source_dir
            and not args.decode_only
        )
        if use_cache and cached is not None:
            print(f"Reusing cached release package: {cached}")
            if not args.dry_run:
                verify_release_package(cached)
            release_dir = cached
        else:
            repo_url = args.repo or str(upstream.get("repo_url", ""))
            ref = args.ref or str(upstream.get("ref", "main"))
            release_dir = build_from_source(
                target=target,
                repo_url=repo_url,
                ref=ref,
                source_dir=args.source_dir,
                runtime_pref=args.runtime,
                decode_only=args.decode_only,
                jobs=args.jobs,
                keep_builder_image=args.keep_builder_image,
                dry_run=args.dry_run,
            )

    if args.skip_install:
        print(f"Release ready at: {release_dir}")
        check_cmd = target.wrap_command(
            ["python3", str(release_dir / "install.py"), "check", "--root", target.root]
        )
        install_cmd = target.wrap_command(
            ["python3", str(release_dir / "install.py"), "install", "--root", target.root],
            use_sudo=not target.writable,
        )
        print("Next steps:")
        print(f"  {format_cmd(check_cmd)}")
        print(f"  {format_cmd(install_cmd)}")
        return 0

    print("Running compatibility check against installed Resolve binary...")
    check_res = run_target_installer(target, release_dir, "check", dry_run=args.dry_run)
    if check_res.returncode != 0:
        raise CliError(
            "Compatibility check failed. Resolve was NOT modified. "
            "If Resolve recently updated, check docs/manual-fallback.md or retry with "
            "--repo <updated-fork-url> --ref <branch>."
        )

    print("Installing AAC plugin(s)...")
    inst_res = run_target_installer(target, release_dir, "install", dry_run=args.dry_run)
    if inst_res.returncode != 0:
        raise CliError("Plugin installation failed.")

    if not args.dry_run:
        post = probe_context(target.root, container=target.container)
        if post:
            for item in post.get("plugins", []):
                if item.get("binary_exists") and not item.get("executable"):
                    print(
                        f"WARNING: {item['name']}.dvcp is missing execute permission; run chmod +x.",
                        file=sys.stderr,
                    )
        print("\nDone. Relaunch DaVinci Resolve Studio and test with a fresh AAC MP4 clip.")
        print("After future Resolve updates, run: resolve-aac reapply")
    return 0


def cmd_reapply(args: argparse.Namespace) -> int:
    target, probe, _ = detect_target(
        root=args.root,
        container=args.container,
        native_only=args.native,
    )
    if not target:
        raise CliError(f"Could not locate DaVinci Resolve Studio (checked davincibox and {args.root}).")
    if target.mode == "flatpak":
        raise CliError("Flatpak Resolve uses Flatpak extensions rather than IOPlugins reapply.")

    if probe and probe.get("running_pids") and not args.dry_run:
        pids = ", ".join(str(p) for p in probe["running_pids"])
        raise CliError(f"DaVinci Resolve is running (PID {pids}). Save and fully quit Resolve first.")

    release_dir: Optional[Path]
    if args.archive:
        release_dir = import_archive(args.archive, dry_run=args.dry_run)
    elif args.release_dir:
        src_rel = args.release_dir.expanduser().resolve()
        if not args.dry_run:
            release_dir = cache_release_dir(
                src_rel,
                label=src_rel.name,
                meta={"source": "local-release-dir", "origin": str(src_rel)},
            )
        else:
            release_dir = src_rel
    else:
        release_dir = get_cached_release()

    if not release_dir:
        raise CliError(
            "No cached AAC plugin release found. Run `resolve-aac install` first, "
            "or pass `--release-dir <path>` / `--archive <file.tar.gz>`."
        )

    print(f"Target:  {target.display_name()} (Resolve {target.resolve_version or 'unknown'})")
    print(f"Release: {release_dir}")
    if not args.dry_run:
        verify_release_package(release_dir)

    print("Verifying signatures against current Resolve binary...")
    check_res = run_target_installer(target, release_dir, "check", dry_run=args.dry_run)
    if check_res.returncode != 0:
        raise CliError(
            "The cached plugin signatures do not match this Resolve version. Resolve was NOT modified.\n"
            "Options:\n"
            "  1. Check for an updated upstream fork and run:\n"
            "     resolve-aac install --repo <fork-url> --ref <branch-or-tag>\n"
            "  2. Or follow docs/manual-fallback.md to test manually or uninstall cleanly."
        )

    print("Signatures matched. Reinstalling AAC plugin(s)...")
    inst_res = run_target_installer(target, release_dir, "install", dry_run=args.dry_run)
    if inst_res.returncode != 0:
        raise CliError("Reinstall failed.")

    if not args.dry_run:
        print("Reapplied AAC plugin(s) successfully. Relaunch DaVinci Resolve Studio.")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    target, probe, _ = detect_target(
        root=args.root,
        container=args.container,
        native_only=args.native,
    )
    if not target:
        raise CliError(f"Could not locate DaVinci Resolve Studio (checked davincibox and {args.root}).")
    if target.mode == "flatpak":
        raise CliError("Uninstall Flatpak extensions using `flatpak uninstall`.")

    if probe and probe.get("running_pids") and not args.dry_run:
        pids = ", ".join(str(p) for p in probe["running_pids"])
        raise CliError(f"DaVinci Resolve is running (PID {pids}). Save and fully quit Resolve first.")

    release_dir = args.release_dir.expanduser().resolve() if args.release_dir else get_cached_release()
    if not release_dir or (not args.dry_run and not (release_dir / "install.py").is_file()):
        raise CliError(
            "Could not find cached install.py to run scripted uninstall. "
            "Pass `--release-dir <path-to-aac-plugin-release>`, or remove the bundles manually "
            "from IOPlugins while Resolve is closed (see docs/manual-fallback.md)."
        )

    res = run_target_installer(target, release_dir, "uninstall", dry_run=args.dry_run)
    if res.returncode != 0:
        raise CliError("Uninstall failed.")
    return 0


def render_flatpak_manifest(
    bundle_name: str,
    bundle_dir: Path,
    runtime_version: str = "24.08",
    branch: str = "stable",
) -> Tuple[str, str]:
    """Return (extension_id, yaml_manifest) for a Resolve Studio Flatpak IOPlugin."""
    ext_id = f"{FLATPAK_APP_ID}.ioplugin.{bundle_name}_dvcp_bundle"
    binary_rel = f"Contents/Linux-x86-64/{bundle_name}.dvcp"
    manifest = (
        f"id: {ext_id}\n"
        f"branch: {branch}\n"
        f"runtime: org.freedesktop.Platform\n"
        f"runtime-version: '{runtime_version}'\n"
        f"sdk: org.freedesktop.Sdk\n"
        f"build-extension: true\n"
        f"separate-locales: false\n"
        f"appstream-compose: false\n"
        f"modules:\n"
        f"  - name: {bundle_name}\n"
        f"    buildsystem: simple\n"
        f"    build-commands:\n"
        f"      - install -Dm755 {bundle_name}.dvcp ${{FLATPAK_DEST}}/{binary_rel}\n"
        f"    sources:\n"
        f"      - type: file\n"
        f"        path: {bundle_dir / binary_rel}\n"
    )
    return ext_id, manifest


def rewrite_flatpak_metadata(metadata_path: Path) -> None:
    """Rewrite Flatpak extension metadata from _dvcp_bundle to .dvcp.bundle."""
    original = metadata_path.read_text(encoding="utf-8")
    rewritten = re.sub(r"name=(.+)_dvcp_bundle", r"name=\1.dvcp.bundle", original)
    metadata_path.write_text(rewritten, encoding="utf-8")


def cmd_build_flatpak(args: argparse.Namespace) -> int:
    if args.archive:
        release_dir = import_archive(args.archive, dry_run=args.dry_run)
    elif args.release_dir:
        release_dir = args.release_dir.expanduser().resolve()
    else:
        release_dir = get_cached_release()

    if not release_dir:
        raise CliError(
            "No cached AAC plugin release found. Run `resolve-aac install --skip-install` first, "
            "or pass `--release-dir <path>` / `--archive <file.tar.gz>`."
        )

    if not args.dry_run:
        verify_release_package(release_dir)

    out_dir = args.output.expanduser().resolve()
    repo_dir = args.repo_dir.expanduser().resolve() if args.repo_dir else (out_dir / "repo")

    present_bundles = [
        name for name in BUNDLE_NAMES if (release_dir / f"{name}.dvcp.bundle").is_dir()
    ]
    if not present_bundles:
        if args.dry_run:
            present_bundles = list(BUNDLE_NAMES)
        else:
            raise CliError(f"No .dvcp.bundle directories found in {release_dir}")

    if not args.manifest_only and not args.dry_run:
        for tool in ("flatpak-builder", "flatpak"):
            if not shutil.which(tool):
                raise CliError(
                    f"`{tool}` is required to export Flatpak extensions. "
                    "Install flatpak-builder, or pass --manifest-only to generate YAML manifests only."
                )

    if not args.dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)

    exported_ids: List[str] = []
    for name in present_bundles:
        bundle_dir = release_dir / f"{name}.dvcp.bundle"
        ext_id, manifest_text = render_flatpak_manifest(
            bundle_name=name,
            bundle_dir=bundle_dir,
            runtime_version=args.runtime_version,
            branch=args.branch,
        )
        manifest_path = out_dir / f"{ext_id}.yaml"
        build_dir = out_dir / f".build-{name}"
        exported_ids.append(ext_id)

        if args.dry_run:
            print(f"[dry-run] Would write manifest: {manifest_path}")
            if not args.manifest_only:
                print(
                    "[dry-run] Would run: "
                    + format_cmd(
                        [
                            "flatpak-builder",
                            "--disable-rofiles-fuse",
                            "--force-clean",
                            str(build_dir),
                            str(manifest_path),
                        ]
                    )
                )
                print(f"[dry-run] Would rewrite {build_dir / 'metadata'} (_dvcp_bundle -> .dvcp.bundle)")
                print(
                    "[dry-run] Would run: "
                    + format_cmd(
                        [
                            "flatpak",
                            "build-export",
                            "--arch=x86_64",
                            "--update-appstream",
                            "--exclude=/lib/debug/*",
                            "--include=/lib/debug/app",
                            str(repo_dir),
                            str(build_dir),
                        ]
                    )
                )
            continue

        manifest_path.write_text(manifest_text, encoding="utf-8")
        print(f"Wrote Flatpak manifest: {manifest_path}")
        if args.manifest_only:
            continue

        subprocess.run(
            [
                "flatpak-builder",
                "--disable-rofiles-fuse",
                "--force-clean",
                str(build_dir),
                str(manifest_path),
            ],
            check=True,
        )
        rewrite_flatpak_metadata(build_dir / "metadata")
        subprocess.run(
            [
                "flatpak",
                "build-export",
                "--arch=x86_64",
                "--update-appstream",
                "--exclude=/lib/debug/*",
                "--include=/lib/debug/app",
                str(repo_dir),
                str(build_dir),
            ],
            check=True,
        )

    if args.manifest_only:
        print(f"\nManifests written to: {out_dir}")
    elif not args.dry_run:
        print(f"\nExported Flatpak OSTree repository: {repo_dir}")
        print("Install locally with:")
        print(f"  flatpak remote-add --user --no-gpg-verify resolve-aac-local {repo_dir}")
        for ext_id in exported_ids:
            real_id = ext_id.replace("_dvcp_bundle", ".dvcp.bundle")
            print(f"  flatpak install --user resolve-aac-local {real_id}")
        print("\nNote: Re-run tools/check-resolve against the Flatpak Resolve binary after Resolve updates.")
    return 0


def add_common_target_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--container",
        help="Explicit Distrobox container name (overrides auto-detection).",
    )
    parser.add_argument(
        "--native",
        action="store_true",
        help="Target native host Resolve installation instead of Distrobox.",
    )
    parser.add_argument(
        "--root",
        default=DEFAULT_ROOT,
        help=f"DaVinci Resolve installation root (default: {DEFAULT_ROOT}).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Manage DaVinci Resolve Studio AAC playback and export plugins on Bazzite and Linux.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {APP_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect Resolve, Distrobox, SDK, and plugin health.")
    add_common_target_args(p_doc)
    p_doc.add_argument("--runtime", choices=["podman", "docker"], help="Preferred container engine.")
    p_doc.add_argument(
        "--logs",
        action="store_true",
        help="Show recent AAC/IOPlugins entries from ResolveDebug.txt and the diagnostic launch command.",
    )
    p_doc.set_defaults(func=cmd_doctor)

    p_inst = sub.add_parser("install", help="Build or fetch, verify, and install the AAC plugins.")
    add_common_target_args(p_inst)
    p_inst.add_argument("--sources-file", type=Path, help="Custom sources.json manifest path.")
    p_inst.add_argument("--runtime", choices=["podman", "docker"], help="Container engine for building.")
    p_inst.add_argument("--jobs", type=int, help="Parallel build jobs passed to build.py.")
    p_inst.add_argument("--decode-only", action="store_true", help="Omit the AAC export plugin.")
    p_inst.add_argument("--skip-install", action="store_true", help="Build/fetch and cache only; do not install.")
    p_inst.add_argument("--dry-run", action="store_true", help="Print planned actions without changing anything.")
    p_inst.add_argument("--force", action="store_true", help="Proceed past non-fatal conflict warnings.")
    p_inst.add_argument(
        "--keep-builder-image",
        action="store_true",
        help="Pre-pull and retain the Rocky Linux 8 builder image for faster future rebuilds.",
    )

    acq = p_inst.add_mutually_exclusive_group()
    acq.add_argument("--build", action="store_true", help="Force building from upstream source.")
    acq.add_argument("--rebuild", action="store_true", help="Rebuild from upstream source, ignoring cache.")
    acq.add_argument("--prebuilt", action="store_true", help="Download latest verified GitHub release archive.")
    acq.add_argument("--archive", type=Path, help="Install from a local aac-plugin-release.tar.gz archive.")
    acq.add_argument("--release-dir", type=Path, help="Install from an existing built release directory.")

    p_inst.add_argument("--repo", help="Override upstream git repository URL (for newer community forks).")
    p_inst.add_argument("--ref", help="Override upstream git branch, tag, or commit SHA.")
    p_inst.add_argument("--source-dir", type=Path, help="Build from an existing local clone of resolve-linux-aac-full.")
    p_inst.add_argument("--github-repo", help="Override owner/repo for --prebuilt GitHub Releases.")
    p_inst.add_argument("--release-tag", help="Specific GitHub release tag for --prebuilt.")
    p_inst.set_defaults(func=cmd_install)

    p_re = sub.add_parser("reapply", help="Re-check signatures and reinstall cached plugins after a Resolve update.")
    add_common_target_args(p_re)
    p_re.add_argument("--archive", type=Path, help="Use a local .tar.gz release archive instead of cache.")
    p_re.add_argument("--release-dir", type=Path, help="Use an existing built release directory instead of cache.")
    p_re.add_argument("--dry-run", action="store_true", help="Print planned actions without changing anything.")
    p_re.set_defaults(func=cmd_reapply)

    p_un = sub.add_parser("uninstall", help="Undo the scripted AAC plugin installation.")
    add_common_target_args(p_un)
    p_un.add_argument("--release-dir", type=Path, help="Explicit release directory containing install.py.")
    p_un.add_argument("--dry-run", action="store_true", help="Print planned actions without changing anything.")
    p_un.set_defaults(func=cmd_uninstall)

    p_fp = sub.add_parser(
        "build-flatpak",
        help="Generate Flatpak IOPlugin extension manifests (and optionally export OSTree repo) for com.blackmagic.ResolveStudio.",
    )
    p_fp.add_argument("--archive", type=Path, help="Use a local .tar.gz release archive instead of cache.")
    p_fp.add_argument("--release-dir", type=Path, help="Use an existing built release directory instead of cache.")
    p_fp.add_argument(
        "--output",
        type=Path,
        default=Path("./flatpak-out"),
        help="Output directory for generated Flatpak YAML manifests and build dirs (default: ./flatpak-out).",
    )
    p_fp.add_argument("--repo-dir", type=Path, help="OSTree export repository directory (default: <output>/repo).")
    p_fp.add_argument("--runtime-version", default="24.08", help="org.freedesktop.Platform runtime version (default: 24.08).")
    p_fp.add_argument("--branch", default="stable", help="Flatpak extension branch (default: stable).")
    p_fp.add_argument(
        "--manifest-only",
        action="store_true",
        help="Only generate Flatpak YAML manifests without invoking flatpak-builder.",
    )
    p_fp.add_argument("--dry-run", action="store_true", help="Print planned actions without changing anything.")
    p_fp.set_defaults(func=cmd_build_flatpak)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise CliError("DaVinci Resolve AAC plugins target Linux x86-64 only.")
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CliError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as err:
        print(f"ERROR: Command failed (exit {err.returncode}): {format_cmd(err.cmd)}", file=sys.stderr)
        sys.exit(err.returncode or 1)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)
