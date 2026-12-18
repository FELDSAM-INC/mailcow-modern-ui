# Maintaining the project site

`index.html`, `showcase.css`, `showcase.js` and `events.js` are the project site: the install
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

The **Security and process** section quotes figures that age: the number of specifications
in each application repository, the test counts, and the maintainer's place among mailcow's
contributors with the month it was read from
[GitHub's graph](https://github.com/mailcow/mailcow-dockerized/graphs/contributors?all=1).
Check them when a release changes them.
`tests/test_scripts.py` fails when the site or the README names another version than
`deploy/release.json`, when the site misses a stable release, or when it quotes another
checksum or address than the installer's.

## Visit statistics

The site counts visits with [Umami](https://umami.is/) (Umami Cloud): page views and
what a visitor selects. It sets no cookies and stores nothing in the browser, and the footer
says so with a link to Umami's answers about the data it collects.

The tracker is `umami-tracker.js`, an unchanged copy of
`https://cloud.umami.is/script.js` as served on 16 December 2026 (MIT, license next to
it). It is kept in this repository instead of loading the script from Umami: the page
shows a command that people run as root, so it runs no code that someone outside this
repository can change. The only request to another site is the event sent to
`https://gateway.umami.is/api/send`.

The `<script>` element in `index.html` carries the settings:

- `data-website-id` is the site's identifier in Umami. It is public.
- `data-domains` lists the only host that is counted. A local preview, a fork's Pages
  site or a copy of the page elsewhere sends nothing.

Every link, button and screenshot sends an event when it is selected. Umami lists the
events under **Events**, with their values as properties, without further setup:

| What is selected | Event | Values |
| --- | --- | --- |
| Copy of the install command | `Copy install command` | |
| Copy of `./install-modern-ui.sh` | `Copy installer run command` | |
| Copy of `./update-modern-ui.sh` | `Copy update command` | |
| A link to another site, such as GitHub | `Outbound link` | `url`, `label` |
| A link to a section of the page | `Section link` | `target`, `label` |
| A screenshot of the tour | `Screenshot` | `title` |
| The enlarged screenshot or its close button | `Screenshot viewer` | `action`: `zoom` or `close` |
| Light or Dark | `Theme` | `theme` |
| The Docs menu | `Docs menu` | |

The Copy buttons carry their names in `index.html`. `events.js` names everything else
when the page loads, from the element's kind, so a link or screenshot added later is
counted without further work. A link opens at once; it does not wait for the event.

Page views and events count towards the event limit of the Umami plan.

If Umami changes what its service accepts, the statistics stop without any visible error
on the page. To refresh the tracker, read the new script, replace the file and record
its checksum:

```bash
curl -fsSLo docs/umami-tracker.js https://cloud.umami.is/script.js
sha256sum docs/umami-tracker.js
```

Write the date here and in `NOTICE.md`, and the checksum in `tests/test_scripts.py`,
which fails when the file differs from the recorded one, when the page loads a script
from another site or carries inline code, when the tracker would count another host than
the page's address, or when the page or `events.js` sends another event than the table
above says.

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
