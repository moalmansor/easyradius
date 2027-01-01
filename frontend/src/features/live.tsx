import { useInfiniteQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { useMay } from "../app/me";
import { Button, Card, Empty, ErrorBox, LINKS, Loading, Ltr, Notice, PageHeader } from "../components/basics";
import { NumberField, SelectField, TextField } from "../components/fields";
import { Form } from "../components/form";
import { type Column, Loaded, Pager, Table, useGet } from "../components/lists";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { type ApiError, api, type LoginEvent, type Site } from "../lib/api";
import { useFormat, useMany, useTime } from "../lib/format";
import { useDevices, useSites } from "./devices";
import { Reason } from "./reasons";
import { isolate } from "./users";

const SIZE = 50;
const REFRESH = ["sessions", "user", "users", "dashboard"];

export interface Connection {
  id: number;
  user_id: string | null;
  name: string;
  username: string | null;
  kind: "person" | "voucher" | null;
  started: string;
  ended: string | null;
  seconds: number;
  bytes_down: number;
  bytes_up: number;
  device_id: string | null;
  device: string | null;
  site: string | null;
  ip: string | null;
  mac: string | null;
  speed: "normal" | "slow" | "custom";
  end: "router" | "restart" | "silence" | null;
  cause: string | null;
  can_disconnect: boolean;
  can_change_speed: boolean;
}
export type Outcome = "done" | "refused" | "no_answer" | "failed" | "not_supported" | "over";

/** Who it is. A name leads to its page, a code to the list of vouchers. */
export function Who({ of }: { of: { user_id: string | null; name: string; kind?: string | null } }) {
  const { t } = useTranslation();
  const name = of.name || t("live.nobody");
  if (!of.user_id) return <bdi className="font-semibold">{name}</bdi>;
  const voucher = of.kind === "voucher";
  return (
    <Link
      to={voucher ? `/guests/vouchers?q=${encodeURIComponent(of.name)}` : `/users/${of.user_id}`}
      className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4"
    >
      <bdi>{voucher ? t("live.voucher", { code: `\u2066${name}\u2069` }) : name}</bdi>
    </Link>
  );
}

/** Says in plain words what the router answered. Nothing is hidden when it didn't work. */
export function useTold() {
  const { t } = useTranslation();
  const { say } = useHelpers();
  const [told, setTold] = useState<{ result: Outcome; kind: string; again?: () => void } | null>(null);
  const tell = (result: Outcome, kind: "disconnect" | "speed", again?: () => void) =>
    result === "done" ? say(t(`live.${kind}Done`)) : setTold({ result, kind, again });
  const box = (
    <Modal open={told !== null} title={t("live.notDone")} onClose={() => setTold(null)}>
      {told && (
        <div className="space-y-5">
          <Notice state="warning" title={t(`live.result.${told.result}.title`)}>
            <p>{t(`live.result.${told.result}.fix`)}</p>
          </Notice>
          <div className="flex flex-wrap gap-3">
            {told.again && (
              <Button
                look="primary"
                onClick={() => {
                  setTold(null);
                  told.again?.();
                }}
              >
                {t("live.disconnectInstead")}
              </Button>
            )}
            <Button onClick={() => setTold(null)}>{t("common.close")}</Button>
          </div>
        </div>
      )}
    </Modal>
  );
  return { tell, box };
}

export function LivePage() {
  const { t } = useTranslation();
  const many = useMany();
  const [paused, setPaused] = useState(false);
  const [params, setParams] = useSearchParams();
  const [typed, setTyped] = useState(params.get("q") ?? "");
  const sites = useSites();
  const q = params.get("q") ?? "";
  const site = params.get("site") ?? "";
  const offset = Number(params.get("offset")) || 0;
  const query = new URLSearchParams({ limit: String(SIZE), offset: String(offset) });
  if (q) query.set("q", q);
  if (site) query.set("site", site);
  const list = useGet<{ items: Connection[]; total: number }>(
    ["sessions", "live", query.toString()],
    `/sessions/live?${query}`,
    { every: paused ? 0 : 10_000 },
  );
  useTitle(t("menu.live"));
  const change = (next: Record<string, string>) => {
    const all = new URLSearchParams(params);
    all.delete("offset");
    for (const [key, value] of Object.entries(next)) value ? all.set(key, value) : all.delete(key);
    setParams(all, { replace: true });
  };
  const filtered = Boolean(q || site);
  return (
    <>
      <PageHeader
        title={t("menu.live")}
        text={
          list.data && (
            <>
              {many("live.online", list.data.total)} {t(paused ? "live.isPaused" : "live.byItself")}
            </>
          )
        }
        action={
          <>
            <Button aria-pressed={paused} onClick={() => setPaused(!paused)}>
              {t(paused ? "live.goOn" : "live.pause")}
            </Button>
            <Link to="/sessions/history" className={LINKS.plain}>
              {t("live.history")}
            </Link>
          </>
        }
      />
      {(filtered || (list.data?.total ?? 0) > 0) && (
        <Card className="mb-4">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              change({ q: typed.trim() });
            }}
            className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-3"
          >
            <TextField
              type="search"
              label={t("field.search")}
              help="live_search"
              name="q"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
            <SitePicker sites={sites.data} value={site} onChange={(value) => change({ site: value })} />
            <div className="flex flex-wrap gap-2">
              <Button type="submit" look="primary">
                {t("common.search")}
              </Button>
              {filtered && (
                <Button
                  onClick={() => {
                    setTyped("");
                    change({ q: "", site: "" });
                  }}
                >
                  {t("list.clear")}
                </Button>
              )}
            </div>
          </form>
        </Card>
      )}
      <Loaded query={list}>
        {(data) =>
          data.items.length === 0 ? (
            <Empty
              title={t(filtered ? "live.nobodyFound" : "live.empty")}
              text={t(filtered ? "live.nobodyFoundText" : "live.emptyText")}
            >
              {!filtered && (
                <Link to="/sessions/history?view=logins" className={LINKS.primary}>
                  {t("live.seeLogins")}
                </Link>
              )}
            </Empty>
          ) : (
            <>
              <LiveTable rows={data.items} />
              <Pager
                offset={offset}
                size={SIZE}
                total={data.total}
                onMove={(next) => change({ offset: next ? String(next) : "" })}
              />
            </>
          )
        }
      </Loaded>
      <h2 className="mt-8 mb-3 text-xl leading-7 font-semibold">{t("live.failed")}</h2>
      <FailedNow paused={paused} />
    </>
  );
}

export function SitePicker({
  sites,
  value,
  onChange,
}: {
  sites: Site[] | undefined;
  value: string;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation();
  if (!sites || sites.length < 2) return null;
  return (
    <SelectField
      label={t("devices.site")}
      help="site_filter"
      name="site"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <option value="">{t("live.allSites")}</option>
      {sites.map((site) => (
        <option key={site.id} value={site.id}>
          {site.name}
        </option>
      ))}
    </SelectField>
  );
}

/** Also on the page of one person. */
export function LiveTable({ rows, own }: { rows: Connection[]; own?: boolean }) {
  const { t } = useTranslation();
  const format = useFormat();
  const time = useTime();
  const control = useMay("sessions.control");
  const { confirm } = useHelpers();
  const { tell, box } = useTold();
  const [speed, setSpeed] = useState<Connection | null>(null);
  const cut = useChange({
    run: (row: Connection) => api<{ result: Outcome }>("POST", `/sessions/${row.id}/disconnect`),
    refresh: REFRESH,
    after: ({ result }) => tell(result, "disconnect"),
  });
  const ask = async (row: Connection) => {
    const question = {
      title: t("live.disconnectTitle", { name: isolate(row.name || t("live.nobody")) }),
      text: t("live.disconnectText"),
      button: t("live.disconnect"),
      danger: true,
    };
    if (await confirm(question)) cut.mutate(row);
  };
  const columns: Column<Connection>[] = [
    ...(own
      ? []
      : [
          {
            title: t("live.who"),
            cell: (row: Connection) => (
              <>
                <Who of={row} />
                <span className="block text-sm text-muted md:hidden">
                  {time(row.seconds)} · {format.bytes(row.bytes_down + row.bytes_up)}
                </span>
                {row.speed !== "normal" && (
                  <span className="block text-sm text-warning">{t(`live.speed.${row.speed}`)}</span>
                )}
              </>
            ),
          },
        ]),
    {
      title: t("live.since"),
      wide: !own,
      cell: (row) => (
        <span className="whitespace-nowrap" title={format.dateTime(row.started)}>
          {time(row.seconds)}
        </span>
      ),
    },
    {
      title: t("users.where"),
      wide: true,
      cell: (row) => (
        <>
          <bdi>{row.device ?? "–"}</bdi>
          {row.site && (
            <span className="block text-sm text-muted">
              <bdi>{row.site}</bdi>
            </span>
          )}
        </>
      ),
    },
    {
      title: t("live.address"),
      wide: true,
      cell: (row) => (
        <>
          <Ltr mono>{row.ip ?? "–"}</Ltr>
          {row.mac && (
            <span className="block text-sm text-muted">
              <Ltr mono>{row.mac}</Ltr>
            </span>
          )}
        </>
      ),
    },
    {
      title: t("live.data"),
      wide: true,
      cell: (row) => <span className="whitespace-nowrap">{format.bytes(row.bytes_down + row.bytes_up)}</span>,
    },
    ...(control
      ? [
          {
            title: t("list.actions"),
            cell: (row: Connection) => (
              <div className="flex flex-wrap gap-2">
                <Button
                  busy={cut.isPending && cut.variables?.id === row.id}
                  onClick={() => (row.can_disconnect ? void ask(row) : tell("not_supported", "disconnect"))}
                >
                  {t("live.disconnect")}
                </Button>
                <Button onClick={() => setSpeed(row)}>{t("live.changeSpeed")}</Button>
              </div>
            ),
          },
        ]
      : []),
  ];
  return (
    <>
      <div className="mb-3 empty:hidden">
        <ErrorBox error={cut.error} />
      </div>
      <Table caption={t("menu.live")} columns={columns} rows={rows} rowKey={(row) => row.id} />
      <Modal
        open={speed !== null}
        title={t("live.speedTitle", { name: isolate(speed?.name || t("live.nobody")) })}
        text={t("live.speedText")}
        onClose={() => setSpeed(null)}
      >
        {speed && (
          <SpeedForm
            row={speed}
            done={(result) => {
              const row = speed;
              setSpeed(null);
              const instead = result !== "over" && row.can_disconnect ? () => cut.mutate(row) : undefined;
              tell(result, "speed", instead);
            }}
          />
        )}
      </Modal>
      {box}
    </>
  );
}

function SpeedForm({ row, done }: { row: Connection; done: (result: Outcome) => void }) {
  const { t } = useTranslation();
  const [data, setData] = useState<{ down_kbps: number | null; up_kbps: number | null }>({
    down_kbps: null,
    up_kbps: null,
  });
  const save = useChange({
    run: (body: object) => api<{ result: Outcome }>("POST", `/sessions/${row.id}/speed`, body),
    refresh: REFRESH,
    after: ({ result }) => done(result),
  });
  if (!row.can_change_speed)
    return (
      <div className="space-y-5">
        <Notice state="warning" title={t("live.result.not_supported.title")}>
          <p>{t("live.noSpeed")}</p>
        </Notice>
      </div>
    );
  return (
    <Form
      onSubmit={() => save.mutate(data)}
      button={t("live.changeSpeed")}
      busy={save.isPending}
      error={save.error}
      fields={["down_kbps", "up_kbps"]}
      extra={
        row.speed !== "normal" && (
          <Button busy={save.isPending} onClick={() => save.mutate({ normal: true })}>
            {t("live.speedOfPlan")}
          </Button>
        )
      }
    >
      <div className="grid grid-cols-2 gap-3">
        {(["down", "up"] as const).map((way) => (
          <NumberField
            key={way}
            required
            label={t(`limits.${way}`)}
            help={way === "down" ? "download_speed" : "upload_speed"}
            name={`${way}_kbps`}
            unit="Mbps"
            factor={1000}
            error={save.error}
            value={data[`${way}_kbps`]}
            onChange={(value) => setData({ ...data, [`${way}_kbps`]: value })}
          />
        ))}
      </div>
      <p className="text-sm text-muted">{t("live.speedHint")}</p>
    </Form>
  );
}

type Login = LoginEvent & { username: string | null; user_id: string | null; site: string | null };

function useLoginColumns(): Column<Login>[] {
  const { t } = useTranslation();
  const format = useFormat();
  return [
    {
      title: t("live.who"),
      cell: (row) => (
        <>
          <Who of={{ user_id: row.user_id, name: row.username ?? "" }} />
          <span className="block text-sm text-muted">{format.dateTime(row.at)}</span>
        </>
      ),
    },
    { title: t("live.reasonAndFix"), cell: (row) => <Reason code={row.reason} accepted={row.accepted} /> },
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
  ];
}

const loginKey = (row: Login) => `${row.at} ${row.username} ${row.mac}`;

function FailedNow({ paused }: { paused: boolean }) {
  const { t } = useTranslation();
  const columns = useLoginColumns();
  const list = useGet<{ items: Login[] }>(["sessions", "failed"], "/logins?result=failed&limit=10", {
    every: paused ? 0 : 10_000,
  });
  return (
    <Loaded query={list}>
      {({ items }) =>
        items.length === 0 ? (
          <p className="text-muted">{t("live.noFailed")}</p>
        ) : (
          <>
            <Table caption={t("live.failed")} columns={columns} rows={items} rowKey={loginKey} />
            <Link to="/sessions/history?view=logins&result=failed" className={LINKS.quiet}>
              {t("live.allFailed")}
            </Link>
          </>
        )
      }
    </Loaded>
  );
}

const DAYS = ["1", "7", "30", "90", ""];

/** Every sign-in and every connection, as long as they are kept. */
export function HistoryPage() {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const time = useTime();
  const sites = useSites();
  const devices = useDevices();
  const [params, setParams] = useSearchParams();
  const [typed, setTyped] = useState(params.get("q") ?? "");
  const view = params.get("view") === "logins" ? "logins" : "connections";
  const days = params.get("days") ?? "7";
  const now = {
    q: params.get("q") ?? "",
    site: params.get("site") ?? "",
    device: params.get("device") ?? "",
    user: params.get("user") ?? "",
    result: view === "logins" ? (params.get("result") ?? "") : "",
  };
  useTitle(t("live.history"));
  const list = useInfiniteQuery<
    { items: (Login | Connection)[]; more: string | null },
    ApiError,
    { pages: { items: (Login | Connection)[] }[] },
    unknown[],
    string
  >({
    queryKey: ["sessions", view, now, days],
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams(Object.entries(now).filter(([, value]) => value));
      if (days) query.set("since", new Date(Date.now() - Number(days) * 86_400_000).toISOString());
      if (pageParam) query.set("more", pageParam);
      return api("GET", `${view === "logins" ? "/logins" : "/sessions/history"}?${query}`);
    },
    getNextPageParam: (last) => last.more,
  });
  const change = (next: Record<string, string>) => {
    const all = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next))
      value || key === "days" ? all.set(key, value) : all.delete(key);
    setParams(all, { replace: true });
  };
  const search = (event: FormEvent) => {
    event.preventDefault();
    change({ q: typed.trim() });
  };
  const how = (row: Connection) => {
    if (!row.ended) return t("users.online");
    const key = row.end === "router" ? `live.end.${row.cause}` : `live.end.${row.end}`;
    return i18n.exists(key) ? t(key) : t("live.end.other");
  };
  const loginColumns = useLoginColumns();
  const columns: Column<Connection>[] = [
    {
      title: t("live.who"),
      cell: (row) => (
        <>
          <Who of={row} />
          <span className="block text-sm text-muted">{format.dateTime(row.started)}</span>
        </>
      ),
    },
    {
      title: t("live.howLong"),
      cell: (row) => (
        <>
          <span className="whitespace-nowrap">{time(row.seconds)}</span>
          <span className="block text-sm text-muted">{how(row)}</span>
        </>
      ),
    },
    {
      title: t("live.data"),
      wide: true,
      cell: (row) => <span className="whitespace-nowrap">{format.bytes(row.bytes_down + row.bytes_up)}</span>,
    },
    { title: t("users.where"), wide: true, cell: (row) => <bdi>{row.device ?? "–"}</bdi> },
    {
      title: t("live.address"),
      wide: true,
      cell: (row) => (
        <>
          <Ltr mono>{row.ip ?? "–"}</Ltr>
          {row.mac && (
            <span className="block text-sm text-muted">
              <Ltr mono>{row.mac}</Ltr>
            </span>
          )}
        </>
      ),
    },
  ];
  const rows = list.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <>
      <PageHeader
        back={{ to: "/sessions", label: t("menu.live") }}
        title={t("live.history")}
        text={t("live.historyText")}
      />
      <Tabs
        label={t("live.history")}
        value={view}
        onChange={(next) => change({ view: next, result: "" })}
        tabs={[
          ["connections", t("live.connections")],
          ["logins", t("live.logins")],
        ]}
      />
      <Card className="mb-4">
        <form onSubmit={search} className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <TextField
            type="search"
            label={t("field.search")}
            help="live_search"
            name="q"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
          {view === "logins" && (
            <SelectField
              label={t("users.result")}
              help="login_result"
              name="result"
              value={now.result}
              onChange={(e) => change({ result: e.target.value })}
            >
              <option value="">{t("live.allResults")}</option>
              <option value="failed">{t("live.onlyFailed")}</option>
              <option value="ok">{t("live.onlyOk")}</option>
            </SelectField>
          )}
          <SelectField
            label={t("field.period")}
            help="history_period"
            name="days"
            value={days}
            onChange={(e) => change({ days: e.target.value })}
          >
            {DAYS.map((value) => (
              <option key={value} value={value}>
                {t(value === "90" ? "live.days90" : `audit.days.${value || "all"}`)}
              </option>
            ))}
          </SelectField>
          {(devices.data?.length ?? 0) > 1 && (
            <SelectField
              label={t("users.where")}
              help="history_device"
              name="device"
              value={now.device}
              onChange={(e) => change({ device: e.target.value })}
            >
              <option value="">{t("live.allRouters")}</option>
              {devices.data?.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.name}
                </option>
              ))}
            </SelectField>
          )}
          <SitePicker sites={sites.data} value={now.site} onChange={(site) => change({ site })} />
          <Button type="submit" look="primary" className="justify-self-start">
            {t("common.search")}
          </Button>
        </form>
        {now.user && (
          <p className="mt-3">
            {t("live.oneUser")}{" "}
            <Button look="quiet" onClick={() => change({ user: "" })}>
              {t("users.everyone")}
            </Button>
          </p>
        )}
      </Card>
      {list.isPending && <Loading />}
      {list.isError && <ErrorBox error={list.error} again={() => list.refetch()} />}
      {list.data && rows.length === 0 && <Empty title={t("live.nothing")} text={t("live.nothingText")} />}
      {rows.length > 0 &&
        (view === "logins" ? (
          <Table caption={t("live.logins")} columns={loginColumns} rows={rows as Login[]} rowKey={loginKey} />
        ) : (
          <Table
            caption={t("live.connections")}
            columns={columns}
            rows={rows as Connection[]}
            rowKey={(row) => row.id}
          />
        ))}
      {list.hasNextPage && (
        <Button className="mt-4" busy={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
          {t("common.more")}
        </Button>
      )}
    </>
  );
}

/** A few views of the same page. */
export function Tabs<T extends string>({
  label,
  value,
  onChange,
  tabs,
}: {
  label: string;
  value: T;
  onChange: (value: T) => void;
  tabs: [T, string][];
}) {
  return (
    <fieldset aria-label={label} className="mb-4 flex flex-wrap gap-2">
      {tabs.map(([key, name]) => (
        <button
          key={key}
          type="button"
          aria-pressed={key === value}
          onClick={() => onChange(key)}
          className={`min-h-11 rounded-control border px-4 ${key === value ? "border-primary bg-primary font-semibold text-on-primary" : "border-control bg-surface"}`}
        >
          {name}
        </button>
      ))}
    </fieldset>
  );
}
