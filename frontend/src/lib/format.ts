import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { useMe } from "../app/me";

const day = (timeZone: string) =>
  new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" });

/** The day where the organization is, as a date field needs it: 2026-12-31. */
export function toDay(value: string | null, timeZone: string): string {
  return value ? day(timeZone).format(new Date(value)) : "";
}

/** The last minute of a day where the organization is. “Ends on 31 December” includes this day. */
export function endOfDay(date: string, timeZone: string): string | null {
  if (!date) return null;
  const wall = new Date(`${date}T23:59:00Z`).getTime();
  const parts = new Intl.DateTimeFormat("en", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
  });
  const offset = (at: number) => {
    const found = Object.fromEntries(parts.formatToParts(at).map((p) => [p.type, Number(p.value)]));
    const { year = 0, month = 1, day: date = 1, hour, minute } = found;
    return Date.UTC(year, month - 1, date, hour, minute) - at;
  };
  // Twice, because the clocks may change between the first guess and the real moment.
  let at = wall - offset(wall);
  at = wall - offset(at);
  return new Date(at).toISOString();
}

/** Numbers and dates in the person's language, with the digits and the time zone of the organization. */
export function makeFormat(language: string, digits: string, timeZone: string) {
  const locale = language === "ar" ? `ar-u-nu-${digits === "arabic" ? "arab" : "latn"}` : "en-u-nu-latn";
  const dates = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone });
  const times = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone });
  const hours = new Intl.DateTimeFormat(locale, { timeStyle: "short", timeZone });
  const numbers = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
  const clock = new Intl.DateTimeFormat(locale, { timeStyle: "short", timeZone: "UTC" });
  const weekdays = new Intl.DateTimeFormat(locale, { weekday: "short", timeZone: "UTC" });
  const weekdayNames = new Intl.DateTimeFormat(locale, { weekday: "long", timeZone: "UTC" });
  const daysAndYear = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
  const hourNames = new Intl.DateTimeFormat(locale, { hour: "numeric", timeZone: "UTC" });
  const days = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", timeZone: "UTC" });
  const ago = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  return {
    date: (value: string) => dates.format(new Date(value)),
    dateTime: (value: string) => times.format(new Date(value)),
    /** Only the time of day of a moment that is near. */
    timeOf: (value: number) => hours.format(new Date(value)),
    number: (value: number) => numbers.format(value),
    time: (value: string) => clock.format(new Date(`2026-01-01T${value}Z`)),
    weekday: (value: number) => weekdays.format(new Date(Date.UTC(2026, 0, 4 + value))), // 1 is Monday
    speed: (kbps: number) =>
      `\u2066${kbps >= 1000 ? `${numbers.format(kbps / 1000)} Mbps` : `${numbers.format(kbps)} kbps`}\u2069`,
    weekdayName: (value: number) => weekdayNames.format(new Date(Date.UTC(2026, 0, 4 + value))),
    /** A day without a time: 2026-12-31. */
    day: (value: string) =>
      (value.startsWith(String(new Date().getFullYear())) ? days : daysAndYear).format(
        new Date(`${value}T00:00Z`),
      ),
    /** 15 → 3 PM */
    hour: (value: number) => hourNames.format(new Date(Date.UTC(2026, 0, 5, value))),
    /** Under a bar of a chart. */
    shortDay: (value: string) => days.format(new Date(`${value}T00:00Z`)),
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

/** “3 users” with the right form of the word in each language. The text uses {{n}} for the number. */
export function useMany() {
  const { t } = useTranslation();
  const format = useFormat();
  return (key: string, count: number, more: Record<string, string> = {}) =>
    t(key, { count, n: format.number(count), ...more });
}

/** 4200 → “1 h 10 min”. */
export function useTime() {
  const { t } = useTranslation();
  const format = useFormat();
  return (seconds: number) => {
    const minutes = Math.floor(seconds / 60);
    const h = format.number(Math.floor(minutes / 60));
    const m = format.number(minutes % 60);
    if (minutes >= 60 && minutes % 60 === 0) return t("duration.short.h", { h });
    return minutes < 60 ? t("duration.short.m", { m }) : t("duration.short.hm", { h, m });
  };
}

/** 3600 → “1 hour”. Whole days, hours or minutes, whichever fits. */
export function useDuration() {
  const many = useMany();
  return (seconds: number) => {
    const [unit, size] = UNITS.find(([, size]) => seconds % size === 0) ?? (["minutes", 60] as const);
    return many(`duration.${unit}`, Math.round(seconds / size));
  };
}
export const UNITS = [
  ["days", 86_400],
  ["hours", 3600],
  ["minutes", 60],
] as const;

export function useFormat() {
  const { i18n } = useTranslation();
  const { organization } = useMe();
  return useMemo(
    () => makeFormat(i18n.language, organization.digits, organization.time_zone),
    [i18n.language, organization.digits, organization.time_zone],
  );
}
