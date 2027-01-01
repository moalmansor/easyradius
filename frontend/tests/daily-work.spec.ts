import type { Page } from "@playwright/test";
import { expect, PASSWORD, stateOf, test } from "./tools";

// biome-ignore lint/correctness/noEmptyPattern: Playwright needs this form
test.use({ storageState: async ({}, use, info) => use(stateOf(info.project.name)) });

/** A text with values inside, as a pattern: "{{name}} is paused." */
const like = (text: string) =>
  new RegExp(
    text
      .split(/{{\w+}}/)
      .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .join(".*"),
  );
/** Names that belong to one browser only, because all of them work on the same server at the same time. */
// ER_AGAIN: for another run on the same server.
const own = (name: string, project: string) => `${name}${process.env.ER_AGAIN ?? ""}-${project}`;
const field = (page: Page, label: string) => page.getByLabel(label, { exact: true });
const press = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

// Each test is a long walk with many checked pages. Firefox and WebKit need about 30 seconds for it on GitHub's machines.
// Every single check inside keeps its own short limit.
test.describe.configure({ timeout: 120_000 });

test("a user: add, test, pause, take back, reset, delete, bring back", async ({ page, t, good }, info) => {
  const username = own("omar", info.project.name);
  const name = own("Omar Ahmed", info.project.name);
  const box = page.getByRole("dialog");
  await page.goto("/users");
  await press(page, t.users.add);
  await field(page, t.field.fullName).fill(name);
  await field(page, t.field.userName).fill("omar ahmed"); // a space is not possible
  await box.getByRole("button", { name: t.users.add, exact: true }).click();
  await expect(page.locator("[aria-invalid=true]")).toHaveAttribute("name", "username");
  await field(page, t.field.userName).fill(username);
  await good("user-add");
  await box.getByRole("button", { name: t.users.add, exact: true }).click();
  await expect(box.getByText(t.users.onlyOnce)).toBeVisible();
  const password = await field(page, t.field.password).inputValue();
  await good("user-added");
  await box.getByRole("link", { name: t.test.title }).click();

  const trial = async (secret: string) => {
    await page.goto(`/tools/test?user=${username}`);
    await field(page, t.field.password).fill(secret);
    await press(page, t.test.button);
  };
  await trial(password);
  await expect(page.getByText(t.test.works)).toBeVisible();
  await good("test-works");
  await page.goto(`/users?q=${username}`);
  await page.getByRole("link", { name }).click();

  await expect(page.getByRole("heading", { level: 1 })).toContainText(name);
  await expect(page.getByText(t.users.testLogin).or(page.getByText(t.reason.ok.title)).first()).toBeVisible();
  await good("user");
  await press(page, t.users.pause);
  await box.getByRole("button", { name: t.users.pause, exact: true }).click();
  await expect(page.getByText(like(t.users.one.pause.done))).toBeVisible();
  await press(page, t.common.undo);
  await expect(page.getByRole("button", { name: t.users.pause, exact: true })).toBeVisible();

  await press(page, t.limits.change);
  await page.getByRole("checkbox", { name: t.limits.noSpeedLimit }).check();
  await field(page, t.limits.devices).fill("3");
  await box.getByRole("button", { name: t.common.save, exact: true }).click();
  await expect(page.getByText(`(${t.limits.own})`)).toHaveCount(3);

  await press(page, t.users.resetPassword);
  await box.getByRole("button", { name: t.users.resetPassword, exact: true }).click();
  await expect(box.getByText(t.users.onlyOnce)).toBeVisible();
  await box.getByRole("button", { name: t.common.done, exact: true }).click();
  const here = page.url();
  await trial(password);
  await expect(page.getByText(t.reason.wrong_password.title)).toBeVisible();
  await expect(page.getByText(t.reason.wrong_password.fix)).toBeVisible();
  await good("test-refused");

  await page.goto(here);
  await press(page, t.common.delete);
  await box.getByRole("button", { name: t.common.delete, exact: true }).click();
  await expect(page).toHaveURL(/\/users$/);
  await press(page, t.common.undo);
  await expect(page.getByText(t.common.undone)).toBeVisible();
  await page.goto(here);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(name);
});

test("many users: import, move together, new school year", async ({ page, t, good }, info) => {
  const mark = own("class", info.project.name);
  const people = ["hala", "zaid", "noor"].map((name) => own(name, mark));
  const csv = (rows: string[][]) => ({
    name: "people.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(rows.map((row) => row.join(",")).join("\n")),
  });
  await page.goto("/users/import");
  const rows = [
    ["username", "full_name", "number"],
    ...people.map((name, i) => [name, `${name} A`, `${mark}-${i}`]),
  ];
  await page.locator("input[type=file]").setInputFiles(csv([...rows, ["two words", "Wrong", ""]]));
  await expect(page.getByText(t.import.problems.name_wrong.title)).toBeVisible();
  await good("import-check");
  const saved = page.waitForResponse((r) => r.url().includes("/apply") && r.ok());
  await page.getByRole("button", { name: /3/ }).click();
  await saved;
  await expect(page.getByText(t.import.passwordsText)).toBeVisible();
  await good("import-done");

  await page.goto(`/users?q=${encodeURIComponent(mark)}`);
  for (const name of people)
    await page.getByRole("row").filter({ hasText: name }).getByRole("checkbox").check();
  await press(page, t.users.move);
  const box = page.getByRole("dialog");
  await field(page, t.users.newPlan).selectOption({ index: 1 });
  await box.locator("button[type=submit]").click();
  await expect(page.getByRole("button", { name: t.common.undo, exact: true })).toBeVisible();
  await good("users-moved");

  await page.goto("/users/year-change");
  await page.locator("input[type=file]").setInputFiles(
    csv([
      ["number", "ends"],
      [`${mark}-0`, "2030-06-30"],
    ]),
  );
  await expect(page.getByText(t.import.nothingYet)).toBeVisible();
  const leave = page.getByRole("checkbox", { name: t.year.leave });
  await expect(leave).not.toBeChecked(); // nobody is disabled by accident
  await leave.check();
  await expect(page.getByRole("row").filter({ hasText: people[2] as string })).toBeVisible();
  await good("year-change-check");
});

test("a plan: create, hours, copy, delete", async ({ page, t, good }, info) => {
  const name = own("Evening", info.project.name);
  const box = page.getByRole("dialog");
  await page.goto("/plans/new");
  await page.getByRole("radio", { name: t.plans.templates.students }).check();
  await field(page, t.plans.name).fill(name);
  await page
    .getByRole("button", { name: t.plans.addHours })
    .or(page.getByText(t.plans.limitHours))
    .first()
    .click();
  await good("plan-hours");
  await press(page, t.plans.create);
  await expect(page.getByText(t.common.saved).first()).toBeVisible();
  await page.goto("/plans");
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(name);
  await good("plan");
  await press(page, t.plans.copy);
  await box.getByRole("button", { name: t.plans.copy, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(like(t.plans.copyName));
  await press(page, t.common.delete);
  await box.getByRole("button", { name: t.common.delete, exact: true }).click();
  await expect(page.getByText(t.plans.deleted)).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(t.menu.plans);
});

test("a router: add, instructions, check, answer, delete, take back", async ({ page, t, good }, info) => {
  const name = own("Lobby", info.project.name);
  const last = 10 + [...name].reduce((sum, letter) => (sum * 31 + letter.charCodeAt(0)) % 199, 0);
  const box = page.getByRole("dialog");
  await page.goto("/devices/new");
  await page.getByRole("radio", { name: "Ubiquiti UniFi" }).check();
  await field(page, t.field.name).fill(name);
  await field(page, t.devices.address).fill(`192.168.50.${last}`);
  await good("device-form");
  await press(page, t.common.continue);
  await expect(page.getByText(like(t.guide.title))).toBeVisible();
  await good("device-steps");
  await press(page, t.check.button);
  await expect(page.getByText(t.check.waitingText)).toBeVisible();
  await good("device-check");
  await press(page, t.common.continue);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(t.down.title);
  await page.getByRole("radio", { name: t.down.choices.everyone.title }).check();
  await expect(page.getByText(t.down.everyoneWarning)).toBeVisible();
  await good("server-down");
  await page.getByRole("radio", { name: t.down.choices.refuse.title }).check();
  await press(page, t.down.save);
  await expect(page.getByText(t.common.saved).first()).toBeVisible();

  await page.goto("/devices");
  await page.getByRole("link", { name }).click();
  await expect(page.getByText(t.down.choices.refuse.title)).toBeVisible();
  await good("device");
  await press(page, t.common.delete);
  await box.getByRole("button", { name: t.devices.ask.delete.button, exact: true }).click();
  await expect(page).toHaveURL(/\/devices$/);
  await expect(page.getByRole("link", { name })).toHaveCount(0);
  await press(page, t.common.undo);
  await expect(page.getByRole("link", { name })).toBeVisible();
});

test("router passwords: asked for your own, hidden after 15 minutes", async ({ page, t, good }, info) => {
  const name = own("Gate", info.project.name);
  const last = 10 + [...name].reduce((sum, letter) => (sum * 31 + letter.charCodeAt(0)) % 199, 0);
  const box = page.getByRole("dialog");
  await page.clock.install();
  await page.goto("/devices/new");
  await page.getByRole("radio", { name: "MikroTik" }).check();
  await field(page, t.field.name).fill(name);
  await field(page, t.devices.address).fill(`192.168.51.${last}`);
  // The sign-in of this test is new. So the first answer is the one of an old sign-in; all others are real.
  await page.route(
    "**/guide?*",
    (route) =>
      route.fulfill({
        status: 403,
        json: { code: "password_again", title: "Again", how_to_fix: "Type it." },
      }),
    { times: 1 },
  );
  await press(page, t.common.continue);
  await expect(box.getByText(t.password.againText)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText(t.guide.hidden)).toBeVisible();
  await good("device-hidden");
  await press(page, t.guide.show);
  const steps = page.getByText(like(t.guide.title));
  const again = field(page, t.password.yours);
  await expect(steps.or(again)).toBeVisible();
  if (await again.isVisible()) {
    await again.fill(PASSWORD);
    await page.keyboard.press("Enter");
  }
  await expect(steps).toBeVisible();
  await page.clock.fastForward("15:01");
  await expect(page.getByText(t.guide.hidden)).toBeVisible();
  await expect(steps).toHaveCount(0);
});

test("vouchers: create, print in both languages, cancel, search", async ({ page, t, good }, info) => {
  const name = own("Party", info.project.name);
  const box = page.getByRole("dialog");
  await page.goto("/guests");
  await page.getByRole("button", { name: t.vouchers.create }).first().click();
  await field(page, t.vouchers.howMany).fill("3");
  await page.getByText(t.common.advanced, { exact: true }).click();
  await field(page, t.vouchers.name).fill(name);
  await good("voucher-form");
  await box.locator("button[type=submit]").click();
  await expect(page.getByText(t.vouchers.readyText)).toBeVisible();
  await good("voucher-ready");
  for (const language of ["en", "ar"]) {
    await field(page, t.vouchers.cardLanguage).first().selectOption(language);
    for (const layout of ["a4", "receipt"] as const) {
      const link = box.getByRole("link", { name: t.vouchers.print[layout] });
      const pdf = await page.request.get((await link.getAttribute("href")) as string);
      expect(pdf.headers()["content-type"]).toBe("application/pdf");
      expect((await pdf.body()).subarray(0, 5).toString()).toBe("%PDF-");
    }
  }
  await press(page, t.common.done);

  await field(page, t.vouchers.batch).selectOption({ label: name });
  await expect(page.getByRole("row")).toHaveCount(4);
  const row = page.getByRole("row").nth(1);
  const code = (await row.locator("bdi, [dir=ltr]").first().innerText()).trim();
  expect(code).toMatch(/^[A-Z0-9]+-[A-Z0-9]+$/);
  await row.getByRole("button", { name: t.vouchers.cancel }).click();
  await box.getByRole("button", { name: t.vouchers.cancel }).click();
  await expect(row.getByText(t.vouchers.status.cancelled)).toBeVisible();
  await good("vouchers");

  await page.keyboard.press("Control+k");
  await page.getByLabel(t.search.text).fill(code);
  await expect(box.getByText(t.search.kind.voucher)).toBeVisible();
  await good("search");
  await page.getByLabel(t.search.text).fill("nothing has this name");
  await expect(page.getByText(t.search.nothing)).toBeVisible();
});
