import { Plus, Trash2 } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";
import { useMay } from "../app/me";
import { Button, Card, Empty, LINKS, Notice, PageHeader, State } from "../components/basics";
import {
  ChoiceField,
  DurationField,
  HelpTip,
  NoteField,
  NumberField,
  SelectField,
  TextField,
} from "../components/fields";
import { Form } from "../components/form";
import { Facts, Loaded, useGet } from "../components/lists";
import { Modal, useChange } from "../components/overlays";
import { useTitle } from "../components/shell";
import { ApiError, api, type Hours, type Plan, type PlanFields } from "../lib/api";
import { useDuration, useFormat, useMany } from "../lib/format";
import { isolate, usePlans } from "./users";

const HOUR = 3600;
const USUAL = [HOUR, 3 * HOUR, 24 * HOUR, 7 * 24 * HOUR, 30 * 24 * HOUR, 365 * 24 * HOUR];
const EMPTY: PlanFields = {
  description: null,
  down_kbps: null,
  up_kbps: null,
  max_devices: null,
  valid_for_seconds: null,
  valid_from: "first_login",
  hours: [],
};
const REFRESH = ["plans", "plan", "users", "user"];
export type Template = PlanFields & { key: string };

/** A short line: 10 Mbps · 2 devices · 1 day. */
export function usePlanLine() {
  const { t } = useTranslation();
  const many = useMany();
  const format = useFormat();
  const duration = useDuration();
  return (plan: PlanFields) =>
    [
      plan.down_kbps ? format.speed(plan.down_kbps) : t("plans.noSpeedLimit"),
      plan.max_devices && many("plans.deviceCount", plan.max_devices),
      plan.valid_for_seconds && duration(plan.valid_for_seconds),
    ]
      .filter(Boolean)
      .join(" · ");
}

export function PlansPage() {
  const { t } = useTranslation();
  const many = useMany();
  const line = usePlanLine();
  const manage = useMay("plans.manage");
  const plans = usePlans();
  useTitle(t("menu.plans"));
  return (
    <>
      <PageHeader
        title={t("menu.plans")}
        text={t("plans.text")}
        action={
          manage &&
          plans.data?.length !== 0 && (
            <Link to="/plans/new" className={LINKS.primary}>
              {t("plans.add")}
            </Link>
          )
        }
      />
      <Loaded query={plans}>
        {(list) =>
          list.length === 0 ? (
            <Empty title={t("plans.empty")} text={t("plans.emptyText")}>
              {manage && (
                <Link to="/plans/new" className={LINKS.primary}>
                  {t("plans.addFirst")}
                </Link>
              )}
            </Empty>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {list.map((plan) => (
                <li key={plan.id}>
                  <Link
                    to={`/plans/${plan.id}`}
                    className="block h-full rounded-card border bg-surface p-5 hover:border-primary"
                  >
                    <h2 className="text-xl leading-7 font-semibold">
                      <bdi>{plan.name}</bdi>
                    </h2>
                    {plan.description && (
                      <p dir="auto" className="text-muted">
                        {plan.description}
                      </p>
                    )}
                    <p className="mt-2">{line(plan)}</p>
                    <p className="mt-2 text-sm text-muted">{many("plans.users", plan.users)}</p>
                    {plan.is_default && (
                      <p className="mt-2 text-sm">
                        <State state="ok">{t("plans.isDefault")}</State>
                      </p>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </>
  );
}

export function NewPlanPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  useTitle(t("plans.add"));
  return (
    <>
      <PageHeader
        back={{ to: "/plans", label: t("menu.plans") }}
        title={t("plans.add")}
        text={t("plans.addText")}
      />
      <NewPlan done={(plan) => navigate(`/plans/${plan.id}`)} />
    </>
  );
}

/** First an example, then the form filled with it. Also a step of the setup. */
export function NewPlan({ done, short }: { done: (plan: Plan) => void; short?: boolean }) {
  const { t } = useTranslation();
  const line = usePlanLine();
  const templates = useGet<Template[]>(["plan-templates"], "/plans/templates");
  const [chosen, setChosen] = useState("staff");
  return (
    <Loaded query={templates}>
      {(list) => {
        const start = list.find((template) => template.key === chosen);
        return (
          <div className="space-y-5">
            <ChoiceField
              columns
              label={t("plans.template")}
              help="plan_template"
              name="template"
              value={chosen}
              onChange={setChosen}
              choices={list.map((template) => ({
                value: template.key,
                title: t(`plans.templates.${template.key}`),
                text: line(template),
              }))}
            />
            {start && (
              <PlanForm
                key={chosen}
                short={short}
                start={{ ...start, name: t(`plans.templates.${chosen}`) }}
                template={chosen}
                done={done}
              />
            )}
          </div>
        );
      }}
    </Loaded>
  );
}

function PlanForm({
  plan,
  start,
  template,
  short,
  done,
}: {
  plan?: Plan;
  start: PlanFields & { name: string };
  template?: string;
  /** In the setup: only the name and the speed. */
  short?: boolean;
  done?: (plan: Plan) => void;
}) {
  const { t } = useTranslation();
  const keys = Object.keys(EMPTY) as (keyof PlanFields)[];
  const [data, setData] = useState({
    name: start.name,
    ...(Object.fromEntries(keys.map((key) => [key, start[key]])) as unknown as PlanFields),
  });
  const save = useChange({
    run: () =>
      plan
        ? api<Plan>("PATCH", `/plans/${plan.id}`, data)
        : api<Plan>("POST", "/plans", { ...data, template_key: template }),
    done: t("common.saved"),
    refresh: REFRESH,
    after: done,
  });
  const set = <K extends keyof typeof data>(name: K) => ({
    name,
    error: save.error,
    value: data[name],
    onChange: (value: (typeof data)[K]) => setData({ ...data, [name]: value }),
  });
  const speeds = (
    <div className="grid grid-cols-2 gap-3">
      <NumberField
        label={t("limits.down")}
        help="download_speed"
        unit="Mbps"
        factor={1000}
        empty={t("common.unlimited")}
        {...set("down_kbps")}
      />
      <NumberField
        label={t("limits.up")}
        help="upload_speed"
        unit="Mbps"
        factor={1000}
        empty={t("common.unlimited")}
        {...set("up_kbps")}
      />
    </div>
  );
  const name = (
    <TextField
      required
      label={t("plans.name")}
      help="plan_name"
      name="name"
      error={save.error}
      value={data.name}
      onChange={(e) => setData({ ...data, name: e.target.value })}
    />
  );
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t(plan ? "common.save" : "plans.create")}
      busy={save.isPending}
      error={save.error}
      fields={[...keys.filter((key) => key !== "hours"), "name"]}
    >
      {name}
      {speeds}
      {short ? (
        <p className="text-muted">{t("plans.moreLater")}</p>
      ) : (
        <>
          <NumberField
            label={t("limits.devices")}
            help="devices_at_once"
            empty={t("common.unlimited")}
            {...set("max_devices")}
          />
          <DurationField
            label={t("plans.validFor")}
            help="valid_for"
            hint={t("plans.validHint")}
            empty={t("plans.noEnd")}
            usual={USUAL}
            {...set("valid_for_seconds")}
          />
          {data.valid_for_seconds !== null && (
            <SelectField
              label={t("plans.validFrom")}
              help="valid_from"
              name="valid_from"
              value={data.valid_from}
              onChange={(e) => setData({ ...data, valid_from: e.target.value as PlanFields["valid_from"] })}
            >
              <option value="first_login">{t("plans.fromFirstLogin")}</option>
              <option value="creation">{t("plans.fromCreation")}</option>
            </SelectField>
          )}
          <HoursField value={data.hours} onChange={(hours) => setData({ ...data, hours })} />
          <NoteField
            label={t("plans.description")}
            help="plan_description"
            name="description"
            error={save.error}
            value={data.description ?? ""}
            onChange={(value) => setData({ ...data, description: value || null })}
          />
        </>
      )}
    </Form>
  );
}

const ALL_WEEK = [1, 2, 3, 4, 5, 6, 7];

function HoursField({ value, onChange }: { value: Hours[]; onChange: (hours: Hours[]) => void }) {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const id = useId();
  const week = i18n.language === "ar" ? [6, 7, 1, 2, 3, 4, 5] : ALL_WEEK;
  const change = (index: number, next: Partial<Hours>) =>
    onChange(value.map((row, i) => (i === index ? { ...row, ...next } : row)));
  const box = "min-h-11 rounded-control border border-control bg-surface px-3";
  return (
    <section aria-labelledby={id} className="rounded-card border p-4">
      <div className="flex items-center">
        <h3 id={id} className="font-semibold">
          {t("plans.hours")}
        </h3>
        <HelpTip id="allowed_hours" label={t("plans.hours")} />
      </div>
      {value.length === 0 && <p className="text-muted">{t("plans.always")}</p>}
      <ul className="space-y-4">
        {value.map((row, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the lines have no name of their own and keep their order
          <li key={index} className="space-y-3 border-b pb-4 last:border-b-0">
            <div className="flex flex-wrap gap-2">
              {week.map((day) => {
                const on = row.weekdays.includes(day);
                return (
                  <button
                    key={day}
                    type="button"
                    aria-pressed={on}
                    onClick={() => {
                      const days = on ? row.weekdays.filter((d) => d !== day) : [...row.weekdays, day];
                      if (days.length) change(index, { weekdays: days.sort() });
                    }}
                    className={`min-h-11 min-w-12 rounded-control border px-2 ${on ? "border-primary bg-primary/12 font-semibold text-primary" : "border-control"}`}
                  >
                    {format.weekday(day)}
                  </button>
                );
              })}
            </div>
            <div className="flex flex-wrap items-end gap-3">
              {(["start", "end"] as const).map((edge) => (
                <label key={edge} className="flex items-center gap-2">
                  {t(`plans.${edge}`)}
                  <input
                    type="time"
                    required
                    className={box}
                    value={row[edge].slice(0, 5)}
                    onChange={(e) => e.target.value && change(index, { [edge]: e.target.value })}
                  />
                </label>
              ))}
              <Button
                aria-label={t("plans.removeHours")}
                onClick={() => onChange(value.filter((_, i) => i !== index))}
              >
                <Trash2 aria-hidden className="size-5" />
              </Button>
            </div>
            {row.end.slice(0, 5) < row.start.slice(0, 5) && (
              <p className="text-sm text-muted">{t("plans.nextMorning")}</p>
            )}
            {row.end.slice(0, 5) === row.start.slice(0, 5) && (
              <p className="text-sm text-muted">{t("plans.allDay")}</p>
            )}
          </li>
        ))}
      </ul>
      {value.length < 14 && (
        <Button
          className="mt-3"
          onClick={() => onChange([...value, { weekdays: ALL_WEEK, start: "08:00", end: "17:00" }])}
        >
          <Plus aria-hidden className="size-5" />
          {t(value.length ? "plans.addHours" : "plans.limitHours")}
        </Button>
      )}
    </section>
  );
}

export function PlanPage() {
  const { id } = useParams();
  const plan = useGet<Plan>(["plan", id], `/plans/${id}`);
  return <Loaded query={plan}>{(data) => <PlanDetails key={data.id} plan={data} />}</Loaded>;
}

function PlanDetails({ plan }: { plan: Plan }) {
  const { t } = useTranslation();
  const many = useMany();
  const line = usePlanLine();
  const navigate = useNavigate();
  const manage = useMay("plans.manage");
  const [copying, setCopying] = useState(false);
  const [removing, setRemoving] = useState(false);
  useTitle(plan.name);
  const usual = useChange({
    run: () => api("POST", `/plans/${plan.id}/default`),
    done: t("common.saved"),
    refresh: REFRESH,
  });
  return (
    <>
      <PageHeader
        back={{ to: "/plans", label: t("menu.plans") }}
        title={<bdi>{plan.name}</bdi>}
        text={
          <>
            {many("plans.users", plan.users)}{" "}
            {plan.users > 0 && (
              <Link to={`/users?plan=${plan.id}`} className="text-primary underline underline-offset-4">
                {t("plans.showUsers")}
              </Link>
            )}
          </>
        }
        action={
          manage && (
            <>
              <Button onClick={() => setCopying(true)}>{t("plans.copy")}</Button>
              {!plan.is_default && (
                <Button busy={usual.isPending} onClick={() => usual.mutate(undefined)}>
                  {t("plans.makeDefault")}
                </Button>
              )}
              <Button onClick={() => setRemoving(true)}>{t("common.delete")}</Button>
            </>
          )
        }
      />
      <div className="space-y-4">
        {plan.is_default && <State state="ok">{t("plans.isDefault")}</State>}
        <DeviceNotes plan={plan} />
        <Card>
          {manage ? <PlanForm plan={plan} start={plan} /> : <Facts items={[[t("menu.plans"), line(plan)]]} />}
        </Card>
      </div>
      <Modal
        open={copying}
        title={t("plans.copy")}
        text={t("plans.copyText")}
        onClose={() => setCopying(false)}
      >
        <CopyPlan
          plan={plan}
          done={(made) => {
            setCopying(false);
            navigate(`/plans/${made.id}`);
          }}
        />
      </Modal>
      <Modal
        open={removing}
        title={t("plans.delete", { name: isolate(plan.name) })}
        text={t("plans.deleteText")}
        onClose={() => setRemoving(false)}
      >
        <RemovePlan plan={plan} done={() => navigate("/plans")} />
      </Modal>
    </>
  );
}

/** Plain words when one of the own routers can't do what the plan says. */
function DeviceNotes({ plan }: { plan: Plan }) {
  const { t } = useTranslation();
  const support = useGet<{ brand: string; name: string; support: string; routers: number }[]>(
    ["plan", plan.id, "support"],
    `/plans/${plan.id}/device-support`,
  );
  if (!plan.down_kbps && !plan.up_kbps) return null;
  const weak = support.data?.filter((brand) => brand.routers > 0 && brand.support !== "yes") ?? [];
  return weak.map((brand) => (
    <Notice key={brand.brand} state="warning">
      <p>{t(`plans.support.${brand.support}`, { brand: isolate(brand.name) })}</p>
    </Notice>
  ));
}

function CopyPlan({ plan, done }: { plan: Plan; done: (plan: Plan) => void }) {
  const { t } = useTranslation();
  const [name, setName] = useState(t("plans.copyName", { name: plan.name }));
  const save = useChange({
    run: () => api<Plan>("POST", `/plans/${plan.id}/duplicate`, { name }),
    done: t("common.saved"),
    refresh: REFRESH,
    after: done,
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t("plans.copy")}
      busy={save.isPending}
      error={save.error}
      fields={["name"]}
    >
      <TextField
        required
        label={t("plans.name")}
        help="plan_name"
        name="name"
        error={save.error}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
    </Form>
  );
}

function RemovePlan({ plan, done }: { plan: Plan; done: () => void }) {
  const { t } = useTranslation();
  const many = useMany();
  const plans = usePlans();
  const [target, setTarget] = useState("");
  const remove = useChange({
    run: () => api("POST", `/plans/${plan.id}/remove`, { move_to: target || null }),
    done: t("plans.deleted"),
    refresh: REFRESH,
    after: done,
  });
  // Somebody was added to the plan in the meantime: the server asks for another plan, too.
  const needed =
    plan.users > 0 || (remove.error instanceof ApiError && Boolean(remove.error.field("move_to")));
  return (
    <Form
      danger
      onSubmit={() => remove.mutate(undefined)}
      button={needed ? many("plans.moveAndDelete", plan.users) : t("common.delete")}
      busy={remove.isPending}
      error={remove.error}
      fields={["move_to"]}
    >
      {needed && (
        <SelectField
          required
          label={t("plans.moveTo")}
          help="move_to_plan"
          name="move_to"
          error={remove.error}
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        >
          <option value="">{t("common.choose")}</option>
          {plans.data
            ?.filter((p) => p.id !== plan.id)
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
        </SelectField>
      )}
    </Form>
  );
}
