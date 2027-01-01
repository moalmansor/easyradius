import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { useMe } from "../app/me";

/** Numbers and dates in the person's language, with the digits and the time zone of the organization. */
export function makeFormat(language: string, digits: string, timeZone: string) {
  const locale = language === "ar" ? `ar-u-nu-${digits === "arabic" ? "arab" : "latn"}` : "en-u-nu-latn";
  const dates = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone });
  const times = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone });
  const numbers = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const ago = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  return {
    date: (value: string) => dates.format(new Date(value)),
    dateTime: (value: string) => times.format(new Date(value)),
    number: (value: number) => numbers.format(value),
    /** 1 GB = 1000 MB, as on the screens everywhere. */
    bytes: (value: number) => {
      const units = ["MB", "GB", "TB"];
      let size = value / 1_000_000;
      let unit = 0;
      while (size >= 1000 && unit < 2) {
        size /= 1000;
        unit += 1;
      }
      return `\u2066${numbers.format(size)} ${units[unit]}\u2069`;
    },
    ago: (value: string, now = Date.now()) => {
      const seconds = (new Date(value).getTime() - now) / 1000;
      const steps: [Intl.RelativeTimeFormatUnit, number][] = [
        ["day", 86_400],
        ["hour", 3600],
        ["minute", 60],
      ];
      for (const [unit, size] of steps)
        if (Math.abs(seconds) >= size) return ago.format(Math.round(seconds / size), unit);
      return ago.format(0, "minute");
    },
  };
}

export function useFormat() {
  const { i18n } = useTranslation();
  const { organization } = useMe();
  return useMemo(
    () => makeFormat(i18n.language, organization.digits, organization.time_zone),
    [i18n.language, organization.digits, organization.time_zone],
  );
}
