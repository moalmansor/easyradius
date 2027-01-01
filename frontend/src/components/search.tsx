import { useQuery } from "@tanstack/react-query";
import { BookOpen, Search as Glass, Router, Ticket, UserRound, Wifi } from "lucide-react";
import { useDeferredValue, useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { api } from "../lib/api";
import { ErrorBox, State } from "./basics";
import { Modal } from "./overlays";

interface Found {
  kind: "user" | "voucher" | "device" | "plan" | "session";
  id: string | null;
  title: string;
  detail: string | null;
  online: boolean;
}
const ICONS = { user: UserRound, voucher: Ticket, device: Router, plan: BookOpen, session: Wifi };
const target = ({ kind, id, title }: Found) =>
  ({
    user: `/users/${id}`,
    voucher: `/guests/vouchers?q=${encodeURIComponent(title)}`,
    device: `/devices/${id}`,
    plan: `/plans/${id}`,
    session: id ? `/users/${id}` : null,
  })[kind];

/** One search for people, codes, routers, plans and who is online with an address. */
export function Search() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === "k" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={t("search.title")}
        className="inline-flex h-11 min-w-11 items-center justify-center gap-2 text-muted hover:text-primary md:w-72 md:justify-start md:rounded-control md:border md:border-control md:px-3"
      >
        <Glass aria-hidden className="size-5" />
        <span className="max-md:hidden">{t("search.title")}</span>
      </button>
      <Modal open={open} title={t("search.title")} onClose={() => setOpen(false)}>
        <Box close={() => setOpen(false)} />
      </Modal>
    </>
  );
}

function Box({ close }: { close: () => void }) {
  const { t } = useTranslation();
  const id = useId();
  const [typed, setTyped] = useState("");
  const wanted = useDeferredValue(typed.trim());
  const found = useQuery({
    queryKey: ["search", wanted],
    queryFn: () => api<Found[]>("GET", `/search?q=${encodeURIComponent(wanted)}`),
    enabled: wanted.length > 1,
    placeholderData: (before) => before,
  });
  return (
    <div className="space-y-4">
      <label htmlFor={id} className="block text-muted">
        {t("search.text")}
      </label>
      <input
        id={id}
        type="search"
        dir="auto"
        autoComplete="off"
        // biome-ignore lint/a11y/noAutofocus: the person opened the search to type
        autoFocus
        maxLength={100}
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        className="min-h-11 w-full rounded-control border border-control bg-surface px-3"
      />
      <ErrorBox error={found.error} />
      <div role="status">
        {wanted.length > 1 && found.data?.length === 0 && <p className="text-muted">{t("search.nothing")}</p>}
      </div>
      {wanted.length > 1 && found.data && (
        <ul className="divide-y">
          {found.data.map((item) => {
            const Icon = ICONS[item.kind];
            const to = target(item);
            const body = (
              <>
                <Icon aria-hidden className="size-5 shrink-0 text-muted" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-semibold">
                    <bdi>{item.title}</bdi>
                  </span>
                  <span className="block truncate text-sm text-muted">
                    {t(`search.kind.${item.kind}`)}
                    {item.detail && (
                      <>
                        {" · "}
                        <bdi>{item.detail}</bdi>
                      </>
                    )}
                  </span>
                </span>
                {item.online && <State state="ok">{t("users.online")}</State>}
              </>
            );
            const look = "flex min-h-14 items-center gap-3 py-2";
            return (
              <li key={`${item.kind} ${item.id} ${item.title} ${item.detail}`}>
                {to ? (
                  <Link to={to} onClick={close} className={`${look} hover:bg-background`}>
                    {body}
                  </Link>
                ) : (
                  <div className={look}>{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {wanted.length > 1 && (
        <Link
          to={`/sessions/history?q=${encodeURIComponent(wanted)}&days=`}
          onClick={close}
          className="inline-flex min-h-11 items-center text-primary underline underline-offset-4"
        >
          {t("search.history")}
        </Link>
      )}
    </div>
  );
}
