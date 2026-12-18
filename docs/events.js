// Names what a visitor can select, for the visit counter. umami-tracker.js sends the event named
// in data-umami-event, with the data-umami-event-* values, when such an element is selected, and
// only on the published site. The Copy buttons carry their names in index.html.
const label = (element) => element.textContent.replace(/[↗↓✕]/g, '').replace(/\s+/g, ' ').trim()

function name(element, event, values = {}) {
  if (!element || element.hasAttribute('data-umami-event')) return
  element.setAttribute('data-umami-event', event)
  Object.entries(values).forEach(([key, value]) => element.setAttribute('data-umami-event-' + key, value))
}

document.querySelectorAll('a[href]').forEach((link) => {
  const address = link.getAttribute('href')
  if (address.startsWith('#')) name(link, 'Section link', { target: address, label: label(link) })
  else name(link, 'Outbound link', { url: link.href, label: label(link) })
})
document.querySelectorAll('.screenshot').forEach((button) => name(button, 'Screenshot', { title: button.dataset.title }))
document.querySelectorAll('[data-set-theme]').forEach((button) => name(button, 'Theme', { theme: button.dataset.setTheme }))
document.querySelectorAll('.docs-menu summary').forEach((summary) => name(summary, 'Docs menu'))
name(document.querySelector('.viewer-image-wrap'), 'Screenshot viewer', { action: 'zoom' })
name(document.querySelector('#close-viewer'), 'Screenshot viewer', { action: 'close' })
