# Resell Studio

[![Tests](https://github.com/itsroffa/resell-studio/actions/workflows/tests.yml/badge.svg)](https://github.com/itsroffa/resell-studio/actions/workflows/tests.yml)

**Turn phone photos of clothes into clean, consistent listing photos — entirely on your own computer.**

Plain background, corrected light, identical framing from one photo to the next, and a warning
when a photo should be retaken. Made for second-hand marketplaces such as Vinted, Leboncoin or
eBay. No account, no upload, no subscription.

![Resell Studio's interface: settings on the left, before/after preview, quality warning on the right](docs/interface.png)

![Before and after: a striped top and a black jacket shot under warm, dim light](docs/avant-apres.jpg)

## What it does

For every photo:

1. **Light** — removes yellow or blue casts and fixes exposure, measured on the background so the
   garment keeps its true colour. Close-ups (labels, fabric) borrow the white balance of the
   previous full shot of the same session.
2. **Cut-out** — separates the garment from its background with a local AI model
   ([rembg](https://github.com/danielgatis/rembg), BiRefNet) and places it on a plain white, light
   grey or beige background with a soft shadow. No halo, no fringe. When the cut-out is doubtful
   (a white shirt on a white wall), it only brightens the original background instead.
3. **Framing** — 3:4, 1:1 or 4:5, centred with a constant margin, and **the same scale for every
   photo of an item**, so the front and the back look the same size.
4. **Finishing** — light sharpening, JPEG under 1 MB, GPS position and other metadata removed.
5. **Quality check** — flags photos worth retaking and explains how to retake them: blurry or
   shaken, too dark, garment cut off at the edge, colour cast that survived correction, mixed
   lighting (window + lamp).

Your original photos are never modified.

## Installation (macOS, once)

1. Install **Python 3.12** from [python.org](https://www.python.org/downloads/) — a 3.12.x version,
   not 3.13 or newer (macOS 64-bit universal2 installer).
2. Download this project (green **Code** button → *Download ZIP*, or `git clone`).
3. Double-click **`installer.command`**. A Terminal window opens; it takes about 2 minutes and needs
   an internet connection. It creates **Resell Studio.app** in the project folder — drag it to the
   Dock if you like (keep the app itself in the project folder).

The **first** cut-out downloads the AI model (about 1 GB). It is the only time the tool needs the
internet; everything works offline afterwards.

If macOS refuses to open `installer.command` ("unidentified developer"), right-click it → **Open**,
then confirm (on recent macOS: *System Settings → Privacy & Security → Open Anyway*). It only asks
once.

### Linux and Windows

The automated tests pass on Linux and Windows too, but there is no installer and no app yet: you
use the command line, or the interface in your web browser. Install **Python 3.12**, download the
project, then from its folder:

| | Linux | Windows (PowerShell) |
|---|---|---|
| Install (once) | `python3.12 -m venv .venv`<br>`.venv/bin/pip install -e .` | `py -3.12 -m venv .venv`<br>`.venv\Scripts\pip install -e .` |
| Interface in the browser | `.venv/bin/python -m resell_studio.interface.serveur` | `.venv\Scripts\python -m resell_studio.interface.serveur` |
| Process a folder | `.venv/bin/resell-studio photos/ --sortie pretes/` | `.venv\Scripts\resell-studio photos\ --sortie pretes\` |

The app window (`python -m resell_studio.interface`) has not been tried on these systems yet. On
Linux it also needs GTK or Qt; see the [pywebview installation guide](https://pywebview.flowrl.com/guide/installation.html).

## Using the interface

1. Double-click **Resell Studio.app**. The tool opens in its own window, with a short animation
   while it starts.
2. **Drop your photos** into the window, or click *Choose photos*. JPEG, PNG and iPhone HEIC are
   accepted, several at once.
3. Each photo shows *cutting out…* while the AI model works (see [Speed](#speed)).
4. **Adjust the look** in the left column: preset, background, format, brightness, contrast,
   margin, sharpness. The preview updates in 1–2 seconds.
5. **Compare before / after** by clicking the image or pressing **space**. **← →** move between
   photos.
6. For a label, a fabric close-up or a flaw, tick **Don't cut out** under the photo: it will only
   be cropped.
7. Click **Download all (.zip)** and choose where to save it; the zip then shows up in the Finder.
   Each photo keeps its original name plus a suffix (`IMG_1234.HEIC` → `IMG_1234-vinted.jpg`).

The interface is available in **French and English** (FR | EN switch, top right). Close the window
to quit; dropped photos are not kept, so the app asks for confirmation if some are still there.

**Tip:** process **one item at a time** (front, back, details). With *Same scale for all photos*
ticked, the front and the back come out exactly the same size.

## Processing a whole folder

Useful for many photos at once. Put **one item per sub-folder** (`raw_photos/blue_dress/`,
`raw_photos/jeans/`…): each sub-folder is processed as a series at the same scale. From the
project folder:

```sh
.venv/bin/resell-studio raw_photos/ --output ready/ --language en
.venv/bin/resell-studio raw_photos/ --preset chaussures --no-cutout 'label*' --contact-sheet
```

A progress bar runs, then a summary lists the photos to retake, the cut-outs that were abandoned
and the files that could not be read. Running the command again does not reprocess finished
photos. `--help` lists every option.

## Settings

Everything lives in `config.yaml`, a commented text file kept **outside the project folder**, so
replacing the folder or running `git pull` never touches it:

| System | Location |
|---|---|
| macOS | `~/Library/Application Support/Resell Studio/config.yaml` |
| Linux | `~/.config/resell-studio/config.yaml` (or `$XDG_CONFIG_HOME/resell-studio/`) |
| Windows | `%APPDATA%\Resell Studio\config.yaml` |

It is created the first time the tool runs, from [the template](src/resell_studio/config_modele.yaml)
(or from your old `config.yaml` if one is still in the project folder, from version 1.0.0). To open
it, click **Edit settings…** at the bottom of the left column: in the app it opens in your text
editor, in the browser the page shows its location. Changes apply the next time you open the app
(or reload the page in the browser). Delete the file to go back to the original settings. On the
command line, `--config other.yaml` uses another file. The setting names are in French:

| Setting | Values | Effect |
|---|---|---|
| `fond` (background) | `blanc`, `gris_clair`, `beige` | Background colour. Light grey shows white clothes better. |
| `format` | `"3:4"`, `"1:1"`, `"4:5"` | Image shape. **Keep the quotes.** |
| `marge` (margin) | `0` to `0.3` | Space around the item (`0.08` = 8 %). |
| `ombre` (shadow) | `true` / `false` | Soft shadow under the item. Turn it off for flat lays shot from above. |
| `nettete` (sharpness) | `0` to `1` | `0` = none, `1` = strong. |
| `luminosite` (brightness) | `-1` to `1` | In EV, after the automatic correction (`0.3` = a bit brighter). |
| `contraste` (contrast) | `-1` to `1` | Negative = softer, positive = punchier. White and black stay put. |
| `echelle` (scale) | `serie` / `photo` | Same scale for a whole folder, or each item fills the frame. |
| `detourage` (cut-out) | `precis` / `rapide` | Precise or fast model (see [Speed](#speed)). |
| `langue` (language) | `fr` / `en` | Language of the interface and of the command. |
| `suffixe` (suffix) | e.g. `-vinted`, `-ebay` | Added to the name of finished photos. |

**Presets** (`vetement_cintre` = garment on a hanger, `a_plat` = flat lay, `chaussures` = shoes)
reuse the `commun` values and only state what changes. Copy a block under a new name to add your
own. Typos are explained when the tool starts, e.g. *background: "violet" unknown (possible
values: beige, blanc, gris_clair)*.

## Speed

Almost all the time goes into the AI cut-out. Everything else (light, framing, export) takes about
a second and runs while the next photo is being cut out.

| `detourage:` | Per photo (Intel i9 Mac) | Quality |
|---|---|---|
| `precis` (default) | ~13 s, up to ~25 s when the Mac gets hot | clean edges, keeps stripes and dark clothes |
| `rapide` | ~2–4 s | may erase light stripes or leave a spot on black clothes |

Close-ups and *Don't cut out* photos take about a second. For long batches, keep the Mac plugged
in and on a hard surface: macOS slows the processor down when it overheats.

## Photos to retake

Every photo is checked for problems no editing can really fix. The interface shows a red **!** on
the thumbnail and explains the problem and how to retake the photo; the command lists them first
in its summary. The photo is processed anyway — you decide.

| Warning | Meaning | How to retake |
|---|---|---|
| **Blurry photo** | missed focus or the phone moved | hold the phone with both hands or rest it, tap the garment to focus, add light |
| **Photo too dark** | it had to be brightened a lot: grain, dull colours | shoot in daylight facing a window, never against the light, lamps off |
| **Garment cut off** | the garment touches an edge of the photo | step back, leave some background all around |
| **Colour cast** | the background is still coloured after correction | white or light grey background, daylight, lamps off |
| **Mixed lighting** | one side bluish (window), the other orange (lamp) | switch the lamps off, keep only the window light |

On close-ups only blur is checked: a fabric's colour can't tell whether the light was coloured.
A close-up of a plain fabric with no sharp edge at all can't be judged for blur.

## Taking good photos

- A **plain, light background** (sheet, wall, cardboard), **daylight**, no direct sun.
- The garment **on a hanger**, entirely in the frame, with some background all around.
- The **same distance** for every photo of an item.
- Take close-ups (label, fabric, flaws) **after** the full shot: they reuse its colour balance.

## Privacy

- Runs **100 % locally**: no online service, no account, no analytics. FastAPI's telemetry is
  explicitly disabled and the AI model is forced onto the local CPU. The only connection is the
  one-time model download.
- The interface only listens on `127.0.0.1` (your computer).
- Finished photos carry no EXIF metadata, so no GPS position.

## Troubleshooting

| Problem | Fix |
|---|---|
| *Resell Studio.app* is missing, or says the installation is incomplete | Run `installer.command` (again). |
| `installer.command` can't find Python 3.12 | Install Python 3.12 from python.org, then run it again. |
| The app opens and closes right away | Error messages are in `~/Library/Logs/Resell Studio.log`. |
| You prefer your web browser | `.venv/bin/python -m resell_studio.interface.serveur` opens the same interface in it. |
| The first cut-out takes very long | That's the one-time model download (about 1 GB). |
| A white garment is badly cut out | Expected on a white background: use `gris_clair`, or shoot it on a darker background. |
| A stripe or part of the garment disappeared | Check that `detourage: precis` is set in `config.yaml`. |

## Development

```sh
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest                                      # about a minute
.venv/bin/python outils/photos_synthese.py           # synthetic photos, good and deliberately flawed
.venv/bin/python outils/etalonner_controle.py photos_synthese/defauts   # quality-check measurements
.venv/bin/python outils/comparer_modeles.py photos_test                 # compare cut-out models
```

```
src/resell_studio/
├── commande.py        command line (resell-studio / python -m resell_studio)
├── config.py          finds, creates and validates config.yaml
├── config_modele.yaml template copied as the user's config.yaml on first run
├── reglages.py        every tunable value, with its reasoning
├── textes.py          all user-facing messages, in French and English
├── traitement/        light, cut-out, framing, quality check, batch processing
└── interface/         app window (pywebview) and opening animation, local web server,
                       single-page UI (no framework, no CDN)
tests/                 pytest suite
outils/                development tools: synthetic photos, calibration, model comparison
docs/                  images for this README
```

The code and its comments are in French. Design notes and the reasoning behind each threshold are
in [`AGENTS.md`](AGENTS.md), which AI coding assistants also read (`CLAUDE.md` only imports it,
for Claude Code).

## Contributing

Issues and pull requests are welcome. Planned work and known bugs are tracked in the
[issues](https://github.com/itsroffa/resell-studio/issues): those labelled `good first issue` are a
good place to start, and those labelled `waiting for users` only get done if people ask, so add a 👍
if you would use one. The pull request template has a short checklist. Changes to
a few files are reviewed line by line, whoever proposes them, because they run on users' Macs or
steer the tools used to write the code:

- **`AGENTS.md`** and **`CLAUDE.md`**: instructions read by AI coding assistants. A hidden
  instruction there could make an assistant add a network call or weaken a check.
- **`installer.command`** and **`src/resell_studio/interface/application.py`**: run at install
  and at every launch.
- **Dependencies in `pyproject.toml`**: downloaded from the internet at install.
- **`.github/`**: automation that runs on GitHub.

The tool must stay fully local: a change that sends anything over the network (beyond the one-time
model download) will not be merged.

Changes between versions are listed in [`CHANGELOG.md`](CHANGELOG.md). To report a security
problem privately, see [`SECURITY.md`](SECURITY.md).

## Status

The quality thresholds were calibrated on synthetic photos (the images above are synthetic too).
Feedback with real-world photos is welcome: open an issue with the photo and what went wrong.
Issues are public, so first remove the photo's location (on an iPhone: Share → Options → turn
Location off) and check that nothing personal shows in the background.

## License

[GNU AGPL v3.0 or later](LICENSE) © Roffa ([@itsroffa](https://github.com/itsroffa)).

You may use, study, modify and share Resell Studio, including commercially, as long as you keep
it open: any modified version you distribute, or offer to others as an online service, must be
published under the same license, with its source code and this notice. The name *Resell Studio*
is not covered by the license: please give a modified version another name.

The cut-out models are downloaded by rembg under their own licenses.

*Resell Studio is an independent project, not affiliated with or endorsed by Vinted or any other
marketplace.*
