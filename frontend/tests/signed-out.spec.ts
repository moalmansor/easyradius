import { emailOf, expect, test } from "./tools";

test("sign-in page, wrong password, and back to where I was", async ({ page, t, good }, info) => {
  await page.goto("/settings/organization");
  await expect(page.getByRole("heading", { name: t.signIn.title })).toBeVisible();
  await good("login");
  await page.getByLabel(t.field.email, { exact: true }).fill(emailOf(info.project.name));
  await page.getByLabel(t.field.password, { exact: true }).fill("not the password");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toBeVisible();
  await good("login-wrong");
  await page.getByLabel(t.field.password, { exact: true }).fill("blue-window-river-42");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: t.settings.organization.title })).toBeVisible();
});

test("changing the language keeps what I typed", async ({ page, language, t }) => {
  await page.goto("/login");
  await page.getByLabel(t.field.email, { exact: true }).fill("half@way");
  await page.getByRole("button", { name: language === "ar" ? "English" : "العربية" }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", language === "ar" ? "ltr" : "rtl");
  await expect(page.locator("input[name=email]")).toHaveValue("half@way");
});

test("forgotten password", async ({ page, t, good }) => {
  await page.goto("/login");
  await page.getByRole("link", { name: t.signIn.forgot }).click();
  await good("forgot-password");
  await page.getByLabel(t.field.email, { exact: true }).fill("nobody@example.com");
  await page.getByRole("button", { name: t.forgot.button }).click();
  await expect(page.getByText(t.forgot.sent)).toBeVisible();
});

test("a link that does not work says what to do", async ({ page, t, good }) => {
  await page.goto("/reset-password#this-is-not-a-real-token-at-all");
  await expect(page.getByRole("heading", { name: t.newPassword.badLink })).toBeVisible();
  await expect(page).toHaveURL(/reset-password$/); // the secret part is gone from the address bar
  await good("bad-link");
});

test("help opens with the keyboard", async ({ page, t }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: t.common.whatIsThis.replace("{{label}}", t.field.email) }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toContainText("mona@example.com");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
