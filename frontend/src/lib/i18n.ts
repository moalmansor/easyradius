import i18next from "i18next";
import { initReactI18next } from "react-i18next";
import arHelp from "../locales/ar/help.json";
import arUi from "../locales/ar/ui.json";
import enHelp from "../locales/en/help.json";
import enUi from "../locales/en/ui.json";
import { remember, remembered } from "./storage";

export const LANGUAGES = { en: "English", ar: "العربية" } as const;
export type Language = keyof typeof LANGUAGES;

const first = remembered("er-language");

i18next.use(initReactI18next).init({
  resources: { en: { ui: enUi, help: enHelp }, ar: { ui: arUi, help: arHelp } },
  lng: first === "ar" ? "ar" : "en",
  fallbackLng: "en",
  defaultNS: "ui",
  interpolation: { escapeValue: false }, // React escapes already
  returnObjects: false,
});

function show(language: string) {
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
}
show(i18next.language);
i18next.on("languageChanged", show);

/** Changes the words only: the page, the scroll position and typed text stay as they are. */
export function setLanguage(language: Language) {
  remember("er-language", language);
  return i18next.changeLanguage(language);
}

export const i18n = i18next;
