---
title: Getting Started
description: Enable native AAC audio playback and MP4 AAC export in DaVinci Resolve Studio on Bazzite and Linux.
---

<div class="hero">
  <span class="hero-badge">Bazzite Linux + Distrobox + Native Linux</span>
  <h1>DaVinci Resolve Studio AAC Support, Made Simple</h1>
  <p class="hero-lead">
    Add native AAC audio timeline playback and MP4 AAC export to DaVinci Resolve Studio 21+ on Linux without transcoding your media or patching Resolve binaries on disk.
  </p>
  <div class="hero-actions">
    <a class="btn btn-primary" href="#quick-start">Quick Start (2 Commands)</a>
    <a class="btn btn-secondary" href="{{ '/docs/manual-fallback.html' | relative_url }}">Manual Fallback Guide</a>
  </div>
</div>

## Before You Start

* **DaVinci Resolve Studio** is required (third-party `IOPlugins` are disabled in the free Linux edition).
* **Bazzite users:** Make sure Resolve Studio is installed via `ujust install-resolve` (`davincibox`), and run the commands below from your **host terminal** (not inside `davincibox`).
* **Close DaVinci Resolve Studio** completely before installing or reapplying plugins.
* **Never stack AAC fixes:** Do not combine this tool with executable patchers such as `resolve-aacfix`.

---

## Quick Start

### 1. Install `resolve-aac` into `~/.local/bin`

This persists across Bazzite OS updates and requires only Python 3.8+ (already included with Bazzite):

```bash
curl -fsSL https://raw.githubusercontent.com/coreydwillis/resolve-aac-linux/main/install-cli.sh | bash
```

### 2. Inspect your system and install the plugins

```bash
resolve-aac doctor
resolve-aac install
```

Want to preview every step before changing anything? Run:

```bash
resolve-aac install --dry-run
```

### 3. Verify in DaVinci Resolve Studio

1. Launch **DaVinci Resolve Studio**.
2. Import a fresh **MP4 file with AAC audio** (not previously imported into that project) and confirm the waveform and audio play.
3. On the **Deliver** page, export a short **MP4** using **AAC 2.0 (FDK-AAC)** and confirm playback.

---

## Choose Your Guide

<div class="card-grid">
  <a class="card" href="{{ '/README.html' | relative_url }}">
    <h3>CLI Reference &amp; Options</h3>
    <p>All <code>resolve-aac</code> subcommands, flags (<code>--prebuilt</code>, <code>--decode-only</code>, <code>--keep-builder-image</code>), and everyday usage.</p>
  </a>
  <a class="card" href="{{ '/docs/manual-fallback.html' | relative_url }}">
    <h3>Resolve Updates &amp; Manual Fallback</h3>
    <p>Fast <code>resolve-aac reapply</code> after updates, overriding upstream forks with <code>--repo</code>/<code>--ref</code>, and copy-paste manual steps.</p>
  </a>
  <a class="card" href="{{ '/docs/troubleshooting.html' | relative_url }}">
    <h3>Troubleshooting &amp; Logs</h3>
    <p>Diagnose missing waveforms or codecs using <code>resolve-aac doctor --logs</code> and <code>RESOLVE_AAC_LOG=/tmp/resolve-aac.log</code>.</p>
  </a>
  <a class="card" href="{{ '/docs/flatpak.html' | relative_url }}">
    <h3>Flatpak Extension Blueprint</h3>
    <p>Packaging ABI-verified Rocky Linux 8 plugin bundles for <code>com.blackmagic.ResolveStudio</code> Flatpak installations.</p>
  </a>
</div>
