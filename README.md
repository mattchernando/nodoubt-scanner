# nodoubt-scanner

NoDoubtTCG webcam MTG card scanner for Windows and macOS. It runs on your own computer.

It shows a live webcam preview, finds the card in it, reads the title and the set code and collector number, and matches the exact Scryfall printing. It caches Scryfall's `default_cards` bulk file, also lets you search for a printing and add it by hand, merges duplicate rows, and writes the two CSVs the shop imports.

## Install and run (Windows, PowerShell)

```powershell
cd C:\path\to\nodoubt-scanner
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m nodoubt_scanner
```

If `py` is not installed, use `python` after confirming `python --version` is 3.12.

The first launch needs the internet. It downloads Scryfall's `default_cards` bulk file (hundreds of MB) into `%LOCALAPPDATA%\NoDoubtScanner\` and indexes it. Later launches use that cache and refresh it when it is older than 24 hours. The webcam preview uses OpenCV. The package is `opencv-python-headless` so it does not ship a second copy of Qt next to PySide6. `VideoCapture` still works.

Camera, exposure, focus, and resolution are saved per camera index in that same folder and restored the next time you open the app. The bin you type is remembered only until you quit.

## Mac app

Each release has `NoDoubtScanner-macos-arm64.zip` for Apple Silicon Macs (M1 and later). Intel Macs are not built yet.

1. Download the zip from the [Releases page](https://github.com/mattchernando/nodoubt-scanner/releases) and double-click it to get `NoDoubtScanner.app`.
2. Drag `NoDoubtScanner.app` into the Applications folder. Do this before opening it. An app opened straight from Downloads is run by macOS from a temporary read-only copy and cannot update itself.
3. The app is not signed with an Apple Developer ID, so the first launch is blocked. Open it once, close the warning, then go to System Settings → Privacy & Security, scroll to the message about NoDoubtScanner, and click Open Anyway. On older macOS versions, right-click the app and choose Open instead.
4. Allow camera access when macOS asks.

Data is kept in `~/Library/Application Support/NoDoubtScanner/`. Check for updates downloads the Mac zip, verifies it the same way as on Windows, replaces `NoDoubtScanner.app`, and keeps the previous copy beside it as `NoDoubtScanner.app.old`.

To build the Mac app yourself, on a Mac with Python 3.12:

```sh
./build-macos.sh
```

That writes `dist/NoDoubtScanner.app` and `dist/NoDoubtScanner-macos-arm64.zip`.

## Scanning

Put a card under the camera. A green outline shows that the app has found it.

- **Auto** capture reads the card once it has been still for about half a second, then ignores it until you take it away or put a different card on top.
- **Manual** capture reads the card when you press Space or click **Scan card**.
- Press `T` or click the **Capture** button to switch between the two.

The app reads two things: the title, and the set code and collector number printed at the bottom left. When they agree on one printing it is added as a row. When the app is less than 85% sure, for example because the card has several printings and the bottom line was not readable, nothing is added. The possible printings are listed and highlighted in the Add a card panel, best guess first. Pick one and click Add, or press Space to scan again.

Text recognition runs on your computer with RapidOCR. No image leaves the machine.

For the best results:

- Set the camera to 1920 x 1080 and bring the card close enough to fill most of the preview. The bottom-left line is only a few pixels tall at 1280 x 720, so at that size the app often has to ask which printing.
- Use a plain background that is darker or lighter than the card border.
- Avoid glare on the title and the bottom-left corner.

## Themes

The window opens in the **Dark** theme. **Light** and **Monokai** are in the title bar: the Dark / Light / Monokai switch on the right, just left of the window buttons. Pick one and it is saved for the next launch (Qt settings, organization `HernandoMedia`, application `NoDoubtScanner`, key `ui/theme`). If nothing is saved yet, the theme is Dark.

![The main window in the Dark theme](docs/screenshots/theme-dark.png)

Inter and JetBrains Mono are included with the app. If those files do not load, the UI uses Segoe UI Variable or Segoe UI, and Cascadia Mono or Consolas.

## Windows exe

`build.ps1` makes a one-folder PyInstaller app. The folder has to stay together. It is a windowed program: starting it does not open a console.

```powershell
cd C:\path\to\nodoubt-scanner
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

The script creates `.venv` with Python 3.12 when that folder is missing, installs `requirements.txt` and PyInstaller, and writes:

```text
dist\NoDoubtScanner\NoDoubtScanner.exe
dist\NoDoubtScanner\updater.exe
dist\NoDoubtScanner\version.txt
dist\NoDoubtScanner-win64.zip
```

`version.txt` and the copy of the version baked into the exe come from a `vX.Y.Z` tag when `GITHUB_REF_TYPE` is `tag`. A pull request, a branch build, or a local build stays on `0.0.0-dev`, with `+` and the short commit id when `GITHUB_SHA` is set. `NODOUBT_VERSION` overrides that when it is valid semver. The source file `nodoubt_scanner\_version.py` is restored after the build so a local run leaves the checkout clean.

Unzip the zip on a PC that does not have Python installed, or install it with the shortcut script below. The install folder is `%LOCALAPPDATA%\Programs\NoDoubtScanner\`. The same data folder as a source checkout is used: `%LOCALAPPDATA%\NoDoubtScanner\`. The Scryfall cache, `nodoubt.db`, and camera settings are stored there. Updates do not rewrite that data except to back up `nodoubt.db` when a newer version opens it, and to use the `updates\` folder.

From a built folder, this checks Qt, OpenCV, SQLite, a gzip JSONL decode, and that an HTTPS context has CA certificates. It does not open a window or use the network:

```powershell
.\dist\NoDoubtScanner\NoDoubtScanner.exe --self-check
```

The same check from a source checkout:

```powershell
python -m nodoubt_scanner --self-check
```

A windowed exe has no console. The result is also written to `%TEMP%\NoDoubtScanner-self-check.log`. Exit code 0 means the check passed.

### Start menu shortcut

The shortcut is created for the current user only, under `%APPDATA%\Microsoft\Windows\Start Menu\Programs`. It does not need administrator rights. The script copies the one-folder build to `%LOCALAPPDATA%\Programs\NoDoubtScanner\` and points the shortcut at that copy. It does not change `%LOCALAPPDATA%\NoDoubtScanner\`.

```powershell
powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1 -ExePath .\dist\NoDoubtScanner\NoDoubtScanner.exe
```

`powershell -ExecutionPolicy Bypass -File .\build.ps1 -InstallShortcut` builds the exe and then creates that same shortcut.

Remove the shortcut. This leaves the installed folder where it is:

```powershell
powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1 -Remove
```

## Updates

The installed app checks public GitHub Releases for [mattchernando/nodoubt-scanner](https://github.com/mattchernando/nodoubt-scanner). No token is required. Milestone 1 is version `0.1.0`. The running version is under the **?** button in the title bar → About NoDoubt Scanner.

A startup check stays quiet when the network is down. The status bar shows a hint only when a newer version exists. Check for updates is on that same **?** menu and on the bottom bar. If GitHub answers 403 or 429, the app says the check was rate-limited and leaves the installed copy alone.

The camera has to be stopped before an install. Stop camera is on the camera panel. If the preview is still open, the install waits and says why.

When a newer version is offered, the app asks whether to save the current session first. That uses Export CSVs. Scan rows are not stored in the database yet, so there is no separate autosave.

### What an install does

The app downloads its platform's zip (the Windows names are used below; a Mac uses `NoDoubtScanner-macos-arm64.zip`). It fetches `NoDoubtScanner-win64.zip` from the release asset API and checks it against `NoDoubtScanner-win64.zip.sha256` and `NoDoubtScanner-win64.zip.minisig`. The checksum file is `<hex>  <filename>` with two spaces, the same form `sha256sum` writes. The signature is a minisign (Ed25519) file checked with the public key in `nodoubt_scanner/signing_key.py` before the zip is extracted. A mismatch, a missing file, a bad signature, or a trusted comment that does not name the zip deletes the download and installs nothing.

The zip is saved under `%LOCALAPPDATA%\NoDoubtScanner\updates\`. The app then copies `updater.exe` to a temporary folder (so the updater is not inside the folder it is about to replace), starts it with the app's process id, the zip path, and the install folder, and exits.

`updater.exe` waits until that process has exited, deletes any existing `NoDoubtScanner.old`, renames the install folder to `NoDoubtScanner.old`, and extracts the new build. It keeps one previous version. It starts the new `NoDoubtScanner.exe --post-update-check`. If that check does not succeed, it deletes the new folder, renames `.old` back, starts the previous build, and writes `%LOCALAPPDATA%\NoDoubtScanner\updates\updater.log`.

The first launch of a newer version backs up `nodoubt.db` to a timestamped file next to it, then runs database migrations. There are no schema changes yet. The migration list is ready for later versions.

A source checkout (`python -m nodoubt_scanner`) can check for a release. It does not replace the source tree. Install the exe, then update that copy.

## Cutting a release

Releases are cut by tagging `main`. From a commit that is already on `main`:

```powershell
git checkout main
git pull
git tag v0.1.1
git push origin v0.1.1
```

`.github/workflows/release.yml` runs only on tags named `vX.Y.Z` that are already on `main`. It builds `NoDoubtScanner-win64.zip` on Windows and `NoDoubtScanner-macos-arm64.zip` on a Mac, then a separate job writes a `.sha256` for each, signs each zip, and attaches the zips, checksums, and `.minisig` files to the public GitHub Release. Only that last job can read the signing key, and it waits for the `release` environment. The one-time key, environment, and fork-approval steps are in [docs/RELEASING.md](docs/RELEASING.md). The in-app updater reads that release with no credentials. Do not create the tag from a pull request branch.

The version stamped into that build is the tag without the leading `v`.

## Tests (Windows, PowerShell)

From the same activated virtual environment:

```powershell
python -m pytest -v
```

Tests mock the webcam and never call Scryfall. The GitHub Actions workflow runs the same suite on `windows-latest` with Python 3.12, then builds the folder (including `updater.exe`), runs `NoDoubtScanner.exe --self-check`, dry-runs an update through `updater.exe`, and uploads `NoDoubtScanner-win64.zip`. A `macos-latest` job runs the suite again, builds `NoDoubtScanner.app` with `build-macos.sh`, runs its self-check, and has the built updater replace a copy of the app.

## Support

NoDoubt Scanner is free. If it saves you time, tips are welcome on Cash App: [$mhernando](https://cash.app/$mhernando).

## License

The code is released under the [MIT License](LICENSE). Copyright (c) 2026 Hernando Media LLC.

The bundled Inter and JetBrains Mono fonts are under the SIL Open Font License; their license files are in `nodoubt_scanner/resources/fonts/`.

Magic: The Gathering card names and data belong to Wizards of the Coast. Card data and images come from [Scryfall](https://scryfall.com/). This project is not affiliated with Wizards of the Coast, Scryfall, or TCGplayer.
