# woa64-apps

App packages (appx, appxbundle) for Windows 10 Mobile ARM64 images built by
[woa64](https://github.com/Project-AkiOS/woa64): an archive to build images from, and a place to collect more.

The Store no longer serves Windows 10 Mobile, and the app stubs in an image have nothing left to download. The
packages here are the newest versions found that still install on build 15254, with the framework packages they
need.

## Layout

    packages/<Name>/<Version>/<file>     one folder per package version, files as the Store names them
    index.json                           what is here: one entry per file (see below)
    tools/storeq.py                      reads a package's manifest over HTTP without downloading the package
    tools/check.py                       checks every file against index.json

`index.json` entry:

| Field | Meaning |
|---|---|
| `name`, `version`, `arch` | package identity, from its manifest |
| `family` | package family name |
| `file` | path under `packages/` |
| `sha256`, `size` | of the file as archived |
| `min_os` | lowest `TargetDeviceFamily` MinVersion for Windows.Mobile or Windows.Universal |
| `depends` | framework packages it names, with minimum versions |
| `kind` | `app`, `framework` or `resource` |
| `source` | where it came from (Store ring, or who added it) |
| `tested` | `true` once it was seen to install and start on a 15254 image, with the image's build id |

## Adding a package

1. Check that it supports the image: its manifest must name `Windows.Mobile` or `Windows.Universal` with a
   `MinVersion` of 10.0.15254.x or lower, and come in `arm`, `arm64` or `neutral`.
2. Put the file, unmodified, under `packages/<Name>/<Version>/`, and add every framework package it depends on that
   is not here yet (the same rule applies to them).
3. Add its `index.json` entries and run `python3 tools/check.py`.
4. Do not repack, re-sign or edit packages. An image build signs what needs signing.

Files over 50 MB should go through Git LFS.

## Licence

The tools and text in this repository are BSD-2-Clause-Patent. The packages are not: each stays the property of its
publisher and under its own terms. Only add packages you are allowed to pass on.
