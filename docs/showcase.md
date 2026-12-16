# Maintaining the project site

`index.html`, `showcase.css`, and `showcase.js` are the project site: the install
command, the latest release with its update command, the earlier releases and the
screenshot tour. It is published at
[feldsam-inc.github.io/mailcow-modern-ui](https://feldsam-inc.github.io/mailcow-modern-ui/).
You can also open `index.html` locally or serve this directory with any static web
server. The site loads no fonts, styles or JavaScript from another site; it counts visits
as described under [Visit statistics](#visit-statistics).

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

## Visit statistics

`analytics.js` counts visits with [Plausible](https://plausible.io/): page views, clicks
on links that leave the site and file downloads, reported for the Plausible site
`feldsam-inc.github.io`. It sets no cookies and stores nothing in the browser, and the
footer says so with a link to Plausible's data policy. Nothing is sent when the page is
served from `localhost`. Opened as a local file, a browser may refuse to load the script
and print an error to its console; the page works the same.

The tracker is `plausible-tracker.js`, an unchanged copy of `plausible.js` from the npm
package `@plausible-analytics/tracker` 0.4.7 (MIT, license next to it). It is kept in
this repository instead of loading Plausible's script from plausible.io: the page shows a
command that people run as root, so it runs no code that someone outside this repository
can change. The only request to another site is the event sent to
`https://plausible.io/api/event`.

Each **Copy** button also sends an event when it is selected. Its name is the button's
`plausible-event-name=…` class, with `+` for a space:

| Button | Event |
| --- | --- |
| The install command | `Copy install command` |
| `./install-modern-ui.sh` | `Copy installer run command` |
| `./update-modern-ui.sh` | `Copy update command` |

Plausible shows an event only after a goal with the same name exists: in the site's
settings, open **Goals**, add a goal of the type **Custom event** and enter the name
exactly as above.

The settings are the arguments of `init()` in `analytics.js`. The switches for outbound
links, file downloads and form submissions in the Plausible dashboard belong to
Plausible's own script and have no effect here.

To move to a newer tracker, replace the file and record its version and checksum:

```bash
npm pack @plausible-analytics/tracker@X.Y.Z
tar -xzf plausible-analytics-tracker-X.Y.Z.tgz package/plausible.js package/LICENSE.md
cp package/plausible.js docs/plausible-tracker.js
cp package/LICENSE.md docs/plausible-tracker.LICENSE.md
sha256sum docs/plausible-tracker.js
```

Write the version here and in `NOTICE.md`, and the checksum in `tests/test_scripts.py`,
which fails when the file differs from the recorded one, when the page loads a script
from another site or carries inline code, when `analytics.js` reports another site than
the page's address, or when a Copy button sends another event than the table above says.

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
