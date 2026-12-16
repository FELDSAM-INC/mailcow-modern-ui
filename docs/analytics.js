// Counts visits with Plausible: page views, links that leave the site and file downloads.
// No cookies. The tracker is the pinned copy next to this file, so the page runs no code
// from another site; see "Visit statistics" in showcase.md.
import { init } from './plausible-tracker.js'

init({ domain: 'feldsam-inc.github.io', outboundLinks: true, fileDownloads: true })
