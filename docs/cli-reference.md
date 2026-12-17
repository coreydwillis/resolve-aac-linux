# CLI Reference

`resolve-aac` is a single-file Python 3.8+ standard-library CLI for installing, verifying, and maintaining AAC playback and MP4 export plugins in **DaVinci Resolve Studio 21+** on Linux.

## Subcommands

### `resolve-aac doctor`

Read-only check of your environment and installed plugins:

```bash
resolve-aac doctor
resolve-aac doctor --logs
```

Reports:
* Host OS (immutable Bazzite/uBlue vs traditional distro) and container runtime (`podman` / `docker`)
* Detected DaVinci Resolve target (`davincibox`, running Distrobox container, native `/opt/resolve`, or Flatpak) without waking stopped containers
* Resolve Studio version, CodecPlugin SDK availability, `/opt/resolve` write access, and running Resolve PIDs
* Installed `.dvcp.bundle` status, execute permissions, and SHA-256 verification against `.aac-plugin-install.json`
* `check-resolve` signature status when a cached release exists
* With `--logs`: recent `ResolveDebug.txt` AAC/IOPlugins lines and the exact `RESOLVE_AAC_LOG=/tmp/resolve-aac.log` launch command

### `resolve-aac install`

Builds (or fetches), checks signatures, and installs the AAC plugins:

```bash
# Default: reuse verified local cache, or build from upstream source via Podman/Docker
resolve-aac install

# Preview planned actions without changing anything
resolve-aac install --dry-run

# Force a fresh container build and keep the Rocky Linux 8 builder image for faster rebuilds
resolve-aac install --build --keep-builder-image

# Build only the AAC decoder (omit the FDK-AAC export plugin)
resolve-aac install --build --decode-only

# Install from an existing local release archive or directory (skips building)
resolve-aac install --archive ~/Downloads/aac-plugin-release.tar.gz
resolve-aac install --release-dir ~/aac-plugin-release

# Download the latest checksum-verified GitHub release archive (when upstream publishes one)
resolve-aac install --prebuilt

# Build and cache only, without installing into Resolve yet
resolve-aac install --skip-install

# Override upstream repo or branch/tag/commit (useful after a Resolve update)
resolve-aac install --repo https://github.com/<owner>/resolve-linux-aac-full --ref <branch-or-tag>
```

### `resolve-aac reapply`

Re-checks signatures against the current Resolve binary and reinstalls from your local cache (`~/.local/share/resolve-aac/`). Use this after minor DaVinci Resolve Studio updates:

```bash
resolve-aac reapply
resolve-aac reapply --dry-run
```

If signatures no longer match, `reapply` exits without modifying Resolve and prints override/fallback options.

### `resolve-aac uninstall`

Cleanly undoes the scripted plugin installation using the cached `install.py`:

```bash
resolve-aac uninstall
resolve-aac uninstall --release-dir ~/aac-plugin-release
```

### `resolve-aac build-flatpak`

Generates `flatpak-builder` manifests (and optionally exports an OSTree repo with the `_dvcp_bundle` to `.dvcp.bundle` metadata rewrite) for `com.blackmagic.ResolveStudio`:

```bash
resolve-aac build-flatpak --manifest-only --output ./flatpak-out
resolve-aac build-flatpak --output ./flatpak-out
```

## Common Target Flags

Available on `doctor`, `install`, `reapply`, and `uninstall`:

| Flag | Description |
| :--- | :--- |
| `--container <name>` | Target a specific Distrobox container instead of auto-detecting `davincibox`. |
| `--native` | Target a native host installation instead of Distrobox. |
| `--root <path>` | Override the DaVinci Resolve install root (default: `/opt/resolve`). |
| `--runtime podman\|docker` | Choose the container engine used for source builds. |
| `--dry-run` | Print planned steps and commands without modifying files. |
