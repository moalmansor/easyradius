import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Overlays } from "../components/overlays";
import type { Device } from "../lib/api";
import { setLanguage } from "../lib/i18n";
import { Instructions } from "./devices";

vi.mock("../app/me", () => ({
  useMay: () => true,
  useMe: () => ({ organization: { digits: "western", time_zone: "UTC" } }),
}));

const PASSWORD = "router-password-of-the-lobby";
const guide = () => ({
  brand: "MikroTik",
  password: PASSWORD,
  visible_seconds: 15 * 60,
  server_address: "192.0.2.1",
  sections: [
    {
      key: "wifi",
      intro: [],
      steps: [{ text: "Paste this", copy_values: [{ label: null, value: PASSWORD }] }],
      warnings: [],
      checked: null,
    },
  ],
});
const again = { code: "password_again", title: "Again", how_to_fix: "Type it." };
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const typePassword = async () => {
  fireEvent.change(screen.getByLabelText("Your password"), { target: { value: "my own words" } });
  fireEvent.submit(screen.getByLabelText("Your password").closest("form") as HTMLFormElement);
  await wait(50);
};

beforeEach(async () => {
  await setLanguage("en");
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("router passwords: asked once, visible for 15 minutes, then hidden", async () => {
  const calls: string[] = [];
  let typed = false;
  vi.stubGlobal("fetch", async (url: string) => {
    calls.push(url.replace(/\?.*/, ""));
    if (url.includes("confirm-password")) typed = true;
    const ok = typed;
    return new Response(JSON.stringify(ok ? (url.includes("guide") ? guide() : { ok: true }) : again), {
      status: ok ? 200 : 403,
    });
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Overlays>
        <Instructions device={{ id: "1", brand: "mikrotik", model: null } as unknown as Device} />
      </Overlays>
    </QueryClientProvider>,
  );
  await wait(50);

  // Closing the question shows a way back, not an error.
  fireEvent.click(screen.getByRole("button", { name: /close/i }));
  await wait(50);
  expect(screen.getByText("The setup instructions are hidden")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();

  fireEvent.click(screen.getByText("Show the instructions"));
  await wait(50);
  await typePassword();
  expect(document.body.innerHTML).toContain(PASSWORD);
  expect(
    screen.getByText(/^The router's password will be hidden at \W?\d+:\d\d\s[AP]M\W?$/),
  ).toBeInTheDocument();
  await wait(14 * 60_000);
  expect(document.body.innerHTML).toContain(PASSWORD);

  typed = false;
  await wait(60_000);
  expect(document.body.innerHTML).not.toContain(PASSWORD);
  expect(screen.getByText("The setup instructions are hidden")).toBeInTheDocument();
  const before = calls.length;
  await wait(60_000);
  expect(calls).toHaveLength(before); // it does not ask for the password by itself

  fireEvent.click(screen.getByText("Show the instructions"));
  await wait(50);
  expect(document.body.innerHTML).not.toContain(PASSWORD);
  await typePassword();
  expect(document.body.innerHTML).toContain(PASSWORD);
});
