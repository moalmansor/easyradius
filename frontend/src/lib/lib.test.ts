import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import { partOfDay } from "../features/home";
import { safeTarget } from "../features/sign-in";
import { browserName } from "./browser";
import { makeFormat } from "./format";
import { strength } from "./strength";

describe("colors have enough contrast (WCAG 2.1 AA)", () => {
  const css = readFileSync("src/index.css", "utf8");
  const tokens = (start: string) => {
    const block = css.slice(css.indexOf(start), css.indexOf("}", css.indexOf(start)));
    return Object.fromEntries([...block.matchAll(/--([\w-]+): (#\w{6})/g)].map((m) => [m[1], m[2]]));
  };
  const light = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a: string, b: string) => {
    const [high, low] = [light(a), light(b)].sort((x, y) => y - x) as [number, number];
    return (high + 0.05) / (low + 0.05);
  };
  test.each([":root", '[data-theme="dark"]'])("%s", (theme) => {
    const c = tokens(theme) as Record<string, string>;
    for (const ground of ["background", "surface"]) {
      for (const text of ["text", "muted", "primary", "success", "warning", "danger", "info"])
        expect(contrast(c[text] as string, c[ground] as string), `${text} on ${ground}`).toBeGreaterThan(4.5);
      expect(contrast(c.control as string, c[ground] as string)).toBeGreaterThan(3);
    }
    expect(contrast(c["on-primary"] as string, c.primary as string)).toBeGreaterThan(4.5);
    expect(contrast(c["on-danger"] as string, c.danger as string)).toBeGreaterThan(4.5);
  });
});

test("numbers, sizes and dates follow language, digits and time zone", () => {
  const plain = (text: string) => text.replace(/[\u2066-\u2069\u200e\u200f]/g, "");
  const en = makeFormat("en", "western", "Asia/Baghdad");
  const western = makeFormat("ar", "western", "Asia/Baghdad");
  const arabic = makeFormat("ar", "arabic", "Asia/Baghdad");
  expect(en.dateTime("2026-05-01T22:30:00Z")).toMatch(/May 2, 2026/); // already tomorrow in Baghdad
  const evening = Date.parse("2026-05-01T18:05:00Z");
  expect(en.timeOf(evening)).toMatch(/^9:05\sPM$/); // the time in Baghdad, without the date
  expect(western.timeOf(evening)).toMatch(/^9:05\sم$/);
  expect(arabic.timeOf(evening)).toMatch(/^٩:٠٥\sم$/);
  expect(western.number(1234)).toMatch(/1.?234/);
  expect(arabic.number(12)).toBe("١٢");
  expect(plain(en.bytes(1_000_000_000))).toBe("1 GB"); // 1 GB = 1000 MB
  expect(plain(en.bytes(1_500_000))).toBe("1.5 MB");
  const now = Date.parse("2026-05-01T12:00:00Z");
  expect(en.ago("2026-05-01T10:00:00Z", now)).toBe("2 hours ago");
  expect(en.ago("2026-05-01T11:59:50Z", now)).toBe("this minute");
});

test("greeting uses the time of the organization, not of the browser", () => {
  const moment = new Date("2026-05-01T23:30:00Z");
  expect(partOfDay(moment, "UTC")).toBe("evening");
  expect(partOfDay(moment, "Asia/Tokyo")).toBe("morning");
  expect(partOfDay(new Date("2026-05-01T14:00:00Z"), "UTC")).toBe("day");
});

test("after sign-in only pages of this site open", () => {
  expect(safeTarget("/settings/email")).toBe("/settings/email");
  for (const bad of ["//evil.example", "/\\evil.example", "https://evil.example", "", null, 5])
    expect(safeTarget(bad)).toBe("/");
});

test("password meter", () => {
  expect(strength("short")).toBe(0);
  expect(strength("aaaaaaaaaaaaaaaa")).toBe(1);
  expect(strength("blue-window-river-42")).toBeGreaterThanOrEqual(3);
});

test("names of browsers", () => {
  const edge = "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/140.0 Safari/537.36 Edg/140.0";
  expect(browserName(edge)).toBe("Edge · Windows");
  expect(browserName("Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) Safari/605")).toBe(
    "Safari · iPhone",
  );
  expect(browserName("curl/8")).toBeNull();
  expect(browserName(null)).toBeNull();
});
