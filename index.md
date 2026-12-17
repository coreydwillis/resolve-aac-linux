---
title: Getting Started
description: Add AAC audio playback and MP4 AAC export to DaVinci Resolve Studio on Bazzite and Linux.
---

<div class="hero">
  <div class="hero-header">
    <img class="hero-icon" src="{{ '/assets/img/icon.svg' | relative_url }}" alt="Resolve AAC for Linux icon">
    <div>
      <span class="hero-badge">Linux x86-64 / Bazzite / Distrobox</span>
      <h1>AAC Support for DaVinci Resolve Studio on Linux</h1>
    </div>
  </div>
  <p class="hero-lead">
    Install and maintain AAC timeline playback and MP4 AAC export in DaVinci Resolve Studio 21+ without transcoding footage or patching the Resolve binary on disk.
  </p>
  <div class="hero-actions">
    <a class="btn btn-primary" href="#quick-start">Quick Start</a>
    <a class="btn btn-secondary" href="{{ '/docs/manual-fallback.html' | relative_url }}">Manual Instructions</a>
  </div>
</div>

## Requirements

* **DaVinci Resolve Studio** on Linux x86-64. The free Linux edition disables third-party `IOPlugins`.
* **Bazzite users:** Install Resolve Studio via `ujust install-resolve` (`davincibox`), and run `resolve-aac` from the **host terminal** (not inside `davincibox`).
* **Close DaVinci Resolve Studio** before installing, reapplying, or removing plugins.
* **Do not combine AAC fixes:** Do not install this alongside executable patchers such as `resolve-aacfix`.

## Quick Start

### 1. Install `resolve-aac`

Installs into `~/.local/bin/resolve-aac` (persists across Bazzite OS updates; requires Python 3.8+):

```bash
curl -fsSL https://raw.githubusercontent.com/coreydwillis/resolve-aac-linux/main/install-cli.sh | bash
```

### 2. Check your environment and install

```bash
resolve-aac doctor
resolve-aac install
```

To preview the planned commands without making changes:

```bash
resolve-aac install --dry-run
```

### 3. Verify in DaVinci Resolve Studio

1. Launch **DaVinci Resolve Studio**.
2. Import an **MP4 clip with AAC audio** that has not been imported into that project before, and confirm the waveform and playback audio work.
3. On the **Deliver** page, export a short **MP4** with **AAC 2.0 (FDK-AAC)** and confirm the output plays with audio.

## Documentation

<div class="card-grid">
  <a class="card" href="{{ '/docs/cli-reference.html' | relative_url }}">
    <h3>CLI Reference</h3>
    <p>Subcommands, flags (<code>--prebuilt</code>, <code>--decode-only</code>, <code>--keep-builder-image</code>), and update workflows.</p>
  </a>
  <a class="card" href="{{ '/docs/manual-fallback.html' | relative_url }}">
    <h3>Updates &amp; Manual Fallback</h3>
    <p>Run <code>resolve-aac reapply</code> after updates, override upstream forks with <code>--repo</code>/<code>--ref</code>, or build manually.</p>
  </a>
  <a class="card" href="{{ '/docs/troubleshooting.html' | relative_url }}">
    <h3>Troubleshooting</h3>
    <p>Check loaded plugins with <code>resolve-aac doctor --logs</code> and capture bridge logs via <code>RESOLVE_AAC_LOG=/tmp/resolve-aac.log</code>.</p>
  </a>
  <a class="card" href="{{ '/docs/flatpak.html' | relative_url }}">
    <h3>Flatpak Extensions</h3>
    <p>Generate manifests and export OSTree extensions for <code>com.blackmagic.ResolveStudio</code> Flatpak builds.</p>
  </a>
</div>
