import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useMay } from "../app/me";
import { Button, Empty, ErrorBox, LINKS, Notice, PageHeader, State } from "../components/basics";
import { ChoiceField, FileField, SelectField, TextField } from "../components/fields";
import { Form } from "../components/form";
import { Loaded, Table, useGet } from "../components/lists";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api } from "../lib/api";
import { useFormat, useMany } from "../lib/format";
import { useSites } from "./devices";
import { isolate, usePlans } from "./users";

interface Special {
  name: string;
  first_day: string;
  last_day: string;
  kind: "closed" | "other_hours";
  start_time: string | null;
  end_time: string | null;
  site_id: string | null;
  plan_id: string | null;
}
type Saved = Special & { id: string; site: string | null; plan: string | null };
interface Found {
  name: string;
  first_day: string;
  last_day: string;
  there: boolean;
}
const EMPTY: Special = {
  name: "",
  first_day: "",
  last_day: "",
  kind: "closed",
  start_time: null,
  end_time: null,
  site_id: null,
  plan_id: null,
};

/** Holidays and days with other hours. */
export function CalendarPage() {
  const { t } = useTranslation();
  const format = useFormat();
  const manage = useMay("plans.manage");
  const { confirm } = useHelpers();
  const [past, setPast] = useState(false);
  const [open, setOpen] = useState<Saved | "new" | "file" | null>(null);
  const list = useGet<{ items: Saved[]; plans_with_hours: string[] }>(
    ["calendar", past],
    `/calendar?past=${past}`,
  );
  useTitle(t("calendar.title"));
  const remove = useChange({
    run: (row: Saved) => api("DELETE", `/calendar/${row.id}`),
    done: t("calendar.deleted"),
    refresh: ["calendar"],
  });
  const ask = async (row: Saved) => {
    const question = {
      title: t("calendar.deleteTitle", { name: isolate(row.name) }),
      text: t("calendar.deleteText"),
      button: t("common.delete"),
      danger: true,
    };
    if (await confirm(question)) remove.mutate(row);
  };
  const buttons = (
    <>
      <Button look="primary" onClick={() => setOpen("new")}>
        {t("calendar.add")}
      </Button>
      <Button onClick={() => setOpen("file")}>{t("calendar.import")}</Button>
    </>
  );
  const days = (row: { first_day: string; last_day: string }) =>
    row.first_day === row.last_day
      ? format.day(row.first_day)
      : t("calendar.range", { first: format.day(row.first_day), last: format.day(row.last_day) });
  return (
    <>
      <PageHeader
        back={{ to: "/plans", label: t("menu.plans") }}
        title={t("calendar.title")}
        text={t("calendar.text")}
        action={manage && (list.data?.items.length ?? 0) > 0 && buttons}
      />
      <ErrorBox error={remove.error} />
      <Loaded query={list}>
        {(data) => (
          <div className="space-y-4">
            <Notice state={data.plans_with_hours.length ? "info" : "warning"}>
              <p>
                {data.plans_with_hours.length
                  ? t("calendar.affects", { plans: data.plans_with_hours.map(isolate).join(", ") })
                  : t("calendar.affectsNone")}
              </p>
              {!data.plans_with_hours.length && (
                <Link to="/plans" className={LINKS.quiet}>
                  {t("calendar.openPlans")}
                </Link>
              )}
            </Notice>
            {data.items.length === 0 ? (
              <Empty title={t("calendar.empty")} text={t("calendar.emptyText")}>
                {manage && buttons}
              </Empty>
            ) : (
              <Table
                caption={t("calendar.title")}
                rows={data.items}
                rowKey={(row) => row.id}
                columns={[
                  {
                    title: t("field.name"),
                    cell: (row) => (
                      <>
                        <bdi className="font-semibold">{row.name}</bdi>
                        <span className="block text-sm text-muted">{days(row)}</span>
                      </>
                    ),
                  },
                  {
                    title: t("calendar.what"),
                    cell: (row) =>
                      row.kind === "closed" ? (
                        <State state="problem">{t("calendar.closed")}</State>
                      ) : (
                        <State state="warning">
                          {t("calendar.openFrom", {
                            start: format.time(row.start_time?.slice(0, 5) ?? "00:00"),
                            end: format.time(row.end_time?.slice(0, 5) ?? "00:00"),
                          })}
                        </State>
                      ),
                  },
                  {
                    title: t("calendar.for"),
                    wide: true,
                    cell: (row) => (
                      <bdi>{[row.plan, row.site].filter(Boolean).join(" · ") || t("calendar.everybody")}</bdi>
                    ),
                  },
                  ...(manage
                    ? [
                        {
                          title: t("list.actions"),
                          cell: (row: Saved) => (
                            <div className="flex flex-wrap gap-2">
                              <Button onClick={() => setOpen(row)}>{t("common.edit")}</Button>
                              <Button onClick={() => ask(row)}>{t("common.delete")}</Button>
                            </div>
                          ),
                        },
                      ]
                    : []),
                ]}
              />
            )}
            <Button look="quiet" onClick={() => setPast(!past)}>
              {t(past ? "calendar.hidePast" : "calendar.showPast")}
            </Button>
          </div>
        )}
      </Loaded>
      <Modal
        open={open !== null && open !== "file"}
        title={t(open === "new" ? "calendar.add" : "calendar.edit")}
        onClose={() => setOpen(null)}
      >
        {open && open !== "file" && (
          <DayForm row={open === "new" ? undefined : open} done={() => setOpen(null)} />
        )}
      </Modal>
      <Modal
        open={open === "file"}
        title={t("calendar.import")}
        text={t("calendar.importText")}
        onClose={() => setOpen(null)}
      >
        <ImportDays done={() => setOpen(null)} show={days} />
      </Modal>
    </>
  );
}

function DayForm({ row, done }: { row?: Saved; done: () => void }) {
  const { t } = useTranslation();
  const sites = useSites();
  const plans = usePlans();
  const [data, setData] = useState<Special>(
    row
      ? (Object.fromEntries(
          Object.keys(EMPTY).map((k) => [k, row[k as keyof Special]]),
        ) as unknown as Special)
      : EMPTY,
  );
  const save = useChange({
    run: () => (row ? api("PUT", `/calendar/${row.id}`, data) : api("POST", "/calendar", { days: [data] })),
    done: t("common.saved"),
    refresh: ["calendar"],
    after: done,
  });
  // A new day is sent as a list of one: its fields are called days.0.name
  const at = (name: string) => (row ? name : `days.0.${name}`);
  const text = (name: "name" | "first_day" | "last_day" | "start_time" | "end_time") => ({
    name: at(name),
    error: save.error,
    value: data[name]?.slice(0, name.endsWith("time") ? 5 : undefined) ?? "",
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t("common.save")}
      busy={save.isPending}
      error={save.error}
      fields={["name", "first_day", "last_day", "start_time", "end_time"].map(at)}
    >
      <TextField
        required
        maxLength={100}
        label={t("field.name")}
        help="special_name"
        placeholder={t("calendar.example")}
        {...text("name")}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          required
          type="date"
          label={t("reports.first")}
          help="special_first"
          {...text("first_day")}
          onChange={(e) =>
            setData({
              ...data,
              first_day: e.target.value,
              last_day: !data.last_day || data.last_day < e.target.value ? e.target.value : data.last_day,
            })
          }
        />
        <TextField required type="date" label={t("reports.last")} help="special_last" {...text("last_day")} />
      </div>
      <ChoiceField
        label={t("calendar.what")}
        help="special_kind"
        name="kind"
        value={data.kind}
        onChange={(kind) =>
          setData({
            ...data,
            kind,
            start_time: kind === "closed" ? null : (data.start_time ?? "09:00"),
            end_time: kind === "closed" ? null : (data.end_time ?? "12:00"),
          })
        }
        choices={[
          { value: "closed", title: t("calendar.closed"), text: t("calendar.closedText") },
          { value: "other_hours", title: t("calendar.otherHours"), text: t("calendar.otherHoursText") },
        ]}
      />
      {data.kind === "other_hours" && (
        <div className="grid grid-cols-2 gap-4">
          <TextField
            required
            type="time"
            label={t("plans.start")}
            help="special_start"
            {...text("start_time")}
          />
          <TextField required type="time" label={t("plans.end")} help="special_end" {...text("end_time")} />
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label={t("field.plan")}
          help="special_plan"
          name="plan_id"
          value={data.plan_id ?? ""}
          onChange={(e) => setData({ ...data, plan_id: e.target.value || null })}
        >
          <option value="">{t("users.allPlans")}</option>
          {plans.data?.map((plan) => (
            <option key={plan.id} value={plan.id}>
              {plan.name}
            </option>
          ))}
        </SelectField>
        {(sites.data?.length ?? 0) > 1 && (
          <SelectField
            label={t("devices.site")}
            help="special_site"
            name="site_id"
            value={data.site_id ?? ""}
            onChange={(e) => setData({ ...data, site_id: e.target.value || null })}
          >
            <option value="">{t("live.allSites")}</option>
            {sites.data?.map((site) => (
              <option key={site.id} value={site.id}>
                {site.name}
              </option>
            ))}
          </SelectField>
        )}
      </div>
    </Form>
  );
}

function ImportDays({ done, show }: { done: () => void; show: (row: Found) => string }) {
  const { t } = useTranslation();
  const many = useMany();
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const look = useChange({
    run: (file: File) => api<Found[]>("POST", "/calendar/read-file", file),
    after: (found) => setChosen(new Set(found.flatMap((day, i) => (day.there ? [] : [i])))),
  });
  const save = useChange({
    run: () =>
      api("POST", "/calendar", {
        days: look.data
          ?.filter((_, i) => chosen.has(i))
          .map(({ name, first_day, last_day }) => ({ name, first_day, last_day, kind: "closed" })),
      }),
    done: t("common.saved"),
    refresh: ["calendar"],
    after: done,
  });
  return (
    <div className="space-y-5">
      <FileField
        label={t("calendar.file")}
        help="calendar_file"
        accept=".ics,text/calendar"
        busy={look.isPending}
        onFile={(file) => look.mutate(file)}
      />
      <ErrorBox error={look.error} />
      {look.data && (
        <>
          <p>{t("calendar.chooseDays")}</p>
          <ul className="max-h-72 divide-y overflow-y-auto rounded-control border">
            {look.data.map((day, index) => (
              <li key={`${day.name} ${day.first_day} ${day.last_day}`}>
                <label className="flex min-h-11 cursor-pointer items-center gap-3 px-3 py-2">
                  <input
                    type="checkbox"
                    className="size-5 shrink-0 accent-primary"
                    checked={chosen.has(index)}
                    onChange={(e) => {
                      const next = new Set(chosen);
                      e.target.checked ? next.add(index) : next.delete(index);
                      setChosen(next);
                    }}
                  />
                  <span>
                    <bdi>{day.name}</bdi>
                    <span className="block text-sm text-muted">
                      {show(day)}
                      {day.there && ` · ${t("calendar.there")}`}
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <ErrorBox error={save.error} />
          <Button
            look="primary"
            disabled={chosen.size === 0}
            busy={save.isPending}
            onClick={() => save.mutate(undefined)}
          >
            {many("calendar.save", chosen.size)}
          </Button>
        </>
      )}
    </div>
  );
}
