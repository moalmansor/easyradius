import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { api, rememberCsrf } from "../lib/api";
import { setLanguage } from "../lib/i18n";
import { ErrorBox } from "./basics";
import { Overlays, useChange, useHelpers } from "./overlays";

afterEach(() => vi.unstubAllGlobals());

function answers(...list: [number, unknown][]) {
  const calls: [string, RequestInit][] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push([url, init]);
    const [status, body] = list.shift() ?? [500, null];
    return new Response(JSON.stringify(body), { status });
  });
  return calls;
}
const again = { code: "password_again", title: "Again", how_to_fix: "Type it." };
const show = (node: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Overlays>{node}</Overlays>
    </QueryClientProvider>,
  );

function Delete() {
  const { confirm } = useHelpers();
  const remove = useChange({ run: () => api("DELETE", "/thing"), done: "Gone" });
  const ask = async () => {
    if (await confirm({ title: "Delete it?", text: "It is gone for good.", button: "Delete it" }))
      remove.mutate(undefined);
  };
  return (
    <>
      <button type="button" onClick={ask}>
        start
      </button>
      <ErrorBox error={remove.error} />
    </>
  );
}

test("asks first, then for the password, then does it once more", async () => {
  rememberCsrf("token");
  const calls = answers([403, again], [200, { ok: true }], [200, { ok: true }]);
  show(<Delete />);
  await userEvent.click(screen.getByText("start"));
  expect(calls).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Delete it" }));
  await userEvent.type(await screen.findByLabelText("Your password"), "secret words here{Enter}");
  expect(await screen.findByText("Gone")).toBeInTheDocument();
  expect(calls.map(([url]) => url)).toEqual([
    "/api/v1/thing",
    "/api/v1/auth/confirm-password",
    "/api/v1/thing",
  ]);
  expect(new Headers(calls[0]?.[1].headers).get("X-CSRF-Token")).toBe("token");
});

test("closing the question changes nothing and is not an error", async () => {
  const calls = answers([403, again]);
  show(<Delete />);
  await userEvent.click(screen.getByText("start"));
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(calls).toHaveLength(0);
  await userEvent.click(screen.getByText("start"));
  await userEvent.click(screen.getByRole("button", { name: "Delete it" }));
  await screen.findByLabelText("Your password");
  await userEvent.keyboard("{Escape}");
  expect(calls).toHaveLength(1);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("an answer that is not ours becomes a plain sentence", async () => {
  await setLanguage("ar");
  vi.stubGlobal("fetch", async () => new Response("<html>502</html>", { status: 502 }));
  const error = await api("GET", "/x").catch((found) => found);
  render(<ErrorBox error={error} />);
  expect(screen.getByRole("alert")).toHaveTextContent("الخادم لا يجيب كما ينبغي.");
  await setLanguage("en");
});
