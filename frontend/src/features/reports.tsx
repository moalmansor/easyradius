import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { useMay, useMe } from "../app/me";
import { Button, Card, Empty, LINKS, Ltr, PageHeader, State } from "../components/basics";
import { BarChart } from "../components/chart";
import { CheckField, NoteField, SelectField, TextField } from "../components/fields";
import { Form } from "../components/form";
import { type Column, Loaded, Table, useGet } from "../components/lists";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { ApiError, api } from "../lib/api";
import { toDay, useFormat, useTime } from "../lib/format";
import { useSites } from "./devices";
import { SitePicker, Tabs } from "./live";
import { usePlans } from "./users";

const KEYS = [
  "usage_user",
  "usage_plan",
  "usage_site",
  "usage_day",
  "busiest_hours",
  "failed_logins",
] as const;
type Key = (typeof KEYS)[number];
type Kind = "text" | "number" | "bytes" | "duration" | "day" | "hour" | "moment" | "reason";
type Row = Record<string, string | number | null>;
interface Report {
  key: Key;
  first_day: string;
  last_day: string;
  columns: { key: string; kind: Kind }[];
  rows: Row[];
  cut: boolean;
}
const PERIODS = ["today", "yesterday", "week", "last30", "month", "lastMonth", "own"] as const;
type Period = (typeof PERIODS)[number];

const add = (day: string, days: number) =>
  new Date(new Date(`${day}T00:00Z`).getTime() + days * 86_400_000).toISOString().slice(0, 10);

/** The first and the last day, both included. */
export function daysOf(period: Period, today: string): [string, string] {
  const first = `${today.slice(0, 8)}01`;
  const before = add(first, -1);
  return {
    today: [today, today],
    yesterday: [add(today, -1), add(today, -1)],
    week: [add(today, -6), today],
    last30: [add(today, -29), today],
    month: [first, today],
    lastMonth: [`${before.slice(0, 8)}01`, before],
    own: [add(today, -6), today],
  }[period] as [string, string];
}

function useCell() {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const time = useTime();
  return (value: string | number | null | undefined, kind: Kind): string => {
    if (value === null || value === undefined) return "–";
    switch (kind) {
      case "bytes":
        return format.bytes(Number(value));
      case "duration":
        return time(Number(value));
      case "number":
        return format.number(Number(value));
      case "day":
        return format.day(String(value));
      case "hour":
        return format.hour(Number(value));
      case "moment":
        return format.dateTime(String(value));
      case "reason":
        return t(
          i18n.exists(`reason.${value}.title`) ? `reason.${value}.title` : "reason.unknown_error.title",
        );
      default:
        return value === "-" ? t("reports.none") : String(value);
    }
  };
}

export function ReportsPage() {
  const { t } = useTranslation();
  const me = useMe();
  const cell = useCell();
  const format = useFormat();
  const sites = useSites();
  const plans = usePlans();
  const mayPlan = useMay("reports.schedule");
  const [params, setParams] = useSearchParams();
  const [sending, setSending] = useState(false);
  useTitle(t("menu.reports"));
  const key = KEYS.find((k) => k === params.get("report")) ?? "usage_user";
  const period = PERIODS.find((p) => p === params.get("period")) ?? "week";
  const [usualFirst, usualLast] = daysOf(period, toDay(new Date().toISOString(), me.organization.time_zone));
  const first = (period === "own" && params.get("first")) || usualFirst;
  const last = (period === "own" && params.get("last")) || usualLast;
  const site = params.get("site") ?? "";
  const plan = params.get("plan") ?? "";
  const query = new URLSearchParams({
    first_day: first,
    last_day: last,
    ...(site && { site }),
    ...(plan && { plan }),
  });
  const report = useGet<Report>(["reports", key, query.toString()], `/reports/${key}?${query}`);
  const perDay = useGet<Report>(["reports", "usage_day", query.toString()], `/reports/usage_day?${query}`, {
    enabled: key.startsWith("usage") && first !== last,
  });
  const change = (next: Record<string, string>) => {
    const all = new URLSearchParams(params);
    for (const [name, value] of Object.entries(next)) value ? all.set(name, value) : all.delete(name);
    setParams(all, { replace: true });
  };
  const title = t(`reports.title.${key}`);
  const columns = (data: Report): Column<Row>[] =>
    data.columns.map(({ key: name, kind }, index) => ({
      title: t(`reports.column.${name}`),
      wide: index > 0 && !["total", "times", "average_people"].includes(name),
      cell: (row) =>
        name === "user" && row.id ? (
          <Link
            to={`/users/${row.id}`}
            className="inline-flex min-h-11 items-center text-primary underline underline-offset-4"
          >
            <bdi>{row.user}</bdi>
          </Link>
        ) : (
          <bdi>{cell(row[name], kind)}</bdi>
        ),
    }));
  return (
    <>
      <PageHeader
        title={t("menu.reports")}
        text={t("reports.text")}
        action={
          mayPlan && (
            <Button look="primary" onClick={() => setSending(true)}>
              {t("reports.byEmail")}
            </Button>
          )
        }
      />
      <Tabs
        label={t("menu.reports")}
        value={key}
        onChange={(next) => change({ report: next })}
        tabs={KEYS.map((k) => [k, t(`reports.title.${k}`)])}
      />
      <Card className="mb-4">
        <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SelectField
            label={t("field.period")}
            help="report_period"
            name="period"
            value={period}
            onChange={(e) =>
              change({
                period: e.target.value,
                first: e.target.value === "own" ? first : "",
                last: e.target.value === "own" ? last : "",
              })
            }
          >
            {PERIODS.map((value) => (
              <option key={value} value={value}>
                {t(`reports.period.${value}`)}
              </option>
            ))}
          </SelectField>
          {period === "own" && (
            <>
              <TextField
                type="date"
                label={t("reports.first")}
                help="report_first"
                name="first_day"
                error={report.error}
                value={first}
                onChange={(e) => e.target.value && change({ first: e.target.value })}
              />
              <TextField
                type="date"
                label={t("reports.last")}
                help="report_last"
                name="last_day"
                error={report.error}
                value={last}
                onChange={(e) => e.target.value && change({ last: e.target.value })}
              />
            </>
          )}
          <SitePicker sites={sites.data} value={site} onChange={(value) => change({ site: value })} />
          <SelectField
            label={t("field.plan")}
            help="report_plan"
            name="plan"
            value={plan}
            onChange={(e) => change({ plan: e.target.value })}
          >
            <option value="">{t("users.allPlans")}</option>
            {plans.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectField>
        </div>
      </Card>
      {key.startsWith("usage") && perDay.data && perDay.data.rows.length > 1 && (
        <Card title={t("reports.title.usage_day")} className="mb-4">
          <BarChart
            title={t("reports.title.usage_day")}
            bars={everyDay(perDay.data).map((row) => ({
              key: String(row.day),
              label: format.shortDay(String(row.day)),
              value: Number(row.total),
              detail: `${cell(row.day, "day")}: ${cell(row.total, "bytes")}`,
            }))}
            show={(value) => cell(value, "bytes")}
            head={[t("reports.column.day"), t("reports.column.total")]}
          />
        </Card>
      )}
      <Loaded query={report}>
        {(data) =>
          data.rows.length === 0 ? (
            <Empty title={t("reports.empty")} text={t("reports.emptyText")} />
          ) : (
            <>
              {key === "busiest_hours" && (
                <Card title={title} className="mb-4">
                  <BarChart
                    title={title}
                    bars={data.rows.map((row) => ({
                      key: String(row.hour),
                      label: cell(row.hour, "hour"),
                      value: Number(row.average_people),
                      detail: `${cell(row.hour, "hour")}: ${t("reports.column.average_people")} ${cell(row.average_people, "number")} · ${cell(row.total, "bytes")}`,
                    }))}
                    show={(value) => cell(value, "number")}
                    head={[t("reports.column.hour"), t("reports.column.average_people")]}
                  />
                </Card>
              )}
              <Table
                caption={title}
                columns={columns(data)}
                rows={data.rows}
                rowKey={(row) => JSON.stringify(row)}
              />
              {data.cut && <p className="mt-3 text-muted">{t("reports.cut")}</p>}
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <span className="font-semibold">{t("reports.download")}</span>
                {(["xlsx", "pdf", "csv"] as const).map((form) => (
                  <a
                    key={form}
                    download
                    href={`/api/v1/reports/${key}/file?${query}&form=${form}`}
                    className={LINKS.plain}
                  >
                    {t(`reports.form.${form}`)}
                  </a>
                ))}
              </div>
            </>
          )
        }
      </Loaded>
      <Schedules />
      <Modal
        open={sending}
        title={t("reports.byEmail")}
        text={t("reports.byEmailText")}
        onClose={() => setSending(false)}
      >
        <ScheduleForm
          start={{ ...USUAL, report: key, site_id: site || null, plan_id: plan || null }}
          done={() => setSending(false)}
        />
      </Modal>
    </>
  );
}

/** Days without any usage are shown, too. */
export function everyDay(report: Pick<Report, "first_day" | "last_day" | "rows">): Row[] {
  const known = new Map(report.rows.map((row) => [row.day, row]));
  const found: Row[] = [];
  const end = report.rows.at(-1)?.day ?? report.last_day;
  for (let day = report.first_day; day <= String(end) && found.length < 400; day = add(day, 1))
    found.push(known.get(day) ?? { day, total: 0 });
  return found;
}

interface Schedule {
  report: Key;
  form: "pdf" | "xlsx" | "csv";
  frequency: "daily" | "weekly" | "monthly";
  send_on: number;
  send_time: string;
  language: string;
  recipients: string[];
  site_id: string | null;
  plan_id: string | null;
  enabled: boolean;
}
type Saved = Schedule & { id: string; next_run_at: string; last_sent_at: string | null };
const USUAL: Omit<Schedule, "report"> = {
  form: "pdf",
  frequency: "weekly",
  send_on: 1,
  send_time: "08:00",
  language: "",
  recipients: [],
  site_id: null,
  plan_id: null,
  enabled: true,
};

function Schedules() {
  const { t } = useTranslation();
  const format = useFormat();
  const manage = useMay("reports.schedule");
  const { confirm } = useHelpers();
  const list = useGet<Saved[]>(["schedules"], "/scheduled-reports");
  const [open, setOpen] = useState<Saved | null>(null);
  const remove = useChange({
    run: (id: string) => api("DELETE", `/scheduled-reports/${id}`),
    done: t("reports.stopped"),
    refresh: ["schedules"],
  });
  const ask = async (row: Saved) => {
    const title = t(`reports.title.${row.report}`);
    const question = {
      title: t("reports.stopTitle", { name: title }),
      text: t("reports.stopText"),
      button: t("common.delete"),
      danger: true,
    };
    if (await confirm(question)) remove.mutate(row.id);
  };
  if (!list.data?.length) return null;
  return (
    <section className="mt-8">
      <h2 className="mb-3 text-xl leading-7 font-semibold">{t("reports.scheduled")}</h2>
      <ul className="space-y-3">
        {list.data.map((row) => (
          <li
            key={row.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-card border bg-surface p-4"
          >
            <div className="min-w-0">
              <p className="font-semibold">{t(`reports.title.${row.report}`)}</p>
              <p className="text-muted">
                {t(`reports.frequency.${row.frequency}`)} ·{" "}
                <bdi className="break-all">{row.recipients.join(", ")}</bdi>
              </p>
              <p className="text-sm">
                {row.enabled ? (
                  <State state="ok">{t("reports.next", { when: format.dateTime(row.next_run_at) })}</State>
                ) : (
                  <State state="unknown">{t("reports.off")}</State>
                )}
              </p>
            </div>
            {manage && (
              <div className="flex gap-2">
                <Button onClick={() => setOpen(row)}>{t("common.edit")}</Button>
                <Button busy={remove.isPending} onClick={() => ask(row)}>
                  {t("common.delete")}
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <Modal open={open !== null} title={t("reports.byEmail")} onClose={() => setOpen(null)}>
        {open && <ScheduleForm start={open} id={open.id} done={() => setOpen(null)} />}
      </Modal>
    </section>
  );
}

function ScheduleForm({ start, id, done }: { start: Schedule; id?: string; done: () => void }) {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const me = useMe();
  const [data, setData] = useState<Schedule>({
    ...start,
    send_time: start.send_time.slice(0, 5),
    language: start.language || i18n.language,
  });
  const [to, setTo] = useState(start.recipients.join("\n") || me.email);
  const save = useChange({
    run: () => {
      const recipients = to.split(/[\s,;،؛]+/).filter(Boolean);
      const { report, form, frequency, send_on, send_time, language, site_id, plan_id, enabled } = data;
      const body = {
        report,
        form,
        frequency,
        send_on,
        send_time,
        language,
        site_id,
        plan_id,
        enabled,
        recipients,
      };
      return id ? api("PUT", `/scheduled-reports/${id}`, body) : api("POST", "/scheduled-reports", body);
    },
    done: t("common.saved"),
    refresh: ["schedules"],
    after: done,
  });
  const pick = (name: keyof Schedule) => ({
    name,
    error: save.error,
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  const noEmail = save.error instanceof ApiError && save.error.code === "email_not_set_up";
  // A wrong address is named by its place in the list: recipients.0
  const wrong =
    save.error instanceof ApiError && save.error.fields.find((f) => f.field.startsWith("recipients"));
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t("common.save")}
      busy={save.isPending}
      error={save.error}
      fields={["recipients", "recipients.0", "recipients.1", "recipients.2"]}
      extra={
        noEmail && (
          <Link to="/settings/email" className={LINKS.quiet}>
            {t("reports.setUpEmail")}
          </Link>
        )
      }
    >
      <SelectField label={t("reports.which")} help="schedule_report" value={data.report} {...pick("report")}>
        {KEYS.map((k) => (
          <option key={k} value={k}>
            {t(`reports.title.${k}`)}
          </option>
        ))}
      </SelectField>
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label={t("reports.often")}
          help="schedule_often"
          value={data.frequency}
          {...pick("frequency")}
          onChange={(e) =>
            setData({ ...data, frequency: e.target.value as Schedule["frequency"], send_on: 1 })
          }
        >
          {(["daily", "weekly", "monthly"] as const).map((value) => (
            <option key={value} value={value}>
              {t(`reports.frequency.${value}`)}
            </option>
          ))}
        </SelectField>
        {data.frequency !== "daily" && (
          <SelectField
            label={t("reports.day")}
            help="schedule_day"
            name="send_on"
            value={data.send_on}
            onChange={(e) => setData({ ...data, send_on: Number(e.target.value) })}
          >
            {Array.from({ length: data.frequency === "weekly" ? 7 : 31 }, (_, i) => i + 1).map((day) => (
              <option key={day} value={day}>
                {data.frequency === "weekly" ? format.weekdayName(day) : format.number(day)}
              </option>
            ))}
          </SelectField>
        )}
        <TextField
          required
          type="time"
          label={t("reports.at")}
          help="schedule_time"
          value={data.send_time}
          {...pick("send_time")}
        />
        <SelectField label={t("reports.fileKind")} help="schedule_form" value={data.form} {...pick("form")}>
          {(["pdf", "xlsx", "csv"] as const).map((form) => (
            <option key={form} value={form}>
              {t(`reports.form.${form}`)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={t("common.language")}
          help="schedule_language"
          value={data.language}
          {...pick("language")}
        >
          <option value="en">English</option>
          <option value="ar">العربية</option>
        </SelectField>
      </div>
      <NoteField
        label={t("reports.to")}
        help="schedule_to"
        name={wrong ? wrong.field : "recipients"}
        hint={t("reports.toHint")}
        error={save.error}
        value={to}
        onChange={setTo}
      />
      <CheckField
        label={t("reports.on")}
        help="schedule_on"
        name="enabled"
        checked={data.enabled}
        onChange={(enabled) => setData({ ...data, enabled })}
      />
      <p className="text-sm text-muted">
        {t("reports.zone")} <Ltr>{me.organization.time_zone}</Ltr>
      </p>
    </Form>
  );
}
