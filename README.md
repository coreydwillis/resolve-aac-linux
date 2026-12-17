# resolve-aac-linux

> **Docs Website:** [coreydwillis.github.io/resolve-aac-linux](https://coreydwillis.github.io/resolve-aac-linux/)

CLI tool for installing, checking, and maintaining AAC audio playback and MP4 AAC export plugins in **DaVinci Resolve Studio 21+** on Linux. Supports **Bazzite Linux** (`davincibox` / Distrobox), other immutable distros, and native Linux installs.

Wraps [hexitnz/resolve-linux-aac-full](https://github.com/hexitnz/resolve-linux-aac-full) (in-memory decoder bridge and FDK-AAC encoder). DaVinci Resolve's executable, bundled libraries, and media files are never modified on disk.

> **Requirement:** DaVinci Resolve **Studio** on Linux x86-64. Blackmagic Design disables third-party `IOPlugins` in the free Linux edition.

## What It Does

* Detects `davincibox` and running Distrobox containers without waking stopped boxes, and checks `/opt/resolve/bin/resolve` so empty host `/opt/resolve` directories are ignored.
* Copies only the 6 required CodecPlugin SDK files out of `davincibox` to a temporary directory, runs the upstream Rocky Linux 8 Podman/Docker build on the host, verifies `SHA256SUMS`, installs inside the container, and deletes the temporary SDK copy on exit.
* Caches the built release under `~/.local/share/resolve-aac/` so minor Resolve updates can be restored in a few seconds with `resolve-aac reapply`.
* Accepts `--repo` / `--ref` or `--archive` overrides so you can switch to a newer community fork immediately if a Resolve update changes binary signatures.
* Uses only the Python 3.8+ standard library (no `jq`, `pip`, or host C++ toolchain required).

## Quick Start

### 1. Install `resolve-aac` into `~/.local/bin`

```bash
curl -fsSL https://raw.githubusercontent.com/coreydwillis/resolve-aac-linux/main/install-cli.sh | bash
```

Or install from a local clone:

```bash
git clone https://github.com/coreydwillis/resolve-aac-linux.git
cd resolve-aac-linux
./install-cli.sh
```

### 2. Inspect your system and install the plugins

Close DaVinci Resolve Studio completely, then run from your **host** terminal (not inside `davincibox`):

```bash
resolve-aac doctor
resolve-aac install
```

To preview planned commands without making changes:

```bash
resolve-aac install --dry-run
```

## Commands

```bash
# Check OS, davincibox/native target, SDK files, and installed plugins
resolve-aac doctor

# Include recent ResolveDebug.txt AAC/IOPlugins lines and the debug launch command
resolve-aac doctor --logs

# Build (or reuse cache), verify signatures, and install both plugins
resolve-aac install

# Build from source and keep the Rocky Linux 8 builder image for faster rebuilds
resolve-aac install --build --keep-builder-image

# Build and install only the AAC decoder (omit the encoder plugin)
resolve-aac install --build --decode-only

# Install from an existing local release archive or directory (skips container build)
resolve-aac install --archive ~/Downloads/aac-plugin-release.tar.gz
resolve-aac install --release-dir ~/aac-plugin-release

# Download the latest checksum-verified GitHub release archive (when upstream publishes one)
resolve-aac install --prebuilt

# Re-check signatures and reinstall cached plugins after a Resolve Studio update
resolve-aac reapply

# Undo the scripted plugin installation
resolve-aac uninstall

# Generate Flatpak IOPlugin extension manifests or export an OSTree repo
resolve-aac build-flatpak --manifest-only --output ./flatpak-out
```

## Handling DaVinci Resolve Studio Updates

1. **Minor updates (binary signatures unchanged):**
   Close Resolve and run:
   ```bash
   resolve-aac reapply
   ```
   `reapply` runs `check-resolve` against the updated Resolve binary before touching `IOPlugins`. If signatures still match, both plugins are restored from cache.

2. **Major updates (signatures changed before `sources.json` is updated):**
   Build directly from an updated upstream fork or install a downloaded release tarball:
   ```bash
   resolve-aac install --repo https://github.com/<user>/resolve-linux-aac-full --ref <branch-or-tag>
   resolve-aac install --archive ~/Downloads/aac-plugin-release.tar.gz
   ```

3. **No signature fix available yet (or manual steps preferred):**
   See [docs/manual-fallback.md](docs/manual-fallback.md) for manual build/install commands, clean uninstall steps, and upstream repositories to check.

## Safety Notes

* **Do not stack AAC fixes:** Never combine `resolve-linux-aac-full` with executable patchers such as `resolve-aacfix`. Restore stock Resolve files before installing.
* **Test with a fresh clip:** Previously imported clips can keep a cached silent waveform in the project. Test with an AAC MP4 clip that has not been imported yet.
* **Troubleshooting:** See [docs/troubleshooting.md](docs/troubleshooting.md).
* **Flatpak extensions:** See [docs/flatpak.md](docs/flatpak.md).

## Licensing and Credits

* CLI wrapper and documentation: **MIT License** ([LICENSE](LICENSE)).
* Upstream plugin source (`GPL-2.0-only`), FDK-AAC license, and codec notices: [NOTICE.md](NOTICE.md).
