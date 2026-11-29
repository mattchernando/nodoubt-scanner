# Releasing NoDoubt Scanner

The app verifies each update zip with minisign (Ed25519) before it extracts anything. The public key lives in the app. The secret key stays on your machine and in a GitHub Actions environment secret. Nothing in this file changes repository settings. Do those steps yourself in the GitHub UI.

The verifier is the `cryptography` package's Ed25519 implementation. It is the library PyInstaller already knows how to bundle, and it does not pull in libsodium the way PyNaCl does. A signature is checked only after the SHA-256 file matches, and a failure deletes the download.

The copy of the app people already have is what checks the next download. The first zip you install by hand has to contain the real public key. Until that constant is replaced, every update is refused.

## One-time setup

Do this on your own computer, not in GitHub Actions and not in a folder you might `git add`.

1. Install minisign 0.12 from <https://github.com/jedisct1/minisign/releases>. Confirm with `minisign -v`.

2. Generate a keypair. You will be asked for a password twice:

   ```sh
   mkdir -p "$HOME/nodoubt-release-keys"
   cd "$HOME/nodoubt-release-keys"
   minisign -G -p minisign.pub -s minisign.key
   ```

   On Windows PowerShell, from a folder that is not the git checkout:

   ```powershell
   mkdir $env:USERPROFILE\nodoubt-release-keys
   cd $env:USERPROFILE\nodoubt-release-keys
   minisign -G -p minisign.pub -s minisign.key
   ```

3. Keep `minisign.key` and the password somewhere only you can open (a password manager, an encrypted disk). Do not commit them, do not paste the secret key into a pull request, and do not put them in the workflow file.

4. Open `minisign.pub`. It looks like this:

   ```text
   untrusted comment: minisign public key: ...
   RW............................................
   ```

   Copy that second line, the base64 public key. In `nodoubt_scanner/signing_key.py`, replace the placeholder on line 8:

   ```python
   PUBLIC_KEY = "REPLACE-WITH-MINISIGN-PUBLIC-KEY"
   ```

   with the base64 line and nothing else:

   ```python
   PUBLIC_KEY = "RW............................................"
   ```

   Leave the comment above it so the next reader can see what the constant is. Open a pull request with that change. Review it yourself. Do not add `minisign.key`.

5. On GitHub, open Settings → Environments → New environment. Name it `release`.
   - Required reviewers: add yourself, and only yourself.
   - Deployment branches and tags: selected tags, pattern `v*`.
   Do this before the first tag. GitHub will not apply those rules to an environment it creates on its own during a workflow run.

6. In that `release` environment, add two secrets:
   - `MINISIGN_SECRET_KEY`: the entire `minisign.key` file, including the `untrusted comment:` line.
   - `MINISIGN_SECRET_KEY_PASSWORD`: the password from step 2.
   If you instead generated the key with `minisign -G -W` (no password), leave `MINISIGN_SECRET_KEY_PASSWORD` unset. The workflow then passes `-W`. Prefer the password.

7. Settings → Actions → General → Fork pull request workflows in private repositories, or the same heading once the repo is public. Choose **Require approval for all outside collaborators**. Save it. This workflow file does not do that for you.

## Each release

The workflow runs only when you push a tag. It does not run on pull requests. The tag has to be `vX.Y.Z` (three numbers, no suffix) and that commit has to already be on `main`.

```sh
git checkout main
git pull
git tag v0.1.1
git push origin v0.1.1
```

Two build jobs run first, one on Windows and one on a Mac. They have no access to the signing key. They produce `NoDoubtScanner-win64.zip` and `NoDoubtScanner-macos-arm64.zip`. GitHub then pauses the `release` job until you approve the `release` environment. Approve it. That job runs no project code. It writes a `.sha256` for each zip (`<hex>  <filename>` with two spaces), signs each zip with minisign 0.12, and uploads six files: two zips, two `.sha256`, and two `.minisig`. It does not overwrite an asset that is already there.

After it finishes, download the files and check each zip with the same public key:

```sh
minisign -Vm NoDoubtScanner-win64.zip -x NoDoubtScanner-win64.zip.minisig -p minisign.pub
```

`sha256sum -c NoDoubtScanner-win64.zip.sha256` should match as well. The installed app will refuse the zip if either check would fail, if the trusted comment does not name `NoDoubtScanner-win64.zip`, or if the embedded public key is still the placeholder.
