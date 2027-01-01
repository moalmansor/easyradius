import { execFileSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { resolve } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";
import ar from "../src/locales/ar/ui.json" with { type: "json" };
import en from "../src/locales/en/ui.json" with { type: "json" };

export const PASSWORD = "blue-window-river-42";
export const WORDS = { en, ar };
/** The name of a text, such as users.title. Seeing one means that its words are missing. */
const NAMES = new RegExp(`(?<![\\w./-])(${Object.keys(en).join("|")})\\.[a-z]\\w*`);
export type Language = "en" | "ar";
/** Firefox and Safari's engine run on GitHub, where they can be installed. */
export const PROJECTS = ["en-desktop-light", "ar-desktop-dark", "en-phone-dark", "ar-phone-light"].concat(
  process.env.ER_ALL_BROWSERS ? ["ar-firefox", "en-iphone"] : [],
);
export const emailOf = (project: string) => `${project}@example.com`;
export const stateOf = (project: string) => resolve("tests", ".signed-in", `${project}.json`);

/** Runs the real `easyradius` command on the server under test. */
export function command(...words: string[]): string {
  const [program, ...first] = (process.env.ER_COMMAND ?? "docker compose exec -T api easyradius").split(" ");
  return execFileSync(program as string, [...first, ...words], { encoding: "utf8" }).trim();
}

/** Runs SQL on the server under test. */
function sql(query: string): string {
  const [program, ...first] = (
    process.env.ER_DATABASE ??
    "docker compose exec -T db psql -U postgres -d easyradius -v ON_ERROR_STOP=1 -qAt"
  ).split(" ");
  return execFileSync(program as string, [...first, "-c", query], { encoding: "utf8" }).trim();
}

/** What the first router reports about a connection: the same function that the login service calls. */
export function connection(username: string, mac: string, gigabytes: number, minutes: number, end = false) {
  const key = `${username}-${mac}`;
  const [inside, outside] = [0.1, 0.9].map((part) => Math.round(gigabytes * part * 1e9));
  sql(`SELECT radius.account(id::text, address, '${end ? "Stop" : "Interim-Update"}', '${key}', '${key}', '${username}', '${mac}',
    '', 'Wireless-802.11', '', '192.168.88.${10 + (username.length % 200)}', ${minutes * 60}, ${inside}, ${outside},
    '${end ? "User-Request" : ""}', 0) FROM app.devices WHERE name = 'Reception' ORDER BY created_at LIMIT 1`);
}

/** Two weeks of use, so that the charts have something to show. */
export function pastUse(username: string) {
  sql(`INSERT INTO radius.usage_hourly (subject_id, subject_kind, hour_start, device_id, tenant_id, site_id, plan_id, bytes_in, bytes_out, seconds)
    SELECT u.id, 'user', date_trunc('hour', now()) - n * interval '1 hour', d.id, u.tenant_id, d.site_id, u.plan_id,
      1e7 * (1 + n % 5), 1e7 * (4 + n * 7 % 31), 600
    FROM app.users u, app.devices d, generate_series(1, 320) n WHERE u.username = '${username}' AND d.name = 'Reception' AND n % 3 > 0
    ON CONFLICT DO NOTHING;
    INSERT INTO radius.usage_daily (subject_id, subject_kind, day, site_id, plan_id, tenant_id, user_id, bytes_in, bytes_out, seconds, sessions)
    SELECT u.id, 'user', current_date - n, d.site_id, u.plan_id, u.tenant_id, u.id, 3e7 * (1 + n % 4), 1e8 * (2 + n * 5 % 9), 7200, 3
    FROM app.users u, app.devices d, generate_series(1, 13) n WHERE u.username = '${username}' AND d.name = 'Reception'
    ON CONFLICT DO NOTHING`);
}

/** The 6-digit code of a code app (RFC 6238), made without the program under test. */
export function code(secret: string, step = 0): string {
  let bits = "";
  for (const letter of secret.replace(/[\s=]/g, "").toUpperCase())
    bits += "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(letter).toString(2).padStart(5, "0");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => Number.parseInt(byte, 2)));
  const time = Buffer.alloc(8);
  time.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + step));
  const hash = createHmac("sha1", key).update(time).digest();
  const at = (hash.at(-1) as number) & 15;
  return String((hash.readUInt32BE(at) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

interface Extras {
  language: Language;
  t: typeof en;
  /** Checks what every page must fulfil, and takes its picture. */
  good: (name: string) => Promise<void>;
}

export const test = base.extend<Extras>({
  // biome-ignore lint/correctness/noEmptyPattern: Playwright needs this form
  language: async ({}, use, info) => use(info.project.name.startsWith("ar") ? "ar" : "en"),
  t: async ({ language }, use) => use(WORDS[language] as typeof en),
  page: async ({ page, language }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (line) => {
      // Expected answers such as "wrong password" also appear in the console of the browser.
      if (line.type() === "error" && !/status of 4|net::ERR_FAILED/.test(line.text()))
        problems.push(line.text());
    });
    await page.addInitScript((value) => {
      if (!localStorage.getItem("er-language")) localStorage.setItem("er-language", value);
    }, language);
    await use(page);
    expect(problems).toEqual([]);
  },
  good: async ({ page, language }, use, info) =>
    use((name) => check(page, language, `${name}-${info.project.name}`)),
});

export async function check(page: Page, language: Language, name: string) {
  await expect(page.locator("html")).toHaveAttribute("lang", language);
  await expect(page.locator("html")).toHaveAttribute("dir", language === "ar" ? "rtl" : "ltr");
  // An open window hides the page behind it from everybody, also from screen readers.
  if ((await page.getByRole("dialog").count()) === 0) {
    await expect(page.getByRole("button", { name: "العربية", exact: true })).toBeInViewport();
    await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  }
  await expect(page.locator(".animate-pulse")).toHaveCount(0);
  const text = await page.locator("body").innerText();
  expect(text, "a text is missing").not.toMatch(NAMES);
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(sideways, "the page scrolls sideways").toBeLessThanOrEqual(0);
  const small = await page.evaluate(() =>
    [...document.querySelectorAll("button, select, input:not([type=hidden]), nav a")]
      .filter((e) => e.checkVisibility() && !e.closest("label") && !e.classList.contains("sr-only"))
      .filter((e) => e.getBoundingClientRect().height < 43.5)
      .map((e) => e.outerHTML.slice(0, 120)),
  );
  expect(small, "too small to touch").toEqual([]);
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(axe.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
  const folder = process.env.ER_SCREENSHOTS;
  if (!folder) return;
  await page.evaluate(() => window.scrollTo(0, 0));
  // The pictures are published, so they show examples in place of passwords and codes.
  const real = await page.evaluateHandle(() => {
    const example = (text: string) =>
      text
        .replace(/\b[a-z2-9]{24}\b/g, "example-router-password")
        .replace(/\b[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}\b/g, "abcd-efgh-2345")
        .replace(/\b[A-Z2-9]{4}-[A-Z2-9]{4}\b/g, "ABCD-2345");
    const back: (() => void)[] = [];
    const words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (words.nextNode()) {
      const node = words.currentNode as Text;
      const before = node.data;
      if (example(before) === before) continue;
      node.data = example(before);
      back.push(() => {
        node.data = before;
      });
    }
    for (const field of document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
      "input, textarea",
    )) {
      const before = field.value;
      if (field.type === "file" || example(before) === before) continue;
      field.value = example(before);
      back.push(() => {
        field.value = before;
      });
    }
    return back;
  });
  await page.screenshot({ path: `${folder}/${name}.png`, fullPage: !name.includes("phone") });
  await real.evaluate((back) => {
    for (const undo of back) undo();
  });
}

export { expect };
