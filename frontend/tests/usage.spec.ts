import type { Page } from "@playwright/test";
import { connection, expect, pastUse, stateOf, test } from "./tools";

// biome-ignore lint/correctness/noEmptyPattern: Playwright needs this form
test.use({ storageState: async ({}, use, info) => use(stateOf(info.project.name)) });

/** Names that belong to one browser only, because all of them work on the same server at the same time. */
// ER_AGAIN: for another run on the same server.
const own = (name: string, project: string) => `${name}${process.env.ER_AGAIN ?? ""}-${project}`;
const field = (page: Page, label: string) => page.getByLabel(label, { exact: true });
const press = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

// Each test is a long walk with many checked pages. Firefox and WebKit need about 30 seconds for it on GitHub's machines.
// Every single check inside keeps its own short limit.
test.describe.configure({ timeout: 120_000 });

/** Sends a request as the signed-in admin. */
async function send(page: Page, path: string, data: object) {
  const api = page.context().request;
  const { csrf } = await (await api.get("/api/v1/me")).json();
  const answer = await api.post(`/api/v1${path}`, { headers: { "X-CSRF-Token": csrf }, data });
  expect(answer.status(), await answer.text()).toBe(201);
  return answer.json();
}

test("an allowance: plan, use, more data, live list, history, reports, home", async ({
  page,
  t,
  good,
}, info) => {
  const mark = info.project.name;
  const username = own("lina", mark);
  const name = own("Lina Hassan", mark);
  const box = page.getByRole("dialog");
  const mac = `02:11:22:33:44:${(10 + [...username].reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 89, 0)).toString()}`;
  const bar = page.getByRole("progressbar");

  await page.goto("/plans/new");
  await page.getByRole("radio", { name: t.plans.templates.students }).check();
  await field(page, t.plans.name).fill(own("Monthly", mark));
  await field(page, t.plans.data).fill("5");
  await field(page, t.plans.time).fill("3");
  await page.getByRole("radio", { name: t.plans.slow, exact: false }).check();
  await expect(field(page, t.plans.slow_down)).toHaveValue("1");
  await press(page, t.plans.again);
  await field(page, t.plans.resetDay).selectOption("31");
  await expect(page.getByText(t.plans.shortMonth)).toBeVisible();
  await good("plan-allowance");
  await press(page, t.plans.create);
  await expect(page.getByText(t.common.saved).first()).toBeVisible();

  const plans = await (await page.context().request.get("/api/v1/plans")).json();
  const plan = plans.find((one: { name: string }) => one.name === own("Monthly", mark));
  const { user } = await send(page, "/users", { username, full_name: name, plan_id: plan.id });
  connection(username, mac, 4.2, 95);
  await page.goto(`/users/${user.id}`);
  await expect(bar).toHaveCount(2);
  await expect(bar.first()).toHaveAttribute("aria-valuenow", "84");
  await expect(page.getByRole("heading", { name: t.usage.now })).toBeVisible();
  await good("user-usage");
  await press(page, t.usage.addData);
  await expect(bar.first()).toHaveAttribute("aria-valuenow", "70");
  await press(page, t.common.undo);
  await expect(bar.first()).toHaveAttribute("aria-valuenow", "84");
  await press(page, t.usage.reset);
  await box.getByRole("button", { name: t.usage.reset, exact: true }).click();
  await expect(bar.first()).toHaveAttribute("aria-valuenow", "0");
  connection(username, mac, 10, 96);
  await page.reload();
  await expect(page.getByText(t.usage.full.slow)).toBeVisible();
  pastUse(username);

  await page.goto("/sessions");
  await field(page, t.field.search).fill(username);
  await page.locator("main").getByRole("button", { name: t.common.search, exact: true }).click();
  const row = page.getByRole("row").filter({ hasText: name });
  await expect(row).toHaveCount(1);
  await good("live");
  await press(page, t.live.pause);
  await expect(page.getByText(t.live.isPaused)).toBeVisible();
  await row.getByRole("button", { name: t.live.changeSpeed }).click();
  await field(page, t.limits.down).fill("2");
  await field(page, t.limits.up).fill("1");
  await good("live-speed");
  // No real router is behind this address: we say so, and offer something else.
  await box.getByRole("button", { name: t.live.changeSpeed, exact: true }).click();
  await expect(box.getByText(t.live.result.no_answer.title)).toBeVisible({ timeout: 20_000 });
  await good("live-no-answer");
  await expect(box.getByRole("button", { name: t.live.disconnectInstead })).toBeVisible();
  await box.getByRole("button", { name: t.common.close, exact: true }).last().click();
  await row.getByRole("button", { name: t.live.disconnect, exact: true }).click();
  await expect(box.getByText(t.live.disconnectText)).toBeVisible();
  await box.getByRole("button", { name: t.common.cancel, exact: true }).click();
  await expect(row).toBeVisible();

  connection(username, mac, 10, 97, true);
  await page.goto(`/sessions/history?q=${username}`);
  await expect(page.getByText(t.live.end["User-Request"]).first()).toBeVisible();
  await good("history");
  await press(page, t.live.logins);
  await good("history-logins");

  await page.goto("/reports?period=last30");
  await expect(page.getByRole("row").filter({ hasText: name })).toBeVisible();
  await good("reports");
  const chart = page.getByRole("group", { name: new RegExp(t.chart.keys.slice(0, 20)) });
  await chart.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator("p[aria-live=polite]")).toContainText(/[GM]B/);
  await press(page, t.chart.table);
  await expect(page.getByRole("table")).toHaveCount(2);
  for (const form of ["xlsx", "pdf", "csv"] as const) {
    const file = page.waitForEvent("download");
    await page.getByRole("link", { name: t.reports.form[form], exact: true }).click();
    expect((await file).suggestedFilename()).toMatch(new RegExp(`^usage-user-.*\\.${form}$`));
  }
  await press(page, t.reports.title.busiest_hours);
  await expect(chart).toBeVisible();
  await good("reports-hours");
  await press(page, t.reports.title.failed_logins);
  await good("reports-failed");
  await press(page, t.reports.byEmail);
  await good("report-by-email");
  await box.getByRole("button", { name: t.common.save, exact: true }).click();
  // Another test sets up the email at the same time. Without it we are sent there; with it the report is in the list.
  const listed = page.getByText(`${info.project.name}@example.com`);
  await expect(box.getByRole("link", { name: t.reports.setUpEmail }).or(listed).first()).toBeVisible();

  await page.goto("/");
  await expect(page.getByText(t.home.top)).toBeVisible();
  await good("home-usage");
});

test("special days: a holiday, other hours, a calendar file", async ({ page, t, good }, info) => {
  const mark = info.project.name;
  const name = own("Eid", mark);
  const box = page.getByRole("dialog");
  const day = `2031-0${1 + (mark.length % 9)}-10`;
  await page.goto("/plans/calendar");
  await page.getByRole("button", { name: t.calendar.add, exact: true }).first().click();
  await field(page, t.field.name).fill(name);
  await field(page, t.reports.first).fill(day);
  await expect(field(page, t.reports.last)).toHaveValue(day);
  await good("special-day");
  await box.getByRole("button", { name: t.common.save, exact: true }).click();
  const row = page.getByRole("row").filter({ hasText: name }).first();
  await expect(row).toContainText(t.calendar.closed);
  await row.getByRole("button", { name: t.common.edit }).click();
  await page.getByRole("radio", { name: t.calendar.otherHours }).check();
  await field(page, t.plans.end).fill("13:30");
  await box.getByRole("button", { name: t.common.save, exact: true }).click();
  await expect(row).not.toContainText(t.calendar.closed);

  await press(page, t.calendar.import);
  const event = (title: string, first: string, last: string) =>
    `BEGIN:VEVENT\r\nSUMMARY:${title}\r\nDTSTART;VALUE=DATE:${first}\r\nDTEND;VALUE=DATE:${last}\r\nEND:VEVENT\r\n`;
  await box.locator("input[type=file]").setInputFiles({
    name: "holidays.ics",
    mimeType: "text/calendar",
    buffer: Buffer.from(
      `BEGIN:VCALENDAR\r\nVERSION:2.0\r\n${event(`${name} spring`, "20310321", "20310326")}${event(`${name} summer`, "20310701", "20310901")}END:VCALENDAR\r\n`,
    ),
  });
  await expect(box.getByRole("checkbox")).toHaveCount(2);
  await good("calendar-import");
  await box.getByRole("checkbox").last().uncheck();
  await box.getByRole("button", { name: t.calendar.save_one, exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: `${name} spring` })).toBeVisible();
  await expect(page.getByText(`${name} summer`)).toHaveCount(0);
  await good("calendar");
  await row.getByRole("button", { name: t.common.delete }).click();
  await box.getByRole("button", { name: t.common.delete, exact: true }).click();
  await expect(page.getByText(t.calendar.deleted)).toBeVisible();
});

test("messages to users and SMS: look, example, mistakes", async ({ page, t, good }) => {
  await page.goto("/settings/messages");
  await expect(page.getByText(t.messages.missing.sms)).toBeVisible();
  await press(page, t.messages.preview);
  await expect(page.getByText(t.messages.example)).toBeVisible();
  await good("messages");
  await field(page, t.messages.body).fill("Hello {nobody}");
  await press(page, t.messages.preview);
  await expect(page.locator("[aria-invalid=true]")).toHaveAttribute("name", "body");

  await page.goto("/settings/sms");
  await field(page, t.sms.provider).selectOption("other");
  await expect(field(page, t.sms.url)).toBeVisible();
  await good("sms");
});
