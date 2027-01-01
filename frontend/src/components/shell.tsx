import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleHelp, House, LogOut, Settings, UserRound } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, useLocation, useNavigate } from "react-router";
import { chosenBeforeSignIn, useMay, useMe } from "../app/me";
import { api, type Me } from "../lib/api";
import { LANGUAGES, type Language, setLanguage } from "../lib/i18n";
import { Modal } from "./overlays";

export function LanguageSwitch({ signedIn }: { signedIn?: boolean }) {
  const { i18n, t } = useTranslation();
  const queries = useQueryClient();
  const choose = (language: Language) => {
    void setLanguage(language);
    if (!signedIn) {
      chosenBeforeSignIn.language = language;
      return;
    }
    queries.setQueryData<Me>(["me"], (me) => me && { ...me, language });
    void api("PATCH", "/me", { language }).catch(() => {}); // The page itself has changed already.
  };
  return (
    <fieldset
      aria-label={t("common.language")}
      className="flex shrink-0 items-center rounded-control border border-control"
    >
      {(Object.keys(LANGUAGES) as Language[]).map((code) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={i18n.language === code}
          onClick={() => choose(code)}
          className={`min-h-11 px-3 first:border-e ${i18n.language === code ? "font-semibold text-primary underline decoration-2 underline-offset-4" : "text-text"}`}
        >
          {LANGUAGES[code]}
        </button>
      ))}
    </fieldset>
  );
}

function Logo() {
  return (
    <Link to="/" className="flex shrink-0 items-center gap-2 text-lg font-semibold">
      <img src="/icon.svg" alt="" className="size-8" />
      <span className="max-sm:sr-only">EasyRADIUS</span>
    </Link>
  );
}

/** Pages for people who are not signed in. */
export function PlainPage({
  title,
  text,
  children,
}: {
  title: string;
  text?: ReactNode;
  children: ReactNode;
}) {
  useTitle(title);
  return (
    <div className="min-h-dvh">
      <header className="flex items-center justify-between gap-4 border-b bg-surface px-4 py-2">
        <Logo />
        <LanguageSwitch />
      </header>
      <main className="mx-auto max-w-lg px-4 py-10">
        <h1 className="text-[1.75rem] leading-9 font-semibold">{title}</h1>
        {text && <p className="mt-1 text-muted">{text}</p>}
        <div className="mt-6">{children}</div>
      </main>
    </div>
  );
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · EasyRADIUS`;
  }, [title]);
}

const HELP_PAGES = ["organization", "admins", "security", "email", "web-certificate", "audit-log"];

function helpKey(path: string): string {
  const last = path.split("/").filter(Boolean).at(-1) ?? "home";
  if (HELP_PAGES.includes(last)) return last.replace("-", "_");
  return last === "account" || last === "settings" ? last : "home";
}

function PageHelp() {
  const { t } = useTranslation(["ui", "help"]);
  const [open, setOpen] = useState(false);
  const key = helpKey(useLocation().pathname);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={t("common.pageHelp")}
        className="inline-flex size-11 items-center justify-center text-muted hover:text-primary"
      >
        <CircleHelp aria-hidden className="size-6" />
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title={t(`help:pages.${key}.title`)}>
        <div className="space-y-4">
          {t(`help:pages.${key}.text`)
            .split("\n")
            .map((line) => (
              <p key={line}>{line}</p>
            ))}
        </div>
      </Modal>
    </>
  );
}

function AccountMenu() {
  const { t } = useTranslation();
  const me = useMe();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const leave = useMutation({
    mutationFn: () => api("POST", "/auth/logout", {}),
    onSettled: () => {
      queries.clear();
      navigate("/login");
    },
  });
  const item =
    "flex min-h-11 cursor-pointer items-center gap-3 rounded-control px-3 outline-none data-highlighted:bg-background";
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger className="inline-flex min-h-11 min-w-11 items-center justify-center gap-2 px-2">
        <UserRound aria-hidden className="size-5" />
        <span className="max-w-32 truncate max-md:sr-only">{me.name}</span>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          collisionPadding={12}
          className="z-30 min-w-56 rounded-card border border-control bg-surface p-2 shadow-lg"
        >
          <DropdownMenu.Item className={item} onSelect={() => navigate("/account")}>
            <UserRound aria-hidden className="size-5" />
            {t("menu.account")}
          </DropdownMenu.Item>
          <DropdownMenu.Item className={item} onSelect={() => leave.mutate()}>
            <LogOut aria-hidden className="size-5 rtl:-scale-x-100" />
            {t("menu.signOut")}
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

function Menu({ className, item }: { className: string; item: string }) {
  const { t } = useTranslation();
  const settings = useMay("audit.view");
  const places = [
    { to: "/", icon: House, label: t("menu.home"), show: true },
    { to: "/settings", icon: Settings, label: t("menu.settings"), show: settings },
    { to: "/account", icon: UserRound, label: t("menu.account"), show: true },
  ];
  return (
    <nav aria-label={t("menu.title")} className={className}>
      {places
        .filter((place) => place.show)
        .map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            className={({ isActive }) =>
              `${item} ${isActive ? "bg-primary/12 font-semibold text-primary" : "text-text hover:bg-background"}`
            }
          >
            <Icon aria-hidden className="size-5 shrink-0" />
            {label}
          </NavLink>
        ))}
    </nav>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const me = useMe();
  const { pathname } = useLocation();
  const first = useRef(true);
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs for each new page
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo(0, 0);
    document.getElementById("page-title")?.focus({ preventScroll: true });
  }, [pathname]);
  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="sr-only z-50 bg-surface p-3 focus:not-sr-only focus:fixed focus:start-2 focus:top-2"
      >
        {t("common.skip")}
      </a>
      <header className="sticky top-0 z-20 flex h-16 items-center gap-2 border-b bg-surface px-4">
        <Logo />
        <div className="flex-1" />
        <LanguageSwitch signedIn />
        <PageHelp />
        <AccountMenu />
      </header>
      {!me.must_set_two_factor && (
        <>
          <Menu
            className="fixed inset-y-0 start-0 top-16 w-62 space-y-1 border-e bg-surface p-3 max-lg:hidden"
            item="flex min-h-11 items-center gap-3 rounded-control px-4"
          />
          <Menu
            className="fixed inset-x-0 bottom-0 z-20 flex border-t bg-surface lg:hidden"
            item="flex min-h-14 flex-1 flex-col items-center justify-center text-sm"
          />
        </>
      )}
      <main id="main" className={`px-4 pt-6 pb-24 lg:pb-10 ${me.must_set_two_factor ? "" : "lg:ms-62"}`}>
        <div className="mx-auto max-w-300">{children}</div>
      </main>
    </div>
  );
}
