#!/usr/bin/env python3
"""Unit tests for resolve_aac.py."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import resolve_aac  # noqa: E402


SAMPLE_DISTROBOX_LIST = """ID           | NAME                 | STATUS             | IMAGE
75299a1400e7 | RPM                  | Exited (143) 10 months ago | docker.io/debian/eol:wheezy
a41fd85ff72c | davincibox           | Up 38 minutes      | ghcr.io/zelikos/davincibox-opencl:latest
f0b710f3e1a2 | java8-box            | Up 2 hours         | docker.io/library/ubuntu:22.04
"""


def make_valid_release(base: Path, name: str = "aac-plugin-release") -> Path:
    rel_dir = base / name
    dec = rel_dir / "aac_decoder_probe.dvcp.bundle/Contents/Linux-x86-64/aac_decoder_probe.dvcp"
    enc = rel_dir / "aac_fdk_plugin.dvcp.bundle/Contents/Linux-x86-64/aac_fdk_plugin.dvcp"
    checker = rel_dir / "tools/check-resolve"
    installer = rel_dir / "install.py"
    for p, content in [
        (dec, b"decoder-elf"),
        (enc, b"encoder-elf"),
        (checker, b"#!/bin/sh\nexit 0\n"),
        (installer, b"#!/usr/bin/env python3\nprint('ok')\n"),
    ]:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)

    entries = []
    for p in sorted(rel_dir.rglob("*")):
        if p.is_file():
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            entries.append(f"{digest}  {p.relative_to(rel_dir)}")
    (rel_dir / "SHA256SUMS").write_text("\n".join(entries) + "\n", encoding="utf-8")
    return rel_dir


class ResolveAacTests(unittest.TestCase):
    def test_parse_distrobox_list(self):
        boxes = resolve_aac.parse_distrobox_list(SAMPLE_DISTROBOX_LIST)
        self.assertEqual([b.name for b in boxes], ["RPM", "davincibox", "java8-box"])
        self.assertFalse(boxes[0].running)
        self.assertFalse(boxes[0].is_davincibox)
        self.assertTrue(boxes[1].running)
        self.assertTrue(boxes[1].is_davincibox)
        self.assertTrue(boxes[2].running)
        self.assertFalse(boxes[2].is_davincibox)

    def test_parse_resolve_version(self):
        self.assertEqual(
            resolve_aac.parse_resolve_version("<title>DaVinci Resolve 21.2.2</title>"),
            "21.2.2",
        )
        self.assertEqual(
            resolve_aac.parse_resolve_version("DaVinci Resolve Studio 21.2.6 Build 6"),
            "21.2.6",
        )
        self.assertIsNone(resolve_aac.parse_resolve_version("unrelated text"))

    def test_detect_target_never_wakes_stopped_unrelated_containers(self):
        boxes = resolve_aac.parse_distrobox_list(SAMPLE_DISTROBOX_LIST)
        probed_containers = []

        def fake_probe(root, container=None):
            probed_containers.append(container)
            if container == "davincibox":
                return {
                    "has_resolve": True,
                    "has_sdk": True,
                    "writable": True,
                    "version_text": "DaVinci Resolve 21.2.2",
                }
            return {"has_resolve": False}

        with patch.object(resolve_aac, "is_inside_container", return_value=False), \
             patch.object(resolve_aac, "list_distrobox_containers", return_value=boxes), \
             patch.object(resolve_aac, "probe_context", side_effect=fake_probe):
            target, _, skipped = resolve_aac.detect_target()

        self.assertIsNotNone(target)
        self.assertEqual(target.mode, "distrobox")
        self.assertEqual(target.container, "davincibox")
        self.assertEqual(target.resolve_version, "21.2.2")
        self.assertEqual(probed_containers, ["davincibox"])
        self.assertEqual(skipped, ["RPM"])

    def test_detect_target_ignores_empty_host_opt_resolve_trap(self):
        with patch.object(resolve_aac, "is_inside_container", return_value=False), \
             patch.object(resolve_aac, "list_distrobox_containers", return_value=[]), \
             patch.object(resolve_aac, "probe_context", return_value={"has_resolve": False}), \
             patch.object(resolve_aac, "detect_flatpak_resolve", return_value=False):
            target, _, _ = resolve_aac.detect_target()
        self.assertIsNone(target)

    def test_wrap_command_sudo_behavior(self):
        t_box = resolve_aac.Target(mode="distrobox", container="davincibox", writable=True)
        self.assertEqual(
            t_box.wrap_command(["python3", "install.py", "install"], use_sudo=False),
            ["distrobox", "enter", "davincibox", "--", "python3", "install.py", "install"],
        )
        self.assertEqual(
            t_box.wrap_command(["python3", "install.py", "install"], use_sudo=True),
            ["distrobox", "enter", "davincibox", "--", "sudo", "python3", "install.py", "install"],
        )
        t_native = resolve_aac.Target(mode="native", writable=False)
        self.assertEqual(
            t_native.wrap_command(["python3", "install.py", "install"], use_sudo=True),
            ["sudo", "python3", "install.py", "install"],
        )

    def test_verify_release_package_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            rel_dir = make_valid_release(Path(td))
            resolve_aac.verify_release_package(rel_dir)

            dec = rel_dir / "aac_decoder_probe.dvcp.bundle/Contents/Linux-x86-64/aac_decoder_probe.dvcp"
            dec.write_bytes(b"tampered")
            with self.assertRaisesRegex(resolve_aac.CliError, "Checksum mismatch"):
                resolve_aac.verify_release_package(rel_dir)

    def test_safe_extract_tarball_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            bad_tar = base / "bad.tar.gz"
            with tarfile.open(str(bad_tar), "w:gz") as tar:
                info = tarfile.TarInfo(name="../escape.txt")
                data = b"nope"
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            with self.assertRaisesRegex(resolve_aac.CliError, "unsafe archive member"):
                resolve_aac.safe_extract_tarball(bad_tar, base / "out")

    def test_import_archive_and_cache(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            rel_dir = make_valid_release(base)
            archive = base / "aac-plugin-release.tar.gz"
            with tarfile.open(str(archive), "w:gz") as tar:
                tar.add(str(rel_dir), arcname=rel_dir.name)
            digest = resolve_aac.sha256_file(archive)
            archive.with_name(archive.name + ".sha256").write_text(
                f"{digest}  {archive.name}\n", encoding="utf-8"
            )

            xdg = base / "xdg"
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg)}):
                cached = resolve_aac.import_archive(archive, dry_run=False)
                self.assertTrue(cached.is_dir())
                self.assertEqual(resolve_aac.get_cached_release(), cached)
                dec = cached / "aac_decoder_probe.dvcp.bundle/Contents/Linux-x86-64/aac_decoder_probe.dvcp"
                self.assertTrue(os.access(str(dec), os.X_OK))

    def test_install_refuses_patcher_conflict(self):
        target = resolve_aac.Target(mode="distrobox", container="davincibox", has_sdk=True, writable=True)
        probe = {"has_resolve": True, "patcher_warnings": ["Found possible binary-patcher backup"], "running_pids": []}
        parser = resolve_aac.build_parser()
        args = parser.parse_args(["install", "--dry-run"])
        with patch.object(resolve_aac, "detect_target", return_value=(target, probe, [])):
            with self.assertRaisesRegex(resolve_aac.CliError, "binary patcher"):
                resolve_aac.cmd_install(args)

    def test_reapply_stops_when_signature_check_fails(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            rel_dir = make_valid_release(base)
            target = resolve_aac.Target(mode="distrobox", container="davincibox", has_sdk=True, writable=True)
            probe = {"has_resolve": True, "running_pids": []}
            calls = []

            def fake_installer(t, rdir, action, dry_run):
                calls.append(action)
                return subprocess.CompletedProcess([], 1 if action == "check" else 0)

            parser = resolve_aac.build_parser()
            args = parser.parse_args(["reapply"])
            with patch.object(resolve_aac, "detect_target", return_value=(target, probe, [])), \
                 patch.object(resolve_aac, "get_cached_release", return_value=rel_dir), \
                 patch.object(resolve_aac, "run_target_installer", side_effect=fake_installer):
                with self.assertRaisesRegex(resolve_aac.CliError, "signatures do not match"):
                    resolve_aac.cmd_reapply(args)

            self.assertEqual(calls, ["check"])

    def test_flatpak_manifest_and_metadata_rewrite(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            rel_dir = make_valid_release(base)
            out_dir = base / "fp-out"
            parser = resolve_aac.build_parser()
            args = parser.parse_args(
                [
                    "build-flatpak",
                    "--release-dir",
                    str(rel_dir),
                    "--output",
                    str(out_dir),
                    "--manifest-only",
                ]
            )
            self.assertEqual(resolve_aac.cmd_build_flatpak(args), 0)

            dec_yaml = out_dir / "com.blackmagic.ResolveStudio.ioplugin.aac_decoder_probe_dvcp_bundle.yaml"
            enc_yaml = out_dir / "com.blackmagic.ResolveStudio.ioplugin.aac_fdk_plugin_dvcp_bundle.yaml"
            self.assertTrue(dec_yaml.is_file())
            self.assertTrue(enc_yaml.is_file())
            self.assertIn("build-extension: true", dec_yaml.read_text(encoding="utf-8"))

            meta = base / "metadata"
            meta.write_text(
                "[Runtime]\nname=com.blackmagic.ResolveStudio.ioplugin.aac_decoder_probe_dvcp_bundle\n",
                encoding="utf-8",
            )
            resolve_aac.rewrite_flatpak_metadata(meta)
            self.assertIn(
                "name=com.blackmagic.ResolveStudio.ioplugin.aac_decoder_probe.dvcp.bundle",
                meta.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
