import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";
import { useMay } from "../app/me";
import { Button, Card, ErrorBox, Ltr, Notice, PageHeader, State } from "../components/basics";
import { CheckField, ChoiceField, NumberField, PasswordField } from "../components/fields";
import { Form } from "../components/form";
import { Facts, Loaded, Table, useGet } from "../components/lists";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Changed, type Limits, type LoginEvent, type PersonDetails, type Plan } from "../lib/api";
import { useFormat, useMany, useTime } from "../lib/format";
import { type Outcome, useTold } from "./live";
import { Reason } from "./reasons";
import { UsageCards, UsageDays, UserConnections, useUsage } from "./usage";
import { ExtendField, isolate, nameOf, PasswordShown, PersonForm, PersonState, undo } from "./users";

const REFRESH = ["users", "user", "dashboard", "plans"];
const DAY = 86_400;

export function UserPage() {
  const { id } = useParams();
  const person = useGet<PersonDetails>(["user", id], `/users/${id}`);
  return <Loaded query={person}>{(data) => <Details key={data.id} person={data} />}</Loaded>;
}

function Details({ person }: { person: PersonDetails }) {
  const { t } = useTranslation();
  const many = useMany();
  const format = useFormat();
  const navigate = useNavigate();
  const { confirm } = useHelpers();
  const manage = useMay("users.manage");
  const support = useMay("users.support");
  const [open, setOpen] = useState<"edit" | "password" | "extend" | "limits" | null>(null);
  const [made, setMade] = useState<string | null>(null);
  const [seconds, setSeconds] = useState<number | null>(7 * DAY);
  const name = isolate(nameOf(person));
  useTitle(nameOf(person));
  const logins = useGet<LoginEvent[]>(["user", person.id, "logins"], `/users/${person.id}/logins`);

  const usage = useUsage(person.id);
  const control = useMay("sessions.control");
  const { tell, box } = useTold();
  const give = useChange({
    run: (body: object | null) =>
      api<Changed>(
        "POST",
        `/users/${person.id}/${body ? "add-allowance" : "reset-usage"}`,
        body ?? undefined,
      ),
    done: t("common.saved"),
    undo,
    refresh: REFRESH,
  });
  const cut = useChange({
    run: () => api<{ results: { result: Outcome }[] }>("POST", `/users/${person.id}/disconnect`),
    refresh: [...REFRESH, "sessions"],
    after: ({ results }) => {
      const worst = results.find((r) => !["done", "over"].includes(r.result)) ?? results[0];
      tell(worst?.result ?? "over", "disconnect");
    },
  });
  const askCut = async () => {
    const question = {
      title: t("live.disconnectTitle", { name }),
      text: t("live.disconnectText"),
      button: t("live.disconnect"),
      danger: true,
    };
    if (await confirm(question)) cut.mutate(undefined);
  };
  const askReset = async () => {
    const question = {
      title: t("usage.resetTitle", { name }),
      text: t("usage.resetText"),
      button: t("usage.reset"),
    };
    if (await confirm(question)) give.mutate(null);
  };
  const act = useChange({
    run: (action: string) =>
      api<Changed>("POST", "/users/bulk", { action, ids: [person.id], confirm: 1 }).then((r) => ({
        ...r,
        action,
      })),
    done: (result) => t(`users.one.${result.action}.done`, { name }),
    undo,
    refresh: REFRESH,
    after: (result) => {
      if (result.action === "delete") navigate("/users");
    },
  });
  const extend = useChange({
    run: () =>
      api<Changed>("POST", `/users/${person.id}/extend`, { days: Math.ceil((seconds ?? DAY) / DAY) }),
    done: t("common.saved"),
    undo,
    refresh: REFRESH,
    after: () => setOpen(null),
  });
  const ask = async (action: "pause" | "disable" | "delete") => {
    const question = {
      title: t(`users.one.${action}.title`, { name }),
      text: t(`users.bulk.${action}.text`),
      button: t(action === "delete" ? "common.delete" : `users.${action}`),
      danger: action === "delete",
    };
    if (await confirm(question)) act.mutate(action);
  };
  const stopped = person.status === "paused" || person.status === "disabled";
  return (
    <>
      <PageHeader
        back={{ to: "/users", label: t("menu.users") }}
        title={<bdi>{nameOf(person)}</bdi>}
        text={<PersonState person={person} />}
        action={
          <>
            {control && person.online && (
              <Button busy={cut.isPending} onClick={askCut}>
                {t("usage.disconnectNow")}
              </Button>
            )}
            {manage && <Button onClick={() => setOpen("edit")}>{t("common.edit")}</Button>}
          </>
        }
      />
      {(support || manage) && (
        <div className="mb-4 flex flex-wrap gap-2">
          <Button onClick={() => setOpen("password")}>{t("users.resetPassword")}</Button>
          {usage.data && usage.data.data.limit !== null && (
            <Button busy={give.isPending} onClick={() => give.mutate({ bytes: 1_000_000_000 })}>
              {t("usage.addData")}
            </Button>
          )}
          {usage.data && usage.data.time.limit !== null && (
            <Button busy={give.isPending} onClick={() => give.mutate({ seconds: 3600 })}>
              {t("usage.addTime")}
            </Button>
          )}
          {usage.data && (usage.data.data.limit !== null || usage.data.time.limit !== null) && (
            <Button busy={give.isPending} onClick={askReset}>
              {t("usage.reset")}
            </Button>
          )}
          {person.expires_at && <Button onClick={() => setOpen("extend")}>{t("users.extend")}</Button>}
          {manage &&
            (stopped ? (
              <Button look="primary" busy={act.isPending} onClick={() => act.mutate("enable")}>
                {t(person.status === "paused" ? "users.resume" : "users.enable")}
              </Button>
            ) : (
              <>
                <Button busy={act.isPending} onClick={() => ask("pause")}>
                  {t("users.pause")}
                </Button>
                <Button busy={act.isPending} onClick={() => ask("disable")}>
                  {t("users.disable")}
                </Button>
              </>
            ))}
          {manage && (
            <Button busy={act.isPending} onClick={() => ask("delete")}>
              {t("common.delete")}
            </Button>
          )}
        </div>
      )}
      <div className="mb-4 empty:hidden">
        <ErrorBox error={act.error ?? give.error ?? cut.error} />
      </div>
      <Loaded query={usage}>{(data) => <UsageCards usage={data} />}</Loaded>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={t("users.about")}>
          <Facts
            items={[
              [t("field.userName"), <Ltr key="u">{person.username}</Ltr>],
              [t("field.plan"), <bdi key="p">{person.plan ?? t("users.noPlan")}</bdi>],
              [t("users.ends"), person.expires_at ? format.date(person.expires_at) : t("users.noEnd")],
              [
                t("users.lastLogin"),
                person.last_login_at ? format.dateTime(person.last_login_at) : t("users.never"),
              ],
              ...optional(
                t("users.pausedUntil"),
                person.paused_until && format.dateTime(person.paused_until),
              ),
              ...optional(t("field.email"), person.email && <Ltr key="e">{person.email}</Ltr>),
              ...optional(t("field.phone"), person.phone && <Ltr key="t">{person.phone}</Ltr>),
              ...optional(t("field.referenceNumber"), person.reference_number),
              ...optional(
                t("field.notes"),
                person.notes && (
                  <span key="n" dir="auto" className="whitespace-pre-wrap">
                    {person.notes}
                  </span>
                ),
              ),
              [t("users.created"), format.date(person.created_at)],
            ]}
          />
        </Card>
        <div className="space-y-4">
          <LimitsCard person={person} onEdit={manage ? () => setOpen("limits") : undefined} />
          <MethodsCard person={person} />
        </div>
      </div>
      {usage.data && <UsageDays usage={usage.data} />}
      <UserConnections id={person.id} />
      <h2 className="mt-8 mb-3 text-xl leading-7 font-semibold">{t("users.logins")}</h2>
      <Loaded query={logins}>
        {(rows) =>
          rows.length === 0 ? (
            <p className="text-muted">{t("users.noLogins")}</p>
          ) : (
            <Table
              caption={t("users.logins")}
              rows={rows}
              rowKey={(row) => `${row.at} ${row.mac}`}
              columns={[
                {
                  title: t("users.result"),
                  cell: (row) => <Reason code={row.reason} accepted={row.accepted} />,
                },
                {
                  title: t("users.when"),
                  cell: (row) => <span className="whitespace-nowrap">{format.ago(row.at)}</span>,
                },
                {
                  title: t("users.where"),
                  wide: true,
                  cell: (row) => (row.test ? t("users.testLogin") : <bdi>{row.device ?? "–"}</bdi>),
                },
                {
                  title: t("users.device"),
                  wide: true,
                  cell: (row) => (row.mac ? <Ltr mono>{row.mac}</Ltr> : "–"),
                },
              ]}
            />
          )
        }
      </Loaded>
      {box}
      <Modal open={open === "edit"} title={t("users.edit")} onClose={() => setOpen(null)}>
        <PersonForm person={person} done={() => setOpen(null)} />
      </Modal>
      <Modal
        open={open === "password"}
        title={t("users.resetPassword")}
        text={t("users.resetText", { name })}
        onClose={() => setOpen(null)}
      >
        <NewPassword
          person={person}
          done={(password) => {
            setOpen(null);
            if (password) setMade(password);
          }}
        />
      </Modal>
      <PasswordShown
        title={t("users.newPasswordMade")}
        made={made ? { name: nameOf(person), username: person.username, password: made } : null}
        onClose={() => setMade(null)}
      />
      <Modal
        open={open === "extend"}
        title={t("users.extend")}
        text={t("users.extendText")}
        onClose={() => setOpen(null)}
      >
        <Form
          onSubmit={() => extend.mutate(undefined)}
          button={many("users.extendButton", Math.ceil((seconds ?? DAY) / DAY))}
          busy={extend.isPending}
          error={extend.error}
          fields={["days"]}
        >
          <ExtendField value={seconds} onChange={setSeconds} error={extend.error} />
        </Form>
      </Modal>
      <Modal
        open={open === "limits"}
        title={t("limits.title")}
        text={t("limits.text")}
        onClose={() => setOpen(null)}
      >
        <LimitsForm person={person} done={() => setOpen(null)} />
      </Modal>
    </>
  );
}

const optional = (name: string, value: ReactNode): [string, ReactNode][] => (value ? [[name, value]] : []);

function LimitsCard({ person, onEdit }: { person: PersonDetails; onEdit?: () => void }) {
  const { t } = useTranslation();
  const format = useFormat();
  const time = useTime();
  const plans = useGet<Plan[]>(["plans"], "/plans");
  const plan = plans.data?.find((p) => p.id === person.plan_id);
  const { limits } = person;
  const line = (
    name: string,
    own: number | null,
    free: boolean,
    usual: number | null | undefined,
    show: (v: number) => string,
  ) => {
    const now = free ? null : (own ?? usual ?? null);
    const special = free || own !== null;
    return [
      t(`limits.${name}`),
      <span key={name}>
        {now === null ? t("common.unlimited") : show(now)}{" "}
        {special && <span className="text-sm text-info">({t("limits.own")})</span>}
      </span>,
    ] as [string, ReactNode];
  };
  const speed = limits.unlimited.includes("speed");
  return (
    <Card title={t("limits.title")}>
      <Facts
        items={[
          line("down", limits.down_kbps, speed, plan?.down_kbps, format.speed),
          line("up", limits.up_kbps, speed, plan?.up_kbps, format.speed),
          line(
            "devices",
            limits.max_devices,
            limits.unlimited.includes("devices"),
            plan?.max_devices,
            format.number,
          ),
          line(
            "data",
            limits.data_limit_bytes,
            limits.unlimited.includes("data"),
            plan?.data_limit_bytes,
            format.bytes,
          ),
          line(
            "time",
            limits.time_limit_seconds,
            limits.unlimited.includes("time"),
            plan?.time_limit_seconds,
            time,
          ),
        ]}
      />
      {onEdit && (
        <Button className="mt-4" onClick={onEdit}>
          {t("limits.change")}
        </Button>
      )}
    </Card>
  );
}

/** Which ways of connecting work with the password as it is stored now. */
function MethodsCard({ person }: { person: PersonDetails }) {
  const { t } = useTranslation();
  const ways = ["secure_wifi", "guest_page", "vpn", "old_vpn"] as const;
  const works = {
    guest_page: person.works_with.includes("pap"),
    secure_wifi: person.works_with.includes("mschap"),
    vpn: person.works_with.includes("mschap"),
    old_vpn: person.works_with.includes("chap"),
  };
  return (
    <Card title={t("methods.title")}>
      <ul className="space-y-2">
        {ways.map((way) => (
          <li key={way}>
            <State state={works[way] ? "ok" : "unknown"}>
              {t(`methods.${way}`)}: {t(works[way] ? "common.yes" : "common.no")}
            </State>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-muted">{t(`methods.kind.${person.password_kind ?? "none"}`)}</p>
    </Card>
  );
}

function NewPassword({ person, done }: { person: PersonDetails; done: (password: string | null) => void }) {
  const { t } = useTranslation();
  const [kind, setKind] = useState<"made" | "own" | "vpn">("made");
  const [password, setPassword] = useState("");
  const save = useChange({
    run: () =>
      api<{ password: string | null }>("POST", `/users/${person.id}/reset-password`, {
        kind: kind === "vpn" ? "vpn" : "normal",
        password: kind === "own" ? password : null,
      }),
    done: t("common.saved"),
    refresh: ["user"],
    after: (result) => done(result.password),
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t("users.resetPassword")}
      busy={save.isPending}
      error={save.error}
      fields={["password"]}
    >
      <ChoiceField
        label={t("field.newPassword")}
        help="password_kind"
        name="kind"
        value={kind}
        onChange={setKind}
        choices={[
          { value: "made", title: t("users.makePassword"), text: t("users.makePasswordText") },
          { value: "own", title: t("users.typePassword") },
          { value: "vpn", title: t("users.vpnPassword"), text: t("users.vpnPasswordText") },
        ]}
      />
      {kind === "own" && (
        <PasswordField
          required
          meter
          label={t("users.passwordFor")}
          help="user_password"
          name="password"
          autoComplete="new-password"
          value={password}
          error={save.error}
          onChange={(e) => setPassword(e.target.value)}
        />
      )}
    </Form>
  );
}

function LimitsForm({ person, done }: { person: PersonDetails; done: () => void }) {
  const { t } = useTranslation();
  const [data, setData] = useState<Limits>(person.limits);
  const save = useChange({
    run: (limits: Limits) => api("PUT", `/users/${person.id}/overrides`, limits),
    done: t("common.saved"),
    refresh: ["user"],
    after: done,
  });
  const EMPTY = {
    speed: { down_kbps: null, up_kbps: null },
    devices: { max_devices: null },
    data: { data_limit_bytes: null },
    time: { time_limit_seconds: null },
  };
  const free = (name: keyof typeof EMPTY) => ({
    checked: data.unlimited.includes(name),
    onChange: (on: boolean) =>
      setData({
        ...data,
        ...(on && EMPTY[name]),
        unlimited: on ? [...data.unlimited, name] : data.unlimited.filter((v) => v !== name),
      }),
  });
  const none: Limits = {
    down_kbps: null,
    up_kbps: null,
    max_devices: null,
    data_limit_bytes: null,
    time_limit_seconds: null,
    unlimited: [],
  };
  const own = JSON.stringify(person.limits) !== JSON.stringify(none);
  return (
    <Form
      onSubmit={() => save.mutate(data)}
      button={t("common.save")}
      busy={save.isPending}
      error={save.error}
      fields={["down_kbps", "up_kbps", "max_devices", "data_limit_bytes", "time_limit_seconds"]}
      extra={
        own && (
          <Button onClick={() => save.mutate(none)} busy={save.isPending}>
            {t("limits.remove")}
          </Button>
        )
      }
    >
      <Notice>
        <p>{t("limits.nextLogin")}</p>
      </Notice>
      <CheckField label={t("limits.noSpeedLimit")} help="no_speed_limit" name="speed" {...free("speed")} />
      {!data.unlimited.includes("speed") && (
        <div className="grid grid-cols-2 gap-3">
          {(["down", "up"] as const).map((way) => (
            <NumberField
              key={way}
              label={t(`limits.${way}`)}
              help={way === "down" ? "download_speed" : "upload_speed"}
              name={`${way}_kbps`}
              error={save.error}
              unit="Mbps"
              factor={1000}
              empty={t("limits.asPlan")}
              value={data[`${way}_kbps`]}
              onChange={(value) => setData({ ...data, [`${way}_kbps`]: value })}
            />
          ))}
        </div>
      )}
      <CheckField
        label={t("limits.noDeviceLimit")}
        help="no_device_limit"
        name="devices"
        {...free("devices")}
      />
      {!data.unlimited.includes("devices") && (
        <NumberField
          label={t("limits.devices")}
          help="devices_at_once"
          name="max_devices"
          error={save.error}
          empty={t("limits.asPlan")}
          value={data.max_devices}
          onChange={(value) => setData({ ...data, max_devices: value })}
        />
      )}
      <CheckField label={t("limits.noDataLimit")} help="no_data_limit" name="data" {...free("data")} />
      {!data.unlimited.includes("data") && (
        <NumberField
          label={t("plans.data")}
          help="own_data"
          name="data_limit_bytes"
          unit="GB"
          factor={1_000_000_000}
          error={save.error}
          empty={t("limits.asPlan")}
          value={data.data_limit_bytes}
          onChange={(value) => setData({ ...data, data_limit_bytes: value })}
        />
      )}
      <CheckField label={t("limits.noTimeLimit")} help="no_time_limit" name="time" {...free("time")} />
      {!data.unlimited.includes("time") && (
        <NumberField
          label={t("plans.time")}
          help="own_time"
          name="time_limit_seconds"
          unit={t("duration.names.hours")}
          factor={3600}
          error={save.error}
          empty={t("limits.asPlan")}
          value={data.time_limit_seconds}
          onChange={(value) => setData({ ...data, time_limit_seconds: value })}
        />
      )}
    </Form>
  );
}
