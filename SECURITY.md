# Security

## Reporting a vulnerability

Please report it privately, not in a public issue: on GitHub, open the **Security** tab of this
repository and choose **Report a vulnerability**. Describe what an attacker could do and how to
reproduce it. You will get an answer as soon as possible; this is a project maintained by one
person in their spare time.

## Supported versions

Only the latest release receives security fixes.

## What is in scope

Resell Studio runs entirely on the user's computer, so the parts that matter are:

- **The local server** behind the interface. It listens on `127.0.0.1` only and refuses requests
  from other websites (wrong host name or foreign origin). A way around this is a vulnerability.
- **Reading photos.** Dropped files are decoded by Pillow, pillow-heif and OpenCV. A file that
  crashes the app, exhausts memory or runs code is a vulnerability.
- **Files on disk.** Batch processing must never write outside the output folder or overwrite an
  original photo.
- **The installer and the app launcher** (`installer.command`,
  `src/resell_studio/interface/application.py`), which run on the user's Mac.
- **Privacy.** The tool must not send anything over the network, apart from the one-time download
  of the cut-out model, and finished photos must not carry metadata such as the GPS position.

Vulnerabilities in a dependency (rembg, onnxruntime, Pillow…) should be reported to that project;
let us know too if Resell Studio needs to update its minimum version.
