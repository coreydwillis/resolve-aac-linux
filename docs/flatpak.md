# Flatpak Extension Packaging (`com.blackmagic.ResolveStudio`)

`resolve-aac build-flatpak` packages the ABI-verified Rocky Linux 8 `.dvcp.bundle` builds as Flatpak IOPlugin extensions for [night199uk/resolve-flatpak](https://github.com/night199uk/resolve-flatpak), following the extension pattern established by [night199uk/resolve-ffmpeg-plugin-flatpak](https://github.com/night199uk/resolve-ffmpeg-plugin-flatpak) (forked from `pobthebuilder/resolve-ffmpeg-plugin-flatpak`).

## Why the Rocky Linux 8 Build Works

Flatpak IOPlugin extensions must stay compatible with the runtime inside `com.blackmagic.ResolveStudio`. The upstream `resolve-linux-aac-full` container build already compiles both bundles inside a digest-pinned Rocky Linux 8 image and validates:

* `GLIBC <= 2.28`
* `GLIBCXX <= 3.4.25`
* Static FDK-AAC linking with no external FFmpeg or FDK shared library dependencies

## Automated Usage (`resolve-aac build-flatpak`)

### Generate YAML manifests only (no `flatpak-builder` required)

```bash
resolve-aac build-flatpak --manifest-only --output ./flatpak-out
```

### Build and export a local Flatpak OSTree repository

Requires `flatpak-builder` and `flatpak`:

```bash
resolve-aac build-flatpak --output ./flatpak-out
```

`resolve-aac` automatically:
1. Generates `com.blackmagic.ResolveStudio.ioplugin.<name>_dvcp_bundle.yaml` for each present bundle.
2. Runs `flatpak-builder --disable-rofiles-fuse --force-clean`.
3. Rewrites `.build-<name>/metadata` so `_dvcp_bundle` becomes `.dvcp.bundle` (working around Flatpak disallowing dots in extension IDs).
4. Exports the extensions into `./flatpak-out/repo` with `flatpak build-export`.

## Manual Equivalent

```bash
flatpak-builder --disable-rofiles-fuse --force-clean .build-dir \
  com.blackmagic.ResolveStudio.ioplugin.aac_decoder_probe_dvcp_bundle.yaml
sed -Ei 's/name=(.+)_dvcp_bundle/name=\1.dvcp.bundle/g' .build-dir/metadata
flatpak build-export --arch=x86_64 --update-appstream \
  '--exclude=/lib/debug/*' --include=/lib/debug/app .repo .build-dir
```

## Important Caveat for Flatpak Resolve Updates

Whenever the `com.blackmagic.ResolveStudio` Flatpak updates to a newer Resolve Studio version, run `tools/check-resolve` against the installed Flatpak's Resolve executable to verify decoder bridge signatures still match before assuming AAC playback remains active.
