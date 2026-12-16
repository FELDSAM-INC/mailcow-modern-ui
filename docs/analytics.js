// Counts visits with Plausible: page views, links that leave the site, file downloads and
// the Copy buttons, which name their event in a plausible-event-name class. No cookies. The tracker is the pinned copy next to this file, so the page runs no code
// from another site; see "Visit statistics" in showcase.md.
import { init } from './plausible-tracker.js'

init({ domain: 'feldsam-inc.github.io', outboundLinks: true, fileDownloads: true })
