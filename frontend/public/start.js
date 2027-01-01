// Runs before the page is drawn, so that it never flashes in the wrong color or direction.
(() => {
  const root = document.documentElement;
  let language = null;
  let theme = null;
  try {
    language = localStorage.getItem("er-language");
    theme = localStorage.getItem("er-theme");
  } catch {
    // Storage can be switched off; the defaults below are fine.
  }
  if (language !== "ar" && language !== "en") language = "en";
  root.lang = language;
  root.dir = language === "ar" ? "rtl" : "ltr";
  const dark = theme === "dark" || (theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches);
  root.dataset.theme = dark ? "dark" : "light";
})();
