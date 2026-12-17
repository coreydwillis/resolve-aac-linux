# Changelog

## v0.1.0 - 2026-12-17

### Added
* Zero-dependency Python 3.8+ CLI (`resolve-aac`) with `doctor`, `install`, `reapply`, `uninstall`, and `build-flatpak` subcommands.
* First-class Bazzite Linux (`davincibox`) auto-detection that ignores stopped unrelated Distrobox containers and avoids the empty host `/opt/resolve` directory trap.
* Local release caching under `~/.local/share/resolve-aac/releases/` for 2-second post-Resolve-update recovery via `resolve-aac reapply`.
* Upstream override flags (`--repo`, `--ref`, `--archive`, `--prebuilt`, `--source-dir`, `--keep-builder-image`) so users are never blocked waiting on `sources.json` updates.
* Standalone installer (`install-cli.sh`) targeting `~/.local/bin/resolve-aac` so the CLI persists across Bazzite OS rebases.
* GitHub Pages documentation website (`index.md`, `_layouts/default.html`, light/dark theme, code copy buttons, and `.github/workflows/pages.yml`).
* Manual fallback, troubleshooting, and Flatpak extension documentation (`docs/`).
* Automated unit tests and GitHub Actions CI + Release workflows.
