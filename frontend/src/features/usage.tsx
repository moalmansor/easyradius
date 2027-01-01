import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Card, LINKS, Ltr, State } from "../components/basics";
import { BarChart, Meter } from "../components/chart";
import { Loaded, Table, useGet } from "../components/lists";
import { useFormat, useTime } from "../lib/format";
import { type Connection, LiveTable } from "./live";

interface Part {
  limit: number | null;
  used: number;
  extra: number;
  period: "day" | "week" | "month" | "total";
  ends: string | null;
}
export interface Usage {
  data: Part;
  time: Part;
  on_limit: "block" | "slow";
  state: "ok" | "data" | "time";
  days: { day: string; bytes_down: number; bytes_up: number; seconds: number }[];
}

export const useUsage = (id: string) =>
  useGet<Usage>(["user", id, "usage"], `/users/${id}/usage`, { every: 30_000 });

/** Data and time of this period, with what is left and when it starts again. */
export function UsageCards({ usage }: { usage: Usage }) {
  const { t } = useTranslation();
  const format = useFormat();
  const time = useTime();
  return (
    <div className="mb-4 grid gap-4 lg:grid-cols-2">
      {(["data", "time"] as const).map((kind) => {
        const part = usage[kind];
        const show = kind === "data" ? format.bytes : time;
        const title = t(`usage.${kind}.${part.period}`);
        if (part.limit === null)
          return (
            <Card key={kind} title={title}>
              <p>{t("usage.noLimit", { used: show(part.used) })}</p>
            </Card>
          );
        const full = part.used >= part.limit;
        return (
          <Card key={kind} title={title}>
            <p className="mb-2">{t("usage.of", { used: show(part.used), limit: show(part.limit) })}</p>
            <Meter value={part.used} max={part.limit} label={title} full={full} />
            {full && (
              <p className="mt-2">
                <State state="problem">{t(`usage.full.${usage.on_limit}`)}</State>
              </p>
            )}
            {part.extra > 0 && <p className="mt-2 text-sm">{t("usage.extra", { more: show(part.extra) })}</p>}
            <p className="mt-2 text-sm text-muted">
              {part.ends ? t("usage.again", { when: format.dateTime(part.ends) }) : t("usage.never")}
            </p>
          </Card>
        );
      })}
    </div>
  );
}

export function UsageDays({ usage }: { usage: Usage }) {
  const { t } = useTranslation();
  const format = useFormat();
  const time = useTime();
  if (usage.days.length < 2) return null;
  const title = t("usage.days");
  return (
    <Card title={title} className="mt-4">
      <BarChart
        title={title}
        show={format.bytes}
        head={[t("reports.column.day"), t("reports.column.total")]}
        bars={usage.days.map((day) => ({
          key: day.day,
          label: format.shortDay(day.day),
          value: day.bytes_down + day.bytes_up,
          detail: `${format.day(day.day)}: ${format.bytes(day.bytes_down + day.bytes_up)} · ${time(day.seconds)}`,
        }))}
      />
    </Card>
  );
}

/** Open connections, and the phones and computers of one person. */
export function UserConnections({ id }: { id: string }) {
  const { t } = useTranslation();
  const format = useFormat();
  const live = useGet<{ items: Connection[] }>(["user", id, "live"], `/sessions/live?user=${id}`, {
    every: 15_000,
  });
  const phones = useGet<{ mac: string; first_seen: string; last_seen: string; online: boolean }[]>(
    ["user", id, "devices"],
    `/users/${id}/devices`,
  );
  return (
    <>
      {(live.data?.items.length ?? 0) > 0 && (
        <>
          <h2 className="mt-8 mb-3 text-xl leading-7 font-semibold">{t("usage.now")}</h2>
          <LiveTable own rows={live.data?.items ?? []} />
        </>
      )}
      <h2 className="mt-8 mb-3 text-xl leading-7 font-semibold">{t("usage.phones")}</h2>
      <Loaded query={phones}>
        {(rows) =>
          rows.length === 0 ? (
            <p className="text-muted">{t("usage.noPhones")}</p>
          ) : (
            <Table
              caption={t("usage.phones")}
              rows={rows}
              rowKey={(row) => row.mac}
              columns={[
                { title: t("users.device"), cell: (row) => <Ltr mono>{row.mac}</Ltr> },
                {
                  title: t("usage.lastSeen"),
                  cell: (row) =>
                    row.online ? <State state="ok">{t("users.online")}</State> : format.ago(row.last_seen),
                },
                { title: t("usage.firstSeen"), wide: true, cell: (row) => format.date(row.first_seen) },
              ]}
            />
          )
        }
      </Loaded>
      <Link to={`/sessions/history?user=${id}&days=30`} className={`${LINKS.quiet} mt-2`}>
        {t("usage.history")}
      </Link>
    </>
  );
}
