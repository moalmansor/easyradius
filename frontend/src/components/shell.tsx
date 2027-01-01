import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  ChartColumn,
  CircleHelp,
  Ellipsis,
  House,
  LifeBuoy,
  LogOut,
  type LucideIcon,
  Router,
  Settings,
  Ticket,
  UserRound,
  Users,
  Wifi,
} from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, useLocation, useNavigate } from "react-router";
import { chosenBeforeSignIn, useMay, useMe } from "../app/me";
import { api, type Me } from "../lib/api";
import { LANGUAGES, type Language, setLanguage } from "../lib/i18n";
import { Modal } from "./overlays";
import { Search } from "./search";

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

/** The end of the address, and the help text that belongs to it. */
const HELP_PAGES: [RegExp, string][] = [
  [/\/settings\/([a-z-]+)$/, "$1"],
  [/\/users\/(import|year-change)$/, "$1"],
  [/\/plans\/calendar$/, "calendar"],
  [/\/sessions\/history$/, "history"],
  [/\/devices\/new$/, "device_new"],
  [/\/server-down$/, "server_down"],
  [/\/tools\/test$/, "test"],
  [/\/help\/limits$|^\/tools$/, "tools"],
  [/^\/(users|plans|devices)\/.+$/, "$1_one"],
  [/^\/(users|plans|devices|sessions|reports|guests|setup|account|settings)(\/.*)?$/, "$1"],
];

function helpKey(path: string): string {
  for (const [pattern, key] of HELP_PAGES) {
    const found = pattern.exec(path);
    if (found) return key.replace("$1", found[1] ?? "").replaceAll("-", "_");
  }
  return "home";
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

interface Place {
  to: string;
  icon: LucideIcon;
  label: string;
  /** Has its own button at the bottom of a phone. */
  phone?: boolean;
}

function usePlaces(): Place[] {
  const { t } = useTranslation();
  const settings = useMay("audit.view");
  return [
    { to: "/", icon: House, label: t("menu.home"), phone: true },
    { to: "/users", icon: Users, label: t("menu.users"), phone: true },
    { to: "/plans", icon: BookOpen, label: t("menu.plans") },
    { to: "/sessions", icon: Wifi, label: t("menu.live"), phone: true },
    { to: "/devices", icon: Router, label: t("menu.devices") },
    { to: "/guests/vouchers", icon: Ticket, label: t("menu.guests") },
    { to: "/reports", icon: ChartColumn, label: t("menu.reports") },
    { to: "/tools", icon: LifeBuoy, label: t("menu.tools") },
    ...(settings ? [{ to: "/settings", icon: Settings, label: t("menu.settings") }] : []),
  ];
}

const look = (item: string, active: boolean) =>
  `${item} ${active ? "bg-primary/12 font-semibold text-primary" : "text-text hover:bg-background"}`;

function PlaceLink({ place, item, onClick }: { place: Place; item: string; onClick?: () => void }) {
  const Icon = place.icon;
  return (
    <NavLink
      to={place.to}
      end={place.to === "/"}
      onClick={onClick}
      className={({ isActive }) => look(item, isActive)}
    >
      <Icon aria-hidden className="size-5 shrink-0" />
      {place.label}
    </NavLink>
  );
}

const ROW = "flex min-h-11 items-center gap-3 rounded-control px-4";
const TAB = "flex min-h-14 flex-1 flex-col items-center justify-center text-sm";

function SideMenu() {
  const { t } = useTranslation();
  return (
    <nav
      aria-label={t("menu.title")}
      className="fixed inset-y-0 start-0 top-16 w-62 space-y-1 border-e bg-surface p-3 max-lg:hidden"
    >
      {usePlaces().map((place) => (
        <PlaceLink key={place.to} place={place} item={ROW} />
      ))}
    </nav>
  );
}

/** On phones: the three most used places, and the others behind “More”. */
function BottomMenu() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  const places = usePlaces();
  const others = places.filter((place) => !place.phone);
  return (
    <nav
      aria-label={t("menu.title")}
      className="fixed inset-x-0 bottom-0 z-20 flex border-t bg-surface lg:hidden"
    >
      {places
        .filter((place) => place.phone)
        .map((place) => (
          <PlaceLink key={place.to} place={place} item={TAB} />
        ))}
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={look(
          TAB,
          others.some((place) => pathname.startsWith(place.to)),
        )}
      >
        <Ellipsis aria-hidden className="size-5" />
        {t("menu.more")}
      </button>
      <Modal open={open} title={t("menu.more")} onClose={() => setOpen(false)}>
        <div className="space-y-1">
          {others.map((place) => (
            <PlaceLink key={place.to} place={place} item={ROW} onClick={() => setOpen(false)} />
          ))}
        </div>
      </Modal>
    </nav>
  );
}

/** During the setup there is no menu, only the way out. */
export function WizardShell({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-20 flex h-16 items-center gap-2 border-b bg-surface px-4">
        <Logo />
        <div className="flex-1" />
        <LanguageSwitch signedIn />
        <PageHelp />
      </header>
      <main className="px-4 pt-6 pb-10">
        {children}
        <p className="mx-auto mt-6 max-w-200">
          <Link
            to="/"
            className="inline-flex min-h-11 items-center text-primary underline underline-offset-4"
          >
            {t("wizard.close")}
          </Link>
        </p>
      </main>
    </div>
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
        {!me.must_set_two_factor && <Search />}
        <LanguageSwitch signedIn />
        <PageHelp />
        <AccountMenu />
      </header>
      {!me.must_set_two_factor && (
        <>
          <SideMenu />
          <BottomMenu />
        </>
      )}
      <main id="main" className={`px-4 pt-6 pb-24 lg:pb-10 ${me.must_set_two_factor ? "" : "lg:ms-62"}`}>
        <div className="mx-auto max-w-300">{children}</div>
      </main>
    </div>
  );
}
