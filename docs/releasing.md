# Release SimplePomodoro

Run release checks from a clean `main` checkout after the feature batch has been
accepted and integrated. Version `0.2.0` is the current release prepared by this
workflow. Do not move a published tag; use a new version for later changes.

## Validate and build

On Arch Linux, install the application and package build prerequisites:

```sh
sudo pacman -S --needed python python-gobject python-cairo gtk4 libadwaita gstreamer gst-plugins-base gst-plugins-good base-devel desktop-file-utils
env PYTHONPATH=src /usr/bin/python -m unittest discover -s tests -v
env PYTHONPATH=src /usr/bin/python tests/gtk_smoke.py
python3 packaging/build.py
```

The GTK smoke check needs a graphical session; exit 77 means no display was
available. The source builder runs the unit tests and desktop-entry validation
through `makepkg`. It writes the source archive, Arch package, and checksums to
ignored `dist/`. Verify them with:

```sh
(cd dist && sha256sum --check SHA256SUMS)
```

For a source-only build, use `python3 packaging/build.py --source-only`. That
rewrites `dist/SHA256SUMS` to cover only the source archive; rebuild normally
before attaching both release downloads.

## Commit, push, and tag

Review the complete release diff and confirm the release commit contains the version
metadata, changelog, and verified changes. After approval, push `main` and create
an annotated version tag on that commit.

```sh
git status --short
git log -1 --oneline
git push origin main
git tag -a 0.2.0 -m "SimplePomodoro 0.2.0"
git show 0.2.0 --stat
git push origin refs/tags/0.2.0
```

## Publish downloads

After pushing the tag, create a draft GitHub Release with the generated assets
and changelog. Extract the current changelog section for the release notes.

```sh
release_notes=$(mktemp)
awk '/^## 0\.2\.0$/{show=1; next} /^## / && show{exit} show{print}' CHANGELOG.md > "$release_notes"
gh release create 0.2.0 \
  dist/simplepomodoro-0.2.0.tar.gz \
  dist/simplepomodoro-0.2.0-1-any.pkg.tar.zst \
  CHANGELOG.md \
  dist/SHA256SUMS \
  --verify-tag \
  --title "SimplePomodoro 0.2.0" \
  --notes-file "$release_notes" \
  --draft
```

Verify the draft contents and asset names in GitHub before publishing it. The release
archive is also the source expected by the local `packaging/PKGBUILD`; for AUR
submission, update its public source URL and checksum and generate `.SRCINFO`.
