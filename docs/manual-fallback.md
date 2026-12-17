# Manual Fallback and Resolve Update Guide

Use this guide if:
* DaVinci Resolve Studio pushed an update that changed binary signatures before `sources.json` in `resolve-aac-linux` was updated, or
* You want to run the exact build, check, install, and uninstall steps manually without using the `resolve-aac` CLI.

> **Important:** Never stack `resolve-linux-aac-full` with executable-patching fixes such as `josephg/resolve-aacfix`. Always install onto a stock DaVinci Resolve Studio binary.

---

## 1. Fast Override When a Newer Upstream Fork Exists

If a newer commit or community fork already added signatures for your Resolve version, you do not need to wait for `sources.json` to be updated:

```bash
# Build directly from a newer fork or branch
resolve-aac install --repo https://github.com/<owner>/resolve-linux-aac-full --ref <branch-or-tag>

# Or install a downloaded release archive directly
resolve-aac install --archive ~/Downloads/aac-plugin-release.tar.gz
```

Upstream repositories to check for updated signatures:
* [hexitnz/resolve-linux-aac-full](https://github.com/hexitnz/resolve-linux-aac-full)
* [GloriousEggroll/dvcp-aac](https://github.com/GloriousEggroll/dvcp-aac)

---

## 2. Full Manual Build and Install (Bazzite / `davincibox`)

Run all commands below from your **Bazzite host terminal** (Podman runs on the host, not inside `davincibox`).

### Step A: Clone the upstream plugin source

```bash
git clone https://github.com/hexitnz/resolve-linux-aac-full.git "$HOME/resolve-linux-aac-full"
cd "$HOME/resolve-linux-aac-full"
```

### Step B: Copy the Resolve CodecPlugin SDK out of `davincibox`

```bash
mkdir -p "$HOME/.cache/resolve-sdk"
distrobox enter davincibox -- cp -r /opt/resolve/Developer/CodecPlugin "$HOME/.cache/resolve-sdk/"
```

### Step C: Build inside the disposable Rocky Linux 8 container

```bash
python3 build.py \
  --runtime podman \
  --sdk "$HOME/.cache/resolve-sdk/CodecPlugin/Examples/x264_encoder_plugin" \
  --output "$HOME/aac-plugin-release"
```

Wait for:

```text
PASS: Linux ABI <= GLIBC 2.28 / GLIBCXX 3.4.25; no external codec dependency
==> Portable package built and verified
```

### Step D: Check compatibility and install inside `davincibox`

Fully quit DaVinci Resolve Studio first. Note that `install.py` lives inside the built `$HOME/aac-plugin-release` directory, not the cloned repo root.

```bash
cd "$HOME/aac-plugin-release"
distrobox enter davincibox -- python3 install.py check --root /opt/resolve
distrobox enter davincibox -- python3 install.py install --root /opt/resolve
```

If `install.py install` reports a permission error on `/opt/resolve`, prefix `python3` with `sudo`:

```bash
distrobox enter davincibox -- sudo python3 install.py install --root /opt/resolve
```

### Step E: Clean up the temporary SDK copy

```bash
rm -rf "$HOME/.cache/resolve-sdk"
```

---

## 3. Full Manual Build and Install (Native Linux Distro)

On Fedora, Arch, Ubuntu, Debian, Mint, or openSUSE where DaVinci Resolve Studio lives directly at `/opt/resolve` on the host:

```bash
git clone https://github.com/hexitnz/resolve-linux-aac-full.git "$HOME/resolve-linux-aac-full"
cd "$HOME/resolve-linux-aac-full"
python3 build.py --output "$HOME/aac-plugin-release"

cd "$HOME/aac-plugin-release"
python3 install.py check --root /opt/resolve
sudo python3 install.py install --root /opt/resolve
```

Use `--runtime docker` if you use Docker instead of Podman, or `--decode-only` to omit the encoder plugin.

---

## 4. Safe Cleanup While Waiting for a Signature Update

If a Resolve update breaks binary signatures, the decoder bridge automatically stays inactive and refuses to patch memory. If you prefer to remove the bundles completely until a new build is ready:

### Scripted uninstall (preferred)

```bash
# With the CLI:
resolve-aac uninstall

# Or manually from the release directory (Bazzite / davincibox):
cd "$HOME/aac-plugin-release"
distrobox enter davincibox -- python3 install.py uninstall --root /opt/resolve
```

### Manual removal (if you deleted `aac-plugin-release`)

Close DaVinci Resolve Studio completely, then remove both plugin bundles:

```bash
# Bazzite / davincibox:
distrobox enter davincibox -- rm -rf \
  /opt/resolve/IOPlugins/aac_decoder_probe.dvcp.bundle \
  /opt/resolve/IOPlugins/aac_fdk_plugin.dvcp.bundle \
  /opt/resolve/.aac-plugin-install.json

# Native Linux:
sudo rm -rf \
  /opt/resolve/IOPlugins/aac_decoder_probe.dvcp.bundle \
  /opt/resolve/IOPlugins/aac_fdk_plugin.dvcp.bundle \
  /opt/resolve/.aac-plugin-install.json
```
