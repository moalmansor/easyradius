import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { check, command, emailOf, expect, PASSWORD, PROJECTS, stateOf, test, WORDS } from "./tools";

/** The very first visit: the page asks for the code of the installer, then the first admin exists. */
test("the first admin, and one more admin for each browser", async ({ page, playwright, baseURL }) => {
  const words = WORDS.en;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: words.setup.title })).toBeVisible();
  await check(page, "en", "setup-en-desktop-light");
  await page.getByRole("button", { name: "العربية" }).click();
  await check(page, "ar", "setup-ar-desktop-light");
  await page.getByRole("button", { name: "English" }).click();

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
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Mona");

  // The page now belongs to its owner: nobody can claim it a second time.
  await page.goto("/setup");
  await expect(page).toHaveURL(/\/login$|\/$/);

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
