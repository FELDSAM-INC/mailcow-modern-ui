# Maintaining the project site

`index.html`, `showcase.css`, and `showcase.js` are the project site: the install
command, the latest release with its update command, the earlier releases and the
screenshot tour. It is published at
[feldsam-inc.github.io/mailcow-modern-ui](https://feldsam-inc.github.io/mailcow-modern-ui/).
You can also open `index.html` locally or serve this directory with any static web
server. The site has no analytics, external fonts, or third-party JavaScript.

## For each release

Update `index.html` in the commit that prepares the release:

1. The version and date in the line above the headline (`Version X.Y.Z · date`).
2. The **Latest release** panel: version, date, the summary sentence and the link to
   the release notes.
3. The **Releases** list: add the release that was the latest until now as its first
   entry, with its date and one or two sentences. Keep about five entries.
4. The install command. After setting `RELEASE` in `install.sh`, change the version in
   the command's address by hand and run the helper, which writes the installer's
   checksum into the site, the README, the installation guide and the release notes:

```bash
python3 scripts/installer-checksum.py --write
```

Change the **Latest stable release** line of the README as well.
`tests/test_scripts.py` fails when the site or the README names another version than
`deploy/release.json`, when the site misses a stable release, or when it quotes another
checksum or address than the installer's.

## Screenshots

All screenshots are local files in `screenshots/`, with capture dates, routes, and
source revision in `screenshots/capture-manifest.json`. The current images use sample
data from UI revision `3c0ea10d`, captured on 25 October 2026; they are not freshly
captured on every release. The tour has 28 screenshots (14 views in two themes). The
theme switcher stays fixed in the corner while scrolling. The Customize screenshots are
captured after saving the palette, so navigation, tabs, and previews show the same
primary colour.

## GitHub Pages

Enable publishing once in this repository's
[Settings → Pages](https://github.com/FELDSAM-INC/mailcow-modern-ui/settings/pages):

1. Under **Build and deployment**, select **Deploy from a branch**.
2. Select branch **main** and directory **/docs**.
3. Click **Save** and wait for GitHub's Pages deployment to finish.

The public URL is:

`https://feldsam-inc.github.io/mailcow-modern-ui/`

Future pushes to `main` publish this directory automatically. The `.nojekyll` file
keeps the site as plain static HTML; no application build, deployment secret, or
custom Actions workflow is needed. The URL returns 404 until Pages is enabled and its
first deployment completes.

Use the Pages URL when sharing the site. GitHub's repository file viewer and raw-file
URLs show the HTML as text.

## Refresh screenshots

Capture against the UI project's mock-data setup using its
[`scripts/showcase/capture.mjs`](https://github.com/FELDSAM-INC/mailcowui-ng/blob/main/scripts/showcase/capture.mjs).
Copy the resulting images and manifest into this repository, review them for real personal
data or credentials, and update the visible capture date/revision in the README and on
the site. Preserve sample data labels.

For the Customize pair, start from the UI's `brand-colours-none` mock scenario. Open
**System configuration → Options → Customize → Colours**, edit the palette to light
`#1d4ed8` and dark `#60a5fa`, and save. Reload before capturing each theme and verify that
the sidebar, selected tabs, and colour previews all use the saved palette.
