# Troubleshooting

Start by running the built-in doctor with log inspection:

```bash
resolve-aac doctor --logs
```

## 1. AAC Clips Import Without Waveforms or Audio

1. **Test a fresh clip first:** Clips imported before the plugin was installed can keep a cached silent waveform inside the project. Import a new AAC MP4 clip to verify.
2. **Capture the AAC bridge diagnostic log:**
   Upstream's `RESOLVE_AAC_LOG` environment variable expects a **writable file path** (not `1`). Launch Resolve from a terminal with a log path:

   ```bash
   # Bazzite / davincibox:
   distrobox enter davincibox -- env RESOLVE_AAC_LOG=/tmp/resolve-aac.log /opt/resolve/bin/resolve

   # Native Linux:
   RESOLVE_AAC_LOG=/tmp/resolve-aac.log /opt/resolve/bin/resolve
   ```

   Then inspect `/tmp/resolve-aac.log`:
   * `AAC bridge active`: The decoder bridge initialized normally.
   * `AAC bridge inactive`: Your Resolve version has different binary signatures, so the hook safely disabled itself. Check [manual-fallback.md](manual-fallback.md) for updated upstream forks.

3. **Check execute permissions on the `.dvcp` binaries:**

   ```bash
   # Bazzite / davincibox:
   distrobox enter davincibox -- chmod +x \
     /opt/resolve/IOPlugins/aac_decoder_probe.dvcp.bundle/Contents/Linux-x86-64/aac_decoder_probe.dvcp \
     /opt/resolve/IOPlugins/aac_fdk_plugin.dvcp.bundle/Contents/Linux-x86-64/aac_fdk_plugin.dvcp
   ```

## 2. `AAC 2.0 (FDK-AAC)` Missing on the Deliver Page

Close DaVinci Resolve Studio and inspect Resolve's own log:

```bash
grep -i "aac_fdk\|aac_decoder\|IOPlugins" ~/.local/share/DaVinciResolve/logs/ResolveDebug.txt | tail -n 30
```

If you see `Plugin library failed to load`, check shared library resolution inside the target environment:

```bash
distrobox enter davincibox -- ldd \
  /opt/resolve/IOPlugins/aac_fdk_plugin.dvcp.bundle/Contents/Linux-x86-64/aac_fdk_plugin.dvcp
```

Ensure you are running **DaVinci Resolve Studio** (the free Linux build ignores third-party `IOPlugins`).

## 3. `A working Podman or Docker Linux engine is required`

This happens if `build.py` or `resolve-aac install --build` is executed inside `davincibox` instead of on the host. Exit the container and run `resolve-aac install` from your Bazzite host terminal.

## 4. `Resolve executable not found` on Bazzite

Bazzite systems often have an `/opt/resolve` directory on the host containing logs or licenses, while the real `bin/resolve` and `Developer/CodecPlugin` SDK live inside `davincibox`. Run `resolve-aac doctor` to confirm `davincibox` is detected, or pass `--container davincibox` explicitly.

## 5. Previously Used `resolve-aacfix` or Another Binary Patcher

Do not stack executable patchers with `resolve-linux-aac-full`. Reinstall stock DaVinci Resolve Studio (or restore your stock `/opt/resolve/bin/resolve` backup) before running `resolve-aac install`.
