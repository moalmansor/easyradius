import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { check, command, emailOf, expect, PASSWORD, PROJECTS, stateOf, test, WORDS } from "./tools";

/** The very first visit: the code of the installer, the first admin, and the whole setup until a login works. */
test("the setup, and one more admin for each browser", async ({ page, playwright, baseURL }) => {
  const words = WORDS.en;
  test.setTimeout(180_000);
  /** Each step of the setup is checked in both languages. */
  const both = async (name: string) => {
    await check(page, "en", `wizard-${name}-en`);
    await page.getByRole("button", { name: "العربية", exact: true }).click();
    await check(page, "ar", `wizard-${name}-ar`);
    await page.getByRole("button", { name: "English", exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
  };
  const next = () => page.getByRole("button", { name: words.common.continue, exact: true }).first().click();
  const step = (name: "organization" | "users" | "connections" | "router" | "plan" | "test" | "summary") =>
    expect(page.getByRole("heading", { level: 1, name: words.wizard[name].title })).toBeVisible();

  await page.goto("/");
  await expect(page.getByRole("heading", { name: words.setup.title })).toBeVisible();
  await page.getByRole("radio", { name: "العربية" }).check();
  await check(page, "ar", "wizard-welcome-ar");
  await page.getByRole("radio", { name: "English" }).check();
  await check(page, "en", "wizard-welcome-en");
  await page.getByRole("button", { name: words.wizard.welcome.start }).click();
  await both("account");

  const fill = async (code: string) => {
    await page.getByLabel(words.field.setupCode, { exact: true }).fill(code);
    await page.getByLabel(words.field.yourName, { exact: true }).fill("Mona");
    await page.getByLabel(words.field.email, { exact: true }).fill("mona@example.com");
    await page.getByLabel(words.field.newPassword, { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: words.setup.button }).click();
  };
  await fill("aaaa-bbbb-cccc");
  await expect(page.locator("[aria-invalid=true]")).toHaveAttribute("name", "setup_code");
  await fill(command("setup-code"));

  await step("organization");
  await both("organization");
  await page.getByLabel(words.field.organizationName, { exact: true }).fill("Al Noor School");
  await next();
  await step("users");
  await both("users");
  await next();
  await step("connections");
  await page.getByRole("checkbox", { name: words.connections.secure_wifi.title }).check();
  await page.getByRole("checkbox", { name: words.connections.guest_page.title }).check();
  await both("connections");
  await next();

  // Closed in the middle: the home page leads back to the same step.
  await step("router");
  await page.getByRole("link", { name: words.wizard.close }).click();
  await expect(page.getByText(words.home.setup.title)).toBeVisible();
  await page.getByRole("link", { name: words.home.setup.button }).click();
  await step("router");
  await both("router");
  await page.getByRole("radio", { name: "MikroTik" }).check();
  await page.getByLabel(words.field.name, { exact: true }).fill("Reception");
  await page.getByLabel(words.devices.address, { exact: true }).fill("192.168.88.1");
  await next();
  await expect(page.getByRole("button", { name: words.check.button })).toBeVisible();
  await expect(page.getByText("/radius add address=")).toBeVisible();
  await both("router-steps");
  await next();
  await step("plan");
  await page.getByRole("radio", { name: words.plans.templates.students }).check();
  await expect(page.getByLabel(words.plans.name, { exact: true })).toHaveValue("Students");
  await page.getByRole("radio", { name: words.plans.templates.staff }).check();
  await both("plan");
  await page.getByRole("button", { name: words.plans.create }).click();
  await step("test");
  await page.getByLabel(words.field.userName, { exact: true }).fill("sara");
  await both("test-person");
  await page.getByLabel(words.field.userName, { exact: true }).fill("sara");
  await page.getByRole("button", { name: words.users.add, exact: true }).click();
  const made = page.getByText(new RegExp(`${words.field.password}: `));
  const secret = (await made.innerText()).split(`${words.field.password}: `)[1]?.trim() as string;
  expect(secret.length).toBeGreaterThan(9);
  await page.getByLabel(words.field.password, { exact: true }).fill(`${secret}x`);
  await page.getByRole("button", { name: words.test.button }).click();
  await expect(page.getByText(words.reason.wrong_password.title)).toBeVisible();
  await page.getByLabel(words.field.password, { exact: true }).fill(secret);
  await page.getByRole("button", { name: words.test.button }).click();
  await expect(page.getByText(words.test.works)).toBeVisible();
  await both("test-works");
  await next();
  await step("summary");
  await page.getByRole("button", { name: words.wizard.finish }).click();
  await expect(page.getByText(words.wizard.tests.logins.name)).toBeVisible();
  await both("summary");
  await page.getByRole("link", { name: words.wizard.toHome }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Mona");
  await expect(page.getByText(words.home.setup.title)).toHaveCount(0);

  // The page now belongs to its owner: nobody can claim it a second time.
  await page.goto("/setup");
  await expect(page).toHaveURL(/\/setup\/summary$/);

  const api = page.context().request;
  const { csrf } = await (await api.get("/api/v1/me")).json();
  for (const project of PROJECTS) {
    const made = await api.post("/api/v1/admins", {
      headers: { "X-CSRF-Token": csrf },
      data: {
        name: project.startsWith("ar") ? "منى" : "Mona",
        email: emailOf(project),
        role: "super_admin",
        language: project.slice(0, 2),
      },
    });
    expect(made.status()).toBe(201);
    const token = (await made.json()).link.split("#")[1];
    const other = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true });
    const done = await other.post("/api/v1/auth/reset-password", { data: { token, password: PASSWORD } });
    expect(done.ok()).toBe(true);
    const signedIn = await other.post("/api/v1/auth/login", {
      data: { email: emailOf(project), password: PASSWORD },
    });
    expect(signedIn.ok()).toBe(true);
    mkdirSync(dirname(stateOf(project)), { recursive: true });
    await other.storageState({ path: stateOf(project) });
  }
});
