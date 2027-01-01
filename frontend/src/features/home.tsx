import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useMay, useMe } from "../app/me";
import { Card, ErrorBox, Loading, PageHeader, State } from "../components/basics";
import { useTitle } from "../components/shell";
import { api, type Check, type Health } from "../lib/api";
import { useFormat } from "../lib/format";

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
      <div className="grid gap-4 lg:grid-cols-2">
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
