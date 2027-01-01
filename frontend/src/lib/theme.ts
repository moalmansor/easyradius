import { remember, remembered } from "./storage";

export type Theme = "system" | "light" | "dark";

const dark = matchMedia("(prefers-color-scheme: dark)");

function paint() {
  const theme = remembered("er-theme");
  const isDark = theme === "dark" || (theme !== "light" && dark.matches);
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
}
dark.addEventListener("change", paint);

export function setTheme(theme: Theme) {
  remember("er-theme", theme);
  paint();
}
