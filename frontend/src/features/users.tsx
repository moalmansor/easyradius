import { type FormEvent, type Key, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { useMay, useMe } from "../app/me";
import { Button, Empty, ErrorBox, LINKS, Ltr, Notice, PageHeader, State } from "../components/basics";
import {
  CopyField,
  DurationField,
  NoteField,
  PasswordField,
  SelectField,
  TextField,
} from "../components/fields";
import { Advanced, Form } from "../components/form";
import { type Column, Loaded, Pager, Table, useGet } from "../components/lists";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Changed, type Person, type PersonDetails, type Plan } from "../lib/api";
import { endOfDay, toDay, useFormat, useMany } from "../lib/format";

const SIZE = 50;
const DAY = 86_400;
const STATUSES = [
  "active",
  "online",
  "offline",
  "ending",
  "expired",
  "paused",
  "disabled",
  "never",
  "deleted",
] as const;
export const undo = (changed: Changed) => () => api("POST", `/undo/${changed.id}`);
export const usePlans = () => useGet<Plan[]>(["plans"], "/plans");
export const nameOf = (person: { full_name: string | null; username: string }) =>
  person.full_name || person.username;
/** Keeps a name in one piece inside a sentence of the other writing direction. */
export const isolate = (text: string) => `\u2068${text}\u2069`;

export function PersonState({ person }: { person: Person }) {
  const { t } = useTranslation();
  if (person.status === "active" && person.online) return <State state="ok">{t("users.online")}</State>;
  const look = {
    active: "unknown",
    paused: "warning",
    disabled: "problem",
    expired: "problem",
    deleted: "problem",
  };
  return <State state={look[person.status]}>{t(`users.status.${person.status}`)}</State>;
}

export function UsersPage() {
  const { t } = useTranslation();
  const many = useMany();
  const format = useFormat();
  const manage = useMay("users.manage");
  const [params, setParams] = useSearchParams();
  const [typed, setTyped] = useState(params.get("q") ?? "");
  const [chosen, setChosen] = useState<Set<Key>>(new Set());
  const [everyone, setEveryone] = useState(false);
  const [adding, setAdding] = useState(params.has("new"));
  const [made, setMade] = useState<Made | null>(null);
  const plans = usePlans();
  useTitle(t("menu.users"));

  const filter = {
    q: params.get("q") ?? "",
    status: params.get("status") ?? "",
    plan: params.get("plan") ?? "",
  };
  const sort = params.get("sort") ?? "name";
  const offset = Number(params.get("offset")) || 0;
  const query = new URLSearchParams({ sort, offset: String(offset), limit: String(SIZE) });
  for (const [key, value] of Object.entries(filter)) if (value) query.set(key, value);
  const list = useGet<{ items: Person[]; total: number }>(["users", query.toString()], `/users?${query}`);
  const filtered = Object.values(filter).some(Boolean);

  const change = (next: Record<string, string>) => {
    const all = new URLSearchParams(params);
    all.delete("offset");
    for (const [key, value] of Object.entries(next)) value ? all.set(key, value) : all.delete(key);
    setParams(all, { replace: true });
    setChosen(new Set());
    setEveryone(false);
  };
  const search = (event: FormEvent) => {
    event.preventDefault();
    change({ q: typed.trim() });
  };
  const columns: Column<Person>[] = [
    {
      title: t("field.name"),
      cell: (person) => (
        <>
          {filter.status === "deleted" ? (
            <bdi className="font-semibold">{nameOf(person)}</bdi>
          ) : (
            <Link
              to={`/users/${person.id}`}
              className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4"
            >
              <bdi>{nameOf(person)}</bdi>
            </Link>
          )}
          {person.full_name && (
            <span className="block text-sm text-muted">
              <Ltr>{person.username}</Ltr>
            </span>
          )}
          <span className="block text-sm text-muted md:hidden">
            <bdi>{person.plan ?? t("users.noPlan")}</bdi>
          </span>
        </>
      ),
    },
    { title: t("field.plan"), wide: true, cell: (person) => <bdi>{person.plan ?? t("users.noPlan")}</bdi> },
    { title: t("users.statusTitle"), cell: (person) => <PersonState person={person} /> },
    {
      title: t("users.ends"),
      wide: true,
      cell: (person) => (person.expires_at ? format.date(person.expires_at) : t("users.noEnd")),
    },
    {
      title: t("users.lastLogin"),
      wide: true,
      cell: (person) => (person.last_login_at ? format.ago(person.last_login_at) : t("users.never")),
    },
  ];
  const none = list.data?.total === 0 && !filtered;
  return (
    <>
      <PageHeader
        title={t("menu.users")}
        text={
          list.data && !none
            ? many(filtered ? "users.found" : "users.total", list.data.total)
            : t("users.text")
        }
        action={
          manage &&
          !none && (
            <>
              <Link to="/users/import" className={LINKS.plain}>
                {t("users.import")}
              </Link>
              <Button look="primary" onClick={() => setAdding(true)}>
                {t("users.add")}
              </Button>
            </>
          )
        }
      />
      {!none && (
        <form
          onSubmit={search}
          className="mb-4 grid items-end gap-3 rounded-card border bg-surface p-4 sm:grid-cols-2 lg:grid-cols-4"
        >
          <TextField
            type="search"
            label={t("users.search")}
            help="user_search"
            name="q"
            value={typed}
            onChange={(e) => {
              setTyped(e.target.value);
              if (!e.target.value) change({ q: "" });
            }}
          />
          <SelectField
            label={t("field.plan")}
            help="user_filter_plan"
            name="plan"
            value={filter.plan}
            onChange={(e) => change({ plan: e.target.value })}
          >
            <option value="">{t("users.allPlans")}</option>
            {plans.data?.map((plan) => (
              <option key={plan.id} value={plan.id}>
                {plan.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={t("users.statusTitle")}
            help="user_filter_status"
            name="status"
            value={filter.status}
            onChange={(e) => change({ status: e.target.value })}
          >
            <option value="">{t("users.everyone")}</option>
            {STATUSES.map((status) => (
              <option key={status} value={status}>
                {t(`users.filter.${status}`)}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={t("users.order")}
            help="user_order"
            name="sort"
            value={sort}
            onChange={(e) => change({ sort: e.target.value })}
          >
            {["name", "-last_login", "ends", "-created"].map((by) => (
              <option key={by} value={by}>
                {t(`users.sort.${by.replace("-", "")}`)}
              </option>
            ))}
          </SelectField>
          <button type="submit" className="sr-only">
            {t("common.search")}
          </button>
        </form>
      )}
      <Loaded query={list}>
        {(data) =>
          data.total === 0 ? (
            filtered ? (
              <Empty title={t("users.nobodyFound")} text={t("users.nobodyFoundText")}>
                <Button
                  onClick={() => {
                    setTyped("");
                    change({ q: "", status: "", plan: "" });
                  }}
                >
                  {t("list.clear")}
                </Button>
              </Empty>
            ) : (
              <Empty title={t("users.empty")} text={t("users.emptyText")}>
                {manage && (
                  <>
                    <Button look="primary" onClick={() => setAdding(true)}>
                      {t("users.addFirst")}
                    </Button>
                    <Link to="/users/import" className={LINKS.plain}>
                      {t("users.import")}
                    </Link>
                  </>
                )}
              </Empty>
            )
          ) : (
            <>
              {chosen.size > 0 && (
                <BulkBar
                  ids={everyone ? null : ([...chosen] as string[])}
                  filter={filter}
                  count={everyone ? data.total : chosen.size}
                  total={data.total}
                  pageFull={chosen.size === data.items.length && data.total > chosen.size && !everyone}
                  onEveryone={() => setEveryone(true)}
                  done={() => {
                    setChosen(new Set());
                    setEveryone(false);
                  }}
                />
              )}
              <Table
                caption={t("menu.users")}
                columns={columns}
                rows={data.items}
                rowKey={(person) => person.id}
                nameOf={nameOf}
                chosen={chosen}
                onChoose={
                  manage
                    ? (keys) => {
                        setChosen(keys);
                        setEveryone(false);
                      }
                    : undefined
                }
              />
              <Pager
                offset={offset}
                size={SIZE}
                total={data.total}
                onMove={(next) => {
                  change({});
                  setParams((now) => {
                    next ? now.set("offset", String(next)) : now.delete("offset");
                    return now;
                  });
                }}
              />
              {manage && (
                <p className="mt-4">
                  <Link to="/users/year-change" className={LINKS.quiet}>
                    {t("year.title")}
                  </Link>
                </p>
              )}
            </>
          )
        }
      </Loaded>
      <Modal open={adding} title={t("users.add")} onClose={() => setAdding(false)}>
        <PersonForm
          done={(result) => {
            setAdding(false);
            setMade({ name: nameOf(result.user), username: result.user.username, password: result.password });
          }}
        />
      </Modal>
      <PasswordShown made={made} title={t("users.added")} onClose={() => setMade(null)} />
    </>
  );
}

export interface Made {
  name: string;
  username: string;
  /** Empty when the admin typed it. */
  password: string | null;
}

/** The only time the password can be read. */
export function PasswordShown({
  made,
  title,
  onClose,
}: {
  made: Made | null;
  title: string;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Modal open={made !== null} title={title} onClose={onClose}>
      {made && (
        <div className="space-y-5">
          <CopyField label={t("field.userName")} value={made.username} />
          {made.password ? (
            <>
              <CopyField label={t("field.password")} value={made.password} />
              <Notice state="warning" title={t("users.onlyOnce")}>
                <p>{t("users.onlyOnceText", { name: isolate(made.name) })}</p>
              </Notice>
            </>
          ) : (
            <p>{t("users.ownPassword", { name: isolate(made.name) })}</p>
          )}
          <div className="flex flex-wrap gap-3">
            <Button look="primary" onClick={onClose}>
              {t("common.done")}
            </Button>
            <Link to={`/tools/test?user=${encodeURIComponent(made.username)}`} className={LINKS.plain}>
              {t("test.title")}
            </Link>
          </div>
        </div>
      )}
    </Modal>
  );
}

/** For adding and for changing a person. */
export function PersonForm({
  person,
  done,
}: {
  person?: PersonDetails;
  done: (result: { user: PersonDetails; password: string | null }) => void;
}) {
  const { t } = useTranslation();
  const zone = useMe().organization.time_zone;
  const plans = usePlans();
  const [more, setMore] = useState(false);
  const [own, setOwn] = useState(false);
  const [data, setData] = useState({
    full_name: person?.full_name ?? "",
    username: person?.username ?? "",
    password: "",
    plan_id: person?.plan_id ?? null,
    ends: toDay(person?.expires_at ?? null, zone),
    email: person?.email ?? "",
    phone: person?.phone ?? "",
    reference_number: person?.reference_number ?? "",
    notes: person?.notes ?? "",
  });
  const usual = plans.data?.find((plan) => plan.is_default)?.id;
  const save = useChange({
    run: async () => {
      const { password, ends, plan_id, username, ...rest } = data;
      const body: Record<string, unknown> = {
        ...rest,
        username: username.trim(),
        email: rest.email.trim() || null,
      };
      if (ends !== toDay(person?.expires_at ?? null, zone)) body.expires_at = endOfDay(ends, zone);
      if (person) {
        body.plan_id = plan_id;
        return { user: await api<PersonDetails>("PATCH", `/users/${person.id}`, body), password: null };
      }
      if (plan_id !== null) body.plan_id = plan_id || null;
      if (own) body.password = password;
      return api<{ user: PersonDetails; password: string | null }>("POST", "/users", body);
    },
    done: person ? t("common.saved") : undefined,
    refresh: ["users", "user", "checklist", "dashboard", "plans"],
    after: done,
  });
  const field = (name: "full_name" | "username" | "email" | "phone" | "reference_number") => ({
    name,
    value: data[name],
    error: save.error,
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t(person ? "common.save" : "users.add")}
      busy={save.isPending}
      error={save.error}
      fields={[
        "full_name",
        "username",
        "password",
        "plan_id",
        "expires_at",
        "email",
        "phone",
        "reference_number",
        "notes",
      ]}
    >
      <TextField label={t("field.fullName")} help="full_name" autoComplete="off" {...field("full_name")} />
      <TextField
        technical
        required
        label={t("field.userName")}
        help="user_name"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        hint={t("users.userNameHint")}
        {...field("username")}
      />
      {!person && (
        <>
          <SelectField
            label={t("field.password")}
            help="user_password"
            name="kind"
            value={own ? "own" : "made"}
            onChange={(e) => setOwn(e.target.value === "own")}
          >
            <option value="made">{t("users.makePassword")}</option>
            <option value="own">{t("users.typePassword")}</option>
          </SelectField>
          {own && (
            <PasswordField
              required
              meter
              label={t("users.passwordFor")}
              help="user_password"
              name="password"
              autoComplete="new-password"
              value={data.password}
              error={save.error}
              onChange={(e) => setData({ ...data, password: e.target.value })}
            />
          )}
        </>
      )}
      <SelectField
        label={t("field.plan")}
        help="user_plan"
        name="plan_id"
        error={save.error}
        value={data.plan_id ?? (person ? "" : (usual ?? ""))}
        onChange={(e) => setData({ ...data, plan_id: e.target.value || (person ? null : "") })}
      >
        <option value="">{t("users.noPlan")}</option>
        {plans.data?.map((plan) => (
          <option key={plan.id} value={plan.id}>
            {plan.name}
          </option>
        ))}
      </SelectField>
      <TextField
        type="date"
        label={t("field.endsOn")}
        help="user_ends"
        name="expires_at"
        error={save.error}
        hint={t("users.endsHint")}
        value={data.ends}
        onChange={(e) => setData({ ...data, ends: e.target.value })}
      />
      <Advanced
        title={t("users.more")}
        open={more}
        onToggle={() => setMore(!more)}
        changed={Boolean(data.email || data.phone || data.reference_number || data.notes)}
        changedText={t("users.moreFilled")}
      >
        <TextField
          technical
          type="email"
          label={t("field.email")}
          help="user_email"
          autoComplete="off"
          {...field("email")}
        />
        <TextField
          technical
          type="tel"
          label={t("field.phone")}
          help="user_phone"
          autoComplete="off"
          {...field("phone")}
        />
        <TextField
          label={t("field.referenceNumber")}
          help="reference_number"
          {...field("reference_number")}
        />
        <NoteField
          label={t("field.notes")}
          help="user_notes"
          name="notes"
          error={save.error}
          value={data.notes}
          onChange={(notes) => setData({ ...data, notes })}
        />
      </Advanced>
    </Form>
  );
}

type Filter = { q: string; status: string; plan: string };

function BulkBar({
  ids,
  filter,
  count,
  total,
  pageFull,
  onEveryone,
  done,
}: {
  ids: string[] | null;
  filter: Filter;
  count: number;
  total: number;
  pageFull: boolean;
  onEveryone: () => void;
  done: () => void;
}) {
  const { t } = useTranslation();
  const many = useMany();
  const { confirm } = useHelpers();
  const plans = usePlans();
  const [asking, setAsking] = useState<"move" | "extend" | null>(null);
  const [plan, setPlan] = useState("");
  const [seconds, setSeconds] = useState<number | null>(7 * DAY);
  const run = useChange({
    run: (body: Record<string, unknown>) => {
      const some = Object.fromEntries(Object.entries(filter).filter(([, value]) => value));
      return api<Changed>("POST", "/users/bulk", {
        ...body,
        confirm: count,
        ...(ids ? { ids } : { filter: some }),
      });
    },
    done: (result) =>
      many("users.changed", result.changed) +
      (result.skipped ? ` ${many("users.skipped", result.skipped)}` : ""),
    undo,
    refresh: ["users", "user", "plans", "dashboard"],
    after: () => {
      setAsking(null);
      done();
    },
  });
  const ask = async (action: string, danger = false) => {
    const question = {
      title: many(`users.bulk.${action}.title`, count),
      text: t(`users.bulk.${action}.text`),
      button: many(`users.bulk.${action}.button`, count),
      danger,
    };
    if (await confirm(question)) run.mutate({ action });
  };
  const deleted = filter.status === "deleted";
  return (
    <div className="sticky top-18 z-10 mb-4 space-y-3 rounded-card border border-primary bg-surface p-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="font-semibold" role="status">
          {many("users.chosen", count)}
        </p>
        {pageFull && (
          <Button look="quiet" onClick={onEveryone}>
            {many("users.chooseAll", total)}
          </Button>
        )}
        <Button look="quiet" onClick={done}>
          {t("list.clearChoice")}
        </Button>
      </div>
      <div className="flex flex-wrap gap-2">
        {deleted ? (
          <Button busy={run.isPending} onClick={() => run.mutate({ action: "restore" })}>
            {t("users.restore")}
          </Button>
        ) : (
          <>
            <Button onClick={() => setAsking("move")}>{t("users.move")}</Button>
            <Button onClick={() => setAsking("extend")}>{t("users.extend")}</Button>
            <Button busy={run.isPending} onClick={() => ask("pause")}>
              {t("users.pause")}
            </Button>
            <Button busy={run.isPending} onClick={() => ask("disable")}>
              {t("users.disable")}
            </Button>
            <Button busy={run.isPending} onClick={() => run.mutate({ action: "enable" })}>
              {t("users.enable")}
            </Button>
            <Button look="danger" busy={run.isPending} onClick={() => ask("delete", true)}>
              {t("common.delete")}
            </Button>
          </>
        )}
      </div>
      <ErrorBox error={asking ? null : run.error} />
      <Modal open={asking === "move"} title={t("users.move")} onClose={() => setAsking(null)}>
        <Form
          onSubmit={() => run.mutate({ action: "move", plan_id: plan })}
          button={many("users.bulk.move.button", count)}
          busy={run.isPending}
          error={run.error}
          fields={["plan_id"]}
        >
          <SelectField
            required
            label={t("users.newPlan")}
            help="user_plan"
            name="plan_id"
            error={run.error}
            value={plan}
            onChange={(e) => setPlan(e.target.value)}
          >
            <option value="">{t("common.choose")}</option>
            {plans.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectField>
        </Form>
      </Modal>
      <Modal
        open={asking === "extend"}
        title={t("users.extend")}
        text={t("users.extendText")}
        onClose={() => setAsking(null)}
      >
        <Form
          onSubmit={() => run.mutate({ action: "extend", days: Math.ceil((seconds ?? DAY) / DAY) })}
          button={many("users.bulk.extend.button", count)}
          busy={run.isPending}
          error={run.error}
          fields={["days"]}
        >
          <ExtendField value={seconds} onChange={setSeconds} error={run.error} />
        </Form>
      </Modal>
    </div>
  );
}

export function ExtendField({
  value,
  onChange,
  error,
}: {
  value: number | null;
  onChange: (seconds: number | null) => void;
  error: unknown;
}) {
  const { t } = useTranslation();
  return (
    <DurationField
      label={t("users.extendBy")}
      help="extend_by"
      name="days"
      error={error}
      empty={t("common.choose")}
      usual={[7, 30, 90, 180, 365].map((days) => days * DAY)}
      value={value}
      onChange={onChange}
    />
  );
}
