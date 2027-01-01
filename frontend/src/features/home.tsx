import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useMay, useMe } from "../app/me";
import { Button, Card, ErrorBox, LINKS, Loading, Ltr, Notice, PageHeader, State } from "../components/basics";
import { useGet } from "../components/lists";
import { useChange } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Check, type Health } from "../lib/api";
import { useFormat } from "../lib/format";
import { UnknownDevices } from "./devices";
import { useWizard } from "./wizard";

/** Morning, afternoon or evening where the organization is. */
export function partOfDay(now: Date, timeZone: string): "morning" | "day" | "evening" {
  const hour = Number(
    new Intl.DateTimeFormat("en", { hour: "numeric", hourCycle: "h23", timeZone }).format(now),
  );
  return hour >= 4 && hour < 12 ? "morning" : hour >= 12 && hour < 17 ? "day" : "evening";
}

function useCheckText() {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  return (check: Check) => {
    const d = check.detail;
    const specific = d.reason ? `health.${check.key}.${d.reason}` : "";
    const key = i18n.exists(specific) ? specific : `health.${check.key}.${check.status}`;
    return t(i18n.exists(key) ? key : "health.unknown", {
      percent: typeof d.percent === "number" ? format.number(d.percent) : "",
      free: typeof d.free_bytes === "number" ? format.bytes(d.free_bytes) : "",
      size: typeof d.bytes === "number" ? format.bytes(d.bytes) : "",
      version: d.version ? `\u2066${d.version}\u2069` : "",
      until: typeof d.valid_until === "string" ? format.date(d.valid_until) : "",
      names: Array.isArray(d.stopped) ? `\u2066${d.stopped.join(", ")}\u2069` : "",
    });
  };
}

function Tile({ to, name, value }: { to: string | null; name: string; value: string }) {
  const look = "block h-full rounded-card border bg-surface p-5";
  const body = (
    <>
      <span className="block text-sm text-muted">{name}</span>
      <span className="block text-2xl font-semibold">
        <bdi>{value}</bdi>
      </span>
    </>
  );
  return to ? (
    <Link to={to} className={`${look} hover:border-primary`}>
      {body}
    </Link>
  ) : (
    <div className={look}>{body}</div>
  );
}

interface Numbers {
  users: number;
  online: number;
  failed_today: number;
  routers: number;
  routers_online: number;
}

function NumbersRow() {
  const { t } = useTranslation();
  const format = useFormat();
  const numbers = useGet<Numbers>(["dashboard"], "/dashboard", { every: 30_000 });
  const data = numbers.data;
  const tiles = [
    ["online", "/users?status=online", data && format.number(data.online)],
    ["users", "/users", data && format.number(data.users)],
    ["failed", null, data && format.number(data.failed_today)],
    ["routers", "/devices", data && `${format.number(data.routers_online)} / ${format.number(data.routers)}`],
  ] as const;
  if (numbers.isError) return <ErrorBox error={numbers.error} again={numbers.refetch} />;
  return (
    <ul className="mb-4 grid grid-cols-2 gap-4 lg:grid-cols-4">
      {tiles.map(([key, to, value]) => (
        <li key={key}>
          <Tile to={to} name={t(`home.numbers.${key}`)} value={value ?? "–"} />
        </li>
      ))}
    </ul>
  );
}

function ContinueSetup() {
  const { t } = useTranslation();
  const wizard = useWizard();
  if (!wizard.data || wizard.data.finished) return null;
  return (
    <div className="mb-4">
      <Notice title={t("home.setup.title")}>
        <p>{t("home.setup.text")}</p>
        <Link to="/setup/start" className={`${LINKS.primary} mt-3`}>
          {t("home.setup.button")}
        </Link>
      </Notice>
    </div>
  );
}

interface Alert {
  id: string;
  key: string;
  severity: string;
  detail: Record<string, unknown>;
  opened_at: string;
}

function Alerts() {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const may = useMay("tools.use");
  const alerts = useGet<Alert[]>(["alerts"], "/alerts", { every: 30_000 });
  const close = useChange({ run: (id: string) => api("POST", `/alerts/${id}/resolve`), refresh: ["alerts"] });
  const known = alerts.data?.filter((alert) => i18n.exists(`alerts.${alert.key}.title`)) ?? [];
  if (!known.length) return null;
  return (
    <ul className="mb-4 space-y-3">
      {known.slice(0, 5).map((alert) => (
        <li key={alert.id}>
          <Notice state="warning" title={t(`alerts.${alert.key}.title`)}>
            <p>
              {t(`alerts.${alert.key}.text`, {
                name: `\u2068${alert.detail.username ?? ""}\u2069`,
                when: format.ago(alert.opened_at),
              })}
            </p>
            {may && (
              <Button className="mt-3" busy={close.isPending} onClick={() => close.mutate(alert.id)}>
                {t("alerts.close")}
              </Button>
            )}
          </Notice>
        </li>
      ))}
    </ul>
  );
}

const PLACES = {
  device: "/devices/new",
  user: "/users?new",
  test: "/tools/test",
  vouchers: "/guests/vouchers",
  backups: null,
};

/** Ticks itself off from what is really there. Disappears when nothing is left. */
function GettingStarted() {
  const { t } = useTranslation();
  const format = useFormat();
  const manage = useMay("settings.manage");
  const list = useGet<{ item: keyof typeof PLACES; status: "open" | "done" | "dismissed" }[]>(
    ["checklist"],
    "/checklist",
    { every: 30_000 },
  );
  const hide = useChange({
    run: (item: string) => api("PUT", `/checklist/${item}`, { dismissed: true }),
    refresh: ["checklist"],
  });
  const items = list.data?.filter((entry) => entry.status !== "dismissed") ?? [];
  const done = items.filter((entry) => entry.status === "done").length;
  if (!items.length || done === items.length) return null;
  return (
    <Card title={`${t("home.start.title")} · ${format.number(done)} / ${format.number(items.length)}`}>
      <ul className="space-y-2">
        {items.map(({ item, status }) => {
          const to = PLACES[item];
          return (
            <li key={item} className="flex min-h-11 flex-wrap items-center justify-between gap-x-4">
              <State state={status === "done" ? "ok" : "unknown"}>
                {status === "done" || !to ? (
                  <span className="text-text">{t(`home.start.${item}`)}</span>
                ) : (
                  <Link to={to} className="text-primary underline underline-offset-4">
                    {t(`home.start.${item}`)}
                  </Link>
                )}
                <span className="sr-only"> ({t(status === "done" ? "common.done" : "home.start.open")})</span>
                {status !== "done" && item === "backups" && (
                  <span className="block text-sm text-muted">
                    {t("home.start.backupsText")} <Ltr mono>sudo easyradius backup</Ltr>
                  </span>
                )}
              </State>
              {manage && status === "open" && (
                <Button look="quiet" busy={hide.isPending} onClick={() => hide.mutate(item)}>
                  {t("home.start.hide")}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

export function HomePage() {
  const { t } = useTranslation();
  const me = useMe();
  const format = useFormat();
  const describe = useCheckText();
  const manage = useMay("settings.manage");
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("GET", "/health", undefined, { background: true }),
    refetchInterval: 30_000,
  });
  useTitle(t("menu.home"));
  const newest = health.data?.checks
    .map((c) => c.checked_at)
    .sort()
    .at(-1);
  return (
    <>
      <PageHeader
        title={t(`home.${partOfDay(new Date(), me.organization.time_zone)}`, { name: me.name })}
        text={health.data ? t(`home.status.${health.data.status}`) : undefined}
      />
      {manage && <ContinueSetup />}
      <UnknownDevices />
      <Alerts />
      <NumbersRow />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <GettingStarted />
        <Card title={t("home.health")}>
          {health.isPending && <Loading />}
          {health.isError && <ErrorBox error={health.error} again={() => health.refetch()} />}
          {health.data && (
            <>
              <ul className="space-y-3">
                {health.data.checks.map((check) => (
                  <li key={check.key}>
                    <State state={health.data.status === "unknown" ? "unknown" : check.status}>
                      <strong className="font-semibold">{t(`health.${check.key}.name`)}</strong>
                      <span className="block text-sm text-text">{describe(check)}</span>
                    </State>
                  </li>
                ))}
              </ul>
              <p className="mt-4 text-sm text-muted">
                {newest ? t("home.checked", { when: format.ago(newest) }) : t("home.notChecked")}
              </p>
            </>
          )}
        </Card>
        <Card title={t("home.protect")}>
          <ul className="space-y-4">
            <li>
              <State state={me.two_factor ? "ok" : "warning"}>
                {t(me.two_factor ? "home.twoFactorOn" : "home.twoFactorOff")}
              </State>
              {!me.two_factor && (
                <Link to="/account" className="ms-6.5 flex min-h-11 items-center text-primary underline">
                  {t("account.twoFactor.turnOn")}
                </Link>
              )}
            </li>
            {manage && (
              <li>
                <Link to="/settings/admins" className="flex min-h-11 items-center text-primary underline">
                  {t("home.addAdmin")}
                </Link>
              </li>
            )}
          </ul>
        </Card>
      </div>
    </>
  );
}
