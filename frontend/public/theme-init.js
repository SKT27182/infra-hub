// Applies the stored theme before first paint (an external file: the CSP forbids inline scripts).
;(function () {
  var dark = true
  try {
    var stored = localStorage.getItem('infra-hub-theme')
    if (stored === 'light') dark = false
    else if (stored === 'system') dark = !window.matchMedia('(prefers-color-scheme: light)').matches
  } catch (_error) {
    // Storage unavailable: keep the dark default.
  }
  var root = document.documentElement
  root.classList.remove('light', 'dark')
  root.classList.add(dark ? 'dark' : 'light')
})()
