import { defineConfig, devices } from "@playwright/test";

/** Runs against a real server (docker compose), never against made-up data. */
const shared = { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } };
const phone = { ...devices["Pixel 7"] };

export default defineConfig({
  testDir: "tests",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  workers: 4,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "line",
  use: {
    baseURL: process.env.ER_URL ?? "https://127.0.0.1",
    ignoreHTTPSErrors: true, // the certificate is self-made; the installer tests check its fingerprint
    screenshot: "only-on-failure",
    actionTimeout: 15_000, // one click or one field; so a longer test still notices at once if something hangs
    launchOptions: process.env.ER_CHROMIUM ? { executablePath: process.env.ER_CHROMIUM } : {},
  },
  projects: [
    { name: "first-start", testMatch: "first-start.ts", use: shared },
    { name: "en-desktop-light", dependencies: ["first-start"], use: { ...shared, colorScheme: "light" } },
    { name: "ar-desktop-dark", dependencies: ["first-start"], use: { ...shared, colorScheme: "dark" } },
    { name: "en-phone-dark", dependencies: ["first-start"], use: { ...phone, colorScheme: "dark" } },
    { name: "ar-phone-light", dependencies: ["first-start"], use: { ...phone, colorScheme: "light" } },
    ...(process.env.ER_ALL_BROWSERS
      ? [
          { name: "ar-firefox", dependencies: ["first-start"], use: { ...devices["Desktop Firefox"] } },
          { name: "en-iphone", dependencies: ["first-start"], use: { ...devices["iPhone 15"] } },
        ]
      : []),
  ],
});
