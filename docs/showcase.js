// No requests or dependencies: the page also works as a local file. Visits are counted
// separately, by umami-tracker.js.
const root = document.documentElement
const themeButtons = document.querySelectorAll('[data-set-theme]')
const dialog = document.querySelector('#image-viewer')
const viewerImage = document.querySelector('#viewer-image')
const imageWrap = document.querySelector('.viewer-image-wrap')
let theme = 'light'
function setTheme(next) {
  theme = next === 'dark' ? 'dark' : 'light'
  root.dataset.theme = theme
  themeButtons.forEach((button) => {
    button.setAttribute('aria-pressed', String(button.dataset.setTheme === theme))
  })
  document.querySelectorAll('.theme-caption').forEach((caption) => {
    caption.textContent = theme === 'dark' ? 'Dark theme' : 'Light theme'
  })
  try {
    localStorage.setItem('mailcow-showcase-theme', theme)
  } catch {
    // Storage may be unavailable for local files or private browsing.
  }
}

let initialTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
try {
  initialTheme = localStorage.getItem('mailcow-showcase-theme') || initialTheme
} catch {
  // The tour remains usable without browser storage.
}
setTheme(initialTheme)
document.querySelector('.theme-control').hidden = false
themeButtons.forEach((button) => {
  button.addEventListener('click', () => setTheme(button.dataset.setTheme))
})

const docsMenu = document.querySelector('.docs-menu')
document.addEventListener('click', (event) => {
  if (!docsMenu.contains(event.target)) docsMenu.open = false
})
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && docsMenu.open) {
    docsMenu.open = false
    docsMenu.querySelector('summary').focus()
  }
})

// Copy buttons of the command boxes.
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // No clipboard permission, or a page opened from a file: use the selection instead.
    const field = document.createElement('textarea')
    field.value = text
    field.setAttribute('readonly', '')
    field.style.position = 'fixed'
    field.style.opacity = '0'
    document.body.append(field)
    field.select()
    let copied = false
    try {
      copied = document.execCommand('copy')
    } catch {
      copied = false
    }
    field.remove()
    return copied
  }
}
// Announces the result to screen readers; the button's own label changes for everyone else.
const copyStatus = document.createElement('p')
copyStatus.className = 'visually-hidden'
copyStatus.setAttribute('role', 'status')
document.body.append(copyStatus)
document.querySelectorAll('[data-copy]').forEach((button) => {
  let reset = 0
  button.addEventListener('click', async () => {
    const command = button.closest('.command').querySelector('code').textContent
    const copied = await copyText(command)
    button.textContent = copied ? 'Copied' : 'Select it'
    button.toggleAttribute('data-copied', copied)
    copyStatus.textContent = copied
      ? 'The command was copied.'
      : 'The command could not be copied. Select it instead.'
    window.clearTimeout(reset)
    reset = window.setTimeout(() => {
      button.textContent = 'Copy'
      button.removeAttribute('data-copied')
    }, 2000)
  })
})

document.querySelectorAll('.screenshot').forEach((button) => {
  button.addEventListener('click', () => {
    const image = button.querySelector(`[data-theme-image="${theme}"]`)
    viewerImage.src = image.src
    viewerImage.alt = image.alt
    document.querySelector('#viewer-title').textContent = button.dataset.title
    document.querySelector('#viewer-description').textContent = button.dataset.description
    imageWrap.classList.remove('full-size')
    imageWrap.setAttribute('aria-pressed', 'false')
    dialog.showModal()
    document.body.classList.add('viewer-open')
    imageWrap.scrollTo(0, 0)
  })
})

document.querySelector('#close-viewer').addEventListener('click', () => dialog.close())
dialog.addEventListener('close', () => document.body.classList.remove('viewer-open'))
dialog.addEventListener('click', (event) => {
  if (event.target !== dialog) return
  const rect = dialog.getBoundingClientRect()
  if (
    event.clientX < rect.left ||
    event.clientX > rect.right ||
    event.clientY < rect.top ||
    event.clientY > rect.bottom
  ) {
    dialog.close()
  }
})

imageWrap.tabIndex = 0
imageWrap.setAttribute('role', 'button')
imageWrap.setAttribute('aria-label', 'Toggle screenshot between fit and full size')
imageWrap.setAttribute('aria-pressed', 'false')
function toggleImageSize() {
  imageWrap.setAttribute('aria-pressed', String(imageWrap.classList.toggle('full-size')))
}
imageWrap.addEventListener('click', toggleImageSize)
imageWrap.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    toggleImageSize()
  }
})
