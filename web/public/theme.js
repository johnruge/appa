// Runs before the page draws, so a dark page never flashes white: light or dark as last chosen here, else as the device
// is set. It is a file of its own because the security policy allows no script inside the page. src/theme.ts does the rest.
(function () {
  var theme = null;
  try {
    theme = localStorage.getItem("theme");
  } catch (e) {
    // Storage can be off; the device's setting still works.
  }
  if (theme !== "light" && theme !== "dark") theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
})();
