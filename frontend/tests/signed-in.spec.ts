import { code, expect, PASSWORD, stateOf, test } from "./tools";

// biome-ignore lint/correctness/noEmptyPattern: Playwright needs this form
test.use({ storageState: async ({}, use, info) => use(stateOf(info.project.name)) });

const PAGES = {
  home: "/",
  settings: "/settings",
  organization: "/settings/organization",
  admins: "/settings/admins",
  security: "/settings/security",
  email: "/settings/email",
  "web-certificate": "/settings/web-certificate",
  "audit-log": "/settings/audit-log",
  account: "/account",
  users: "/users",
  import: "/users/import",
  "year-change": "/users/year-change",
  plans: "/plans",
  "plan-new": "/plans/new",
  devices: "/devices",
  "device-new": "/devices/new",
  guests: "/guests",
  tools: "/tools",
  "test-login": "/tools/test",
  limits: "/help/limits",
  connections: "/settings/connections",
  server: "/settings/server",
  "voucher-cards": "/settings/vouchers",
};

for (const [name, path] of Object.entries(PAGES))
  test(`page: ${name}`, async ({ page, t, good }) => {
    await page.goto(path);
    await expect(page.locator("#main h1")).toBeVisible();
    await expect(page.locator("#main .animate-pulse")).toHaveCount(0); // everything is loaded …
    await expect(page.getByRole("button", { name: t.common.tryAgain })).toHaveCount(0); // … without a problem
    if (name === "home") await expect(page.getByText(t.health.logins.ok)).toBeVisible({ timeout: 70_000 });
    await good(name);
    await page.getByRole("button", { name: t.common.pageHelp }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
  });

test("organization: save and see it used", async ({ page, t }) => {
  await page.goto("/settings/organization");
  const name = page.getByLabel(t.field.organizationName, { exact: true });
  await name.fill("");
  await page.getByRole("button", { name: t.common.save }).click();
  await expect(name).toBeFocused(); // the browser points at the empty field
  await name.fill("Al Noor School");
  await page.getByLabel(t.field.timeZone, { exact: true }).selectOption("Asia/Baghdad");
  await page.getByRole("button", { name: t.common.save }).click();
  await expect(page.getByText(t.common.saved)).toBeVisible();
  await page.reload();
  await expect(name).toHaveValue("Al Noor School");
});

test("security: explains what has to come first", async ({ page, t, good }) => {
  await page.goto("/settings/security");
  await page.getByLabel(t.field.requireTwoFactor, { exact: true }).check();
  await page.getByRole("button", { name: t.common.save }).click();
  await expect(page.locator("[aria-invalid=true]")).toHaveAttribute("name", "require_two_factor");
  await good("security-error");
});

test("email: a failing test says how to fix it", async ({ page, t, good }) => {
  await page.goto("/settings/email");
  await page.getByLabel(t.field.smtpHost, { exact: true }).fill("127.0.0.1");
  await page.getByLabel(t.field.fromAddress, { exact: true }).fill("wifi@example.com");
  await page.getByRole("button", { name: t.common.save }).click();
  await expect(page.getByText(t.common.saved)).toBeVisible();
  await page.getByRole("button", { name: t.email.sendTest }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await good("email-error");
});

test("a new admin: link, password, two-factor, recovery code", async ({
  page,
  browser,
  t,
  language,
  good,
}, info) => {
  // Two people and many pages. GitHub's slower machines need over 30 seconds for all of it with Firefox.
  test.setTimeout(120_000);
  const email = `new-${info.project.name}@example.com`;
  await page.goto("/settings/admins");
  await page.getByRole("button", { name: t.admins.add }).click();
  await page.getByLabel(t.field.name, { exact: true }).fill("Omar");
  await page.getByLabel(t.field.email, { exact: true }).fill(email);
  await page.getByRole("button", { name: t.admins.create }).click();
  // Five minutes after the sign-in, important changes ask for the password again.
  const shown = page.getByLabel(t.admins.link, { exact: true });
  const again = page.getByLabel(t.password.yours, { exact: true });
  await expect(shown.or(again)).toBeVisible();
  if (await again.isVisible()) {
    await again.fill(PASSWORD);
    await page.keyboard.press("Enter");
  }
  const link = await shown.inputValue();
  expect(link.startsWith(`${new URL(page.url()).origin}/welcome#`), link).toBe(true);
  await page.getByRole("button", { name: t.common.done }).click();
  const card = page.getByRole("listitem").filter({ hasText: email });
  await expect(card.getByText(t.admins.stateWaiting)).toBeVisible();

  // Omar, on his own device
  const device = await browser.newContext({ ...info.project.use, storageState: undefined });
  const omar = await device.newPage();
  await omar.addInitScript((value) => localStorage.setItem("er-language", value), language);
  await omar.goto(link);
  await omar.getByLabel(t.field.newPassword, { exact: true }).fill("password1234");
  await omar.getByRole("button", { name: t.newPassword.button }).click();
  await expect(omar.locator("[aria-invalid=true]")).toBeVisible(); // too common
  await omar.getByLabel(t.field.newPassword, { exact: true }).fill(PASSWORD);
  await omar.getByRole("button", { name: t.newPassword.button }).click();
  await expect(omar.getByText(t.newPassword.done)).toBeVisible();
  const signIn = async () => {
    await omar.getByLabel(t.field.email, { exact: true }).fill(email);
    await omar.getByLabel(t.field.password, { exact: true }).fill(PASSWORD);
    await omar.getByRole("button", { name: t.signIn.button }).click();
  };
  await signIn();
  await expect(omar.getByRole("heading", { level: 1 })).toContainText("Omar");
  // The help desk sees no settings, not in the menu and not by typing the address.
  await expect(omar.getByRole("link", { name: t.menu.settings, exact: true })).toHaveCount(0);
  await omar.goto("/settings/admins");
  await expect(omar.getByRole("heading", { name: t.common.notYours })).toBeVisible();

  await omar.goto("/account");
  await omar.getByRole("button", { name: t.account.twoFactor.turnOn }).click();
  const secret = await omar.getByLabel(t.account.twoFactor.byHand, { exact: true }).inputValue();
  await expect(omar.getByRole("img", { name: t.account.twoFactor.qr })).toBeVisible();
  await omar.getByLabel(t.field.code, { exact: true }).fill(code(secret));
  await omar.getByRole("button", { name: t.account.twoFactor.turnOn }).click();
  await expect(omar.getByText(t.account.recovery.title)).toBeVisible();
  const recovery = await omar.locator("ul.font-mono li").allInnerTexts();
  expect(recovery.length).toBeGreaterThanOrEqual(8);
  await omar.getByRole("button", { name: t.account.recovery.done }).click();
  await expect(omar.getByText(t.account.twoFactor.nowOn)).toBeVisible();

  await omar.getByRole("button", { name: "Omar" }).click();
  await omar.getByRole("menuitem", { name: t.menu.signOut }).click();
  await signIn();
  await expect(omar.getByRole("heading", { name: t.second.title })).toBeVisible();
  await omar.getByRole("button", { name: t.second.useRecovery }).click();
  await omar.getByLabel(t.field.recoveryCode, { exact: true }).fill(recovery[0] as string);
  await omar.getByRole("button", { name: t.signIn.button }).click();
  await expect(omar.getByRole("heading", { level: 1 })).toContainText("Omar");

  // Disabling asks first, says what happens, and works at once.
  await page.reload();
  await card.getByRole("button", { name: t.admins.disable.button }).click();
  await expect(page.getByRole("dialog")).toContainText("Omar");
  await page.getByRole("dialog").getByRole("button", { name: t.admins.disable.button }).click();
  await expect(card.getByText(t.admins.stateDisabled)).toBeVisible();
  await good("admins-disabled");
  await omar.reload();
  await expect(omar.getByRole("heading", { name: t.signIn.title })).toBeVisible();
  await device.close();

  await page.goto("/settings/audit-log");
  await expect(page.getByText(t.audit.action.admin.created).first()).toBeVisible();
  await page.getByLabel(t.field.search, { exact: true }).fill("nobody has this name");
  await page.keyboard.press("Enter");
  await expect(page.getByText(t.audit.nothingFound, { exact: true })).toBeVisible();
});

test("colors: light and dark", async ({ page, t }) => {
  await page.goto("/account");
  for (const theme of ["dark", "light"] as const) {
    await page.getByLabel(t.field.theme, { exact: true }).selectOption(theme);
    await page.locator("form").first().getByRole("button", { name: t.common.save }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  }
  await page.getByLabel(t.field.theme, { exact: true }).selectOption("system");
  await page.locator("form").first().getByRole("button", { name: t.common.save }).click();
  await expect(page.getByText(t.common.saved).first()).toBeVisible();
});

test("the server is unreachable: a plain sentence, not an empty page", async ({ page, t }) => {
  await page.goto("/settings/organization");
  await expect(page.getByLabel(t.field.organizationName, { exact: true })).toBeVisible();
  await page.route("**/api/**", (route) => route.abort());
  await page.getByRole("button", { name: t.common.save }).click();
  await expect(page.getByRole("alert")).toContainText(t.errors.offline.title);
});
