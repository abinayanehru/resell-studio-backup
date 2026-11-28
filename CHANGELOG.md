# Changelog

All notable changes to Resell Studio are listed here, newest first. Version numbers follow
[semantic versioning](https://semver.org/): `1.0.1` fixes bugs, `1.1.0` adds features, `2.0.0`
changes something in an incompatible way (for example the format of `config.yaml`).

## Unreleased
- **Windows ZIP filename display**: fixed the saved confirmation message to display only the ZIP filename on Windows, rather than the full file path.

## 1.1.1 — 2026-11-29

- **New license: GNU AGPL v3.0 or later** (previously MIT). Resell Studio stays free and open
  source, but any modified version that is distributed or offered as an online service must be
  published under the same license, with its source code. Versions 1.0.0 and 1.1.0 were published
  under MIT.

## 1.1.0 — 2026-11-28

- **Settings outside the project folder**: `config.yaml` now lives in
  `~/Library/Application Support/Resell Studio/` (macOS), `%APPDATA%\Resell Studio\` (Windows) or
  `~/.config/resell-studio/` (Linux), so replacing the folder or running `git pull` keeps it. It is
  created on first run from your old `config.yaml` if there is one in the project folder, otherwise
  from the template. If you edited `config.yaml` in version 1.0.0, `git pull` will refuse to
  update: move the file out of the project folder, run `git pull`, then put it back; it will be
  picked up on the next launch. A `config.yaml` in the current folder is no longer read
  (use `--config`).
- **Edit settings…** link in the interface: opens `config.yaml` in the text editor (app) or shows
  where it is (browser). Settings errors now say which file to fix, and the app's opening screen
  offers to open it.
- **Linux and Windows**: the test suite now runs on macOS, Linux and Windows for every change.
  The README explains how to install and use the command line and the browser interface there.

## 1.0.0 — 2026-11-28

First public release, for macOS.

- **Light**: white balance and exposure corrected from the background, so the garment keeps its
  true colour. Close-ups reuse the white balance of the previous full shot of the session.
- **Cut-out**: the garment is placed on a plain white, light grey or beige background with a soft
  shadow, using a local AI model (BiRefNet, through rembg). When the cut-out is doubtful, only the
  original background is brightened.
- **Framing**: 3:4, 1:1 or 4:5, with every photo of an item at the same scale.
- **Quality check**: warns about blurry, dark or cut-off photos, colour casts and mixed lighting,
  and explains how to retake them.
- **Export**: JPEG under 1 MB, with no metadata (no GPS position). Originals are never modified.
- **Mac app** with drag and drop, before/after preview and zip download; a command line for whole
  folders; interface in French and English.
- **Fully local**: nothing leaves the computer except the one-time model download. A test cuts the
  network during the whole test suite to keep it that way.
