# resolve-aac-linux

> **Documentation Website:** [coreydwillis.github.io/resolve-aac-linux](https://coreydwillis.github.io/resolve-aac-linux/)

A zero-dependency CLI for installing, verifying, and maintaining AAC audio import/playback and MP4 AAC export in **DaVinci Resolve Studio 21+** on Linux, with first-class support for **Bazzite Linux** (`davincibox` / Distrobox) and traditional distros.

Powered by the upstream [hexitnz/resolve-linux-aac-full](https://github.com/hexitnz/resolve-linux-aac-full) in-memory decoder bridge and FDK-AAC encoder plugins. Your DaVinci Resolve executable, bundled libraries, and media files are never modified on disk.

> **Requirement:** DaVinci Resolve **Studio** on Linux x86-64. Blackmagic Design disables third-party `IOPlugins` in the free Linux edition.

## Why Use This Wrapper?

* **Built for Bazzite and immutable Linux:** Automatically detects `davincibox` (without waking stopped unrelated Distrobox containers), avoids the empty host `/opt/resolve` trap, extracts only the 6 required SDK files to a temporary directory, builds on the host with Podman or Docker, installs inside the container, and cleans up automatically.
* **Fast recovery after Resolve updates:** Caches your verified release package under `~/.local/share/resolve-aac/`. After minor Resolve Studio updates where signatures still match, `resolve-aac reapply` verifies and restores AAC support in seconds.
* **No lock-in when Resolve breaks signatures:** Override the upstream repository or commit directly with `--repo` / `--ref`, install any verified `.tar.gz` archive with `--archive`, or follow the standalone [Manual Fallback Guide](docs/manual-fallback.md).
* **Zero host dependencies:** Single Python 3.8+ standard-library script. No `jq`, no `pip`, and no host C++ compiler packages required.

## Quick Start (Bazzite and Linux)

### Option 1: Install `resolve-aac` into `~/.local/bin` (persists across Bazzite updates)

```bash
curl -fsSL https://raw.githubusercontent.com/coreydwillis/resolve-aac-linux/main/install-cli.sh | bash
```

Or clone the repository if you prefer inspecting before installing:

```bash
git clone https://github.com/coreydwillis/resolve-aac-linux.git
cd resolve-aac-linux
./install-cli.sh
```

### Option 2: Check Your Environment and Install

Fully quit DaVinci Resolve Studio, then run from your **host** terminal (not inside `davincibox`):

```bash
resolve-aac doctor
resolve-aac install
```

Preview every command first without changing anything:

```bash
resolve-aac install --dry-run
```

## Everyday Commands

```bash
# Inspect OS, davincibox/native target, SDK availability, and installed plugins
resolve-aac doctor

# Show recent ResolveDebug.txt AAC/IOPlugins lines and the bridge debug command
resolve-aac doctor --logs

# Build (or reuse cache), verify signatures, and install both decoder and encoder
resolve-aac install

# Build from source while keeping the Rocky Linux 8 builder image cached for faster rebuilds
resolve-aac install --build --keep-builder-image

# Install only the AAC decoder (omit the FDK-AAC export plugin)
resolve-aac install --build --decode-only

# Install from an existing local release archive or directory (no Podman build needed)
resolve-aac install --archive ~/Downloads/aac-plugin-release.tar.gz
resolve-aac install --release-dir ~/aac-plugin-release

# Download the latest checksum-verified GitHub release archive (when upstream publishes one)
resolve-aac install --prebuilt

# Fast reinstall after a DaVinci Resolve Studio update
resolve-aac reapply

# Cleanly undo the scripted plugin installation
resolve-aac uninstall

# Generate Flatpak IOPlugin extension manifests or export an OSTree repo (optional)
resolve-aac build-flatpak --manifest-only --output ./flatpak-out
```

## Handling DaVinci Resolve Studio Updates

1. **Minor Resolve updates (signatures unchanged):**
   Close Resolve and run:
   ```bash
   resolve-aac reapply
   ```
   `reapply` runs `check-resolve` against the new Resolve binary before touching `IOPlugins`. If signatures still match, both plugins are restored in seconds.

2. **Major Resolve updates (signatures changed, upstream fork fixed before this repo updates `sources.json`):**
   Point `resolve-aac` directly at the updated fork or branch without waiting:
   ```bash
   resolve-aac install --repo https://github.com/<user>/resolve-linux-aac-full --ref <branch-or-tag>
   ```
   Or install a verified release tarball directly:
   ```bash
   resolve-aac install --archive ~/Downloads/aac-plugin-release.tar.gz
   ```

3. **No signature update available yet (or manual steps preferred):**
   See [docs/manual-fallback.md](docs/manual-fallback.md) for the complete copy-paste build/install sequence, safe uninstall steps, and upstream links to watch.

## Important Safety Rules

* **Never stack AAC fixes:** Do not combine `resolve-linux-aac-full` with executable patchers such as `resolve-aacfix`. Restore stock Resolve binaries before installing.
* **Test with a fresh clip:** After installing, import an AAC MP4 clip that was not previously imported into your project (earlier clips may retain a cached silent waveform).
* **Troubleshooting:** See [docs/troubleshooting.md](docs/troubleshooting.md).
* **Flatpak note:** See [docs/flatpak.md](docs/flatpak.md) for the planned `com.blackmagic.ResolveStudio` extension workflow.

## Credits and Licensing

* This manager CLI and documentation are licensed under the **MIT License** (see [LICENSE](LICENSE)).
* Upstream plugin source, FDK-AAC attribution, and codec notices are documented in [NOTICE.md](NOTICE.md).
