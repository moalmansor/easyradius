import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { useMay, useMe } from "../app/me";
import { Button, Card, Empty, ErrorBox, LINKS, Ltr, Notice, PageHeader, State } from "../components/basics";
import { DurationField, NumberField, SelectField, TextField } from "../components/fields";
import { Advanced, Form, SettingsHeader } from "../components/form";
import { Loaded, Pager, Table, useGet } from "../components/lists";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Batch } from "../lib/api";
import { endOfDay, useDuration, useFormat, useMany } from "../lib/format";
import { isolate, usePlans } from "./users";

const HOUR = 3600;
const USUAL = [HOUR, 3 * HOUR, 24 * HOUR, 3 * 24 * HOUR, 7 * 24 * HOUR, 30 * 24 * HOUR];
const SIZE = 50;
const STATES = ["unused", "in_use", "expired", "cancelled"] as const;
const LOOK = { unused: "unknown", in_use: "ok", expired: "warning", cancelled: "problem" };
const REFRESH = ["batches", "vouchers", "checklist"];

interface Voucher {
  id: string;
  code: string;
  batch: string;
  plan: string;
  status: (typeof STATES)[number];
  people_per_code: number;
  devices: number;
  expires_at: string | null;
}

export function VouchersPage() {
  const { t } = useTranslation();
  const create = useMay("vouchers.create");
  const settings = useMay("settings.manage");
  const [making, setMaking] = useState(false);
  const [made, setMade] = useState<Batch | null>(null);
  const batches = useGet<Batch[]>(["batches"], "/voucher-batches");
  useTitle(t("vouchers.title"));
  const button = create && (
    <Button look="primary" onClick={() => setMaking(true)}>
      {t("vouchers.create")}
    </Button>
  );
  return (
    <>
      <PageHeader
        title={t("vouchers.title")}
        text={t("vouchers.text")}
        action={
          batches.data?.length ? (
            <>
              {settings && (
                <Link to="/settings/vouchers" className={LINKS.plain}>
                  {t("vouchers.card")}
                </Link>
              )}
              {button}
            </>
          ) : undefined
        }
      />
      <Loaded query={batches}>
        {(list) =>
          list.length === 0 ? (
            <Empty title={t("vouchers.empty")} text={t("vouchers.emptyText")}>
              {button}
            </Empty>
          ) : (
            <div className="space-y-8">
              <Batches list={list} />
              <Codes batches={list} />
            </div>
          )
        }
      </Loaded>
      <Modal open={making} title={t("vouchers.create")} onClose={() => setMaking(false)}>
        <BatchForm
          done={(batch) => {
            setMaking(false);
            setMade(batch);
          }}
        />
      </Modal>
      <Modal
        open={made !== null}
        title={t("vouchers.ready")}
        text={t("vouchers.readyText")}
        onClose={() => setMade(null)}
      >
        {made && (
          <div className="space-y-5">
            <PrintLinks batch={made} />
            <Button look="primary" onClick={() => setMade(null)}>
              {t("common.done")}
            </Button>
          </div>
        )}
      </Modal>
    </>
  );
}

function PrintLinks({ batch }: { batch: Batch }) {
  const { t, i18n } = useTranslation();
  const [language, setLanguage] = useState(i18n.language);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select
        aria-label={t("vouchers.cardLanguage")}
        value={language}
        onChange={(e) => setLanguage(e.target.value === "ar" ? "ar" : "en")}
        className="min-h-11 cursor-pointer rounded-control border border-control bg-surface px-3"
      >
        <option value="en" lang="en">
          English
        </option>
        <option value="ar" lang="ar">
          العربية
        </option>
      </select>
      {(["a4", "receipt"] as const).map((layout) => (
        <a
          key={layout}
          target="_blank"
          rel="noreferrer"
          href={`/api/v1/voucher-batches/${batch.id}/print?layout=${layout}&language=${language}`}
          className={LINKS.plain}
        >
          {t(`vouchers.print.${layout}`)}
        </a>
      ))}
    </div>
  );
}

function Batches({ list }: { list: Batch[] }) {
  const { t } = useTranslation();
  const many = useMany();
  const format = useFormat();
  const duration = useDuration();
  const create = useMay("vouchers.create");
  const [all, setAll] = useState(false);
  return (
    <section>
      <h2 className="mb-3 text-xl leading-7 font-semibold">{t("vouchers.batches")}</h2>
      <ul className="grid gap-4 lg:grid-cols-2">
        {list.slice(0, all ? undefined : 4).map((batch) => (
          <li key={batch.id} className="rounded-card border bg-surface p-5">
            <h3 className="font-semibold">
              <bdi>{batch.name}</bdi>
            </h3>
            <p className="text-sm text-muted">
              {[
                many("vouchers.codes", batch.quantity),
                isolate(batch.plan),
                batch.valid_for_seconds && duration(batch.valid_for_seconds),
                batch.people_per_code > 1 && many("vouchers.perCode", batch.people_per_code),
                format.date(batch.created_at),
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
              {STATES.filter((state) => batch[state] > 0).map((state) => (
                <State key={state} state={LOOK[state]}>
                  {t(`vouchers.status.${state}`)}: {format.number(batch[state])}
                </State>
              ))}
            </p>
            {create && batch.unused + batch.in_use > 0 && (
              <div className="mt-3">
                <PrintLinks batch={batch} />
              </div>
            )}
          </li>
        ))}
      </ul>
      {list.length > 4 && !all && (
        <Button className="mt-3" onClick={() => setAll(true)}>
          {t("common.more")}
        </Button>
      )}
    </section>
  );
}

function Codes({ batches }: { batches: Batch[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  const create = useMay("vouchers.create");
  const { confirm } = useHelpers();
  const [params] = useSearchParams();
  const [typed, setTyped] = useState(params.get("q") ?? "");
  const [filter, setFilter] = useState({ q: typed, status: "", batch: "" });
  const [offset, setOffset] = useState(0);
  const query = new URLSearchParams({ offset: String(offset), limit: String(SIZE) });
  for (const [key, value] of Object.entries(filter)) if (value) query.set(key, value);
  const codes = useGet<{ items: Voucher[]; total: number }>(
    ["vouchers", query.toString()],
    `/vouchers?${query}`,
  );
  const narrow = (next: Partial<typeof filter>) => {
    setFilter({ ...filter, ...next });
    setOffset(0);
  };
  const set = (id: string, cancelled: boolean) => api("POST", "/vouchers/cancel", { ids: [id], cancelled });
  const change = useChange({
    run: ({ id, cancelled }: { id: string; cancelled: boolean }) =>
      set(id, cancelled).then(() => ({ id, cancelled })),
    done: (result) => t(result.cancelled ? "vouchers.cancelled" : "vouchers.worksAgain"),
    undo: (result) => () => set(result.id, !result.cancelled),
    refresh: REFRESH,
  });
  const ask = async (voucher: Voucher) => {
    const question = {
      title: t("vouchers.cancelTitle", { code: `\u2066${voucher.code}\u2069` }),
      text: t("vouchers.cancelText"),
      button: t("vouchers.cancel"),
      danger: true,
    };
    if (await confirm(question)) change.mutate({ id: voucher.id, cancelled: true });
  };
  return (
    <section>
      <h2 className="mb-3 text-xl leading-7 font-semibold">{t("vouchers.allCodes")}</h2>
      <form
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          narrow({ q: typed.trim() });
        }}
        className="mb-4 grid items-end gap-3 rounded-card border bg-surface p-4 sm:grid-cols-3"
      >
        <TextField
          technical
          type="search"
          label={t("vouchers.search")}
          help="voucher_search"
          name="q"
          value={typed}
          onChange={(e) => {
            setTyped(e.target.value);
            if (!e.target.value) narrow({ q: "" });
          }}
        />
        <SelectField
          label={t("users.statusTitle")}
          help="voucher_status"
          name="status"
          value={filter.status}
          onChange={(e) => narrow({ status: e.target.value })}
        >
          <option value="">{t("vouchers.every")}</option>
          {STATES.map((state) => (
            <option key={state} value={state}>
              {t(`vouchers.status.${state}`)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={t("vouchers.batch")}
          help="voucher_batch"
          name="batch"
          value={filter.batch}
          onChange={(e) => narrow({ batch: e.target.value })}
        >
          <option value="">{t("vouchers.everyBatch")}</option>
          {batches.map((batch) => (
            <option key={batch.id} value={batch.id}>
              {batch.name}
            </option>
          ))}
        </SelectField>
        <button type="submit" className="sr-only">
          {t("common.search")}
        </button>
      </form>
      <ErrorBox error={change.error} />
      <Loaded query={codes}>
        {(data) =>
          data.total === 0 ? (
            <Empty title={t("vouchers.noneFound")} text={t("users.nobodyFoundText")} />
          ) : (
            <>
              <Table
                caption={t("vouchers.allCodes")}
                rows={data.items}
                rowKey={(v) => v.id}
                columns={[
                  {
                    title: t("vouchers.code"),
                    cell: (v) => (
                      <>
                        <Ltr mono>{v.code}</Ltr>
                        <span className="block text-sm text-muted md:hidden">
                          <bdi>{v.plan}</bdi>
                        </span>
                      </>
                    ),
                  },
                  { title: t("field.plan"), wide: true, cell: (v) => <bdi>{v.plan}</bdi> },
                  {
                    title: t("users.statusTitle"),
                    cell: (v) => <State state={LOOK[v.status]}>{t(`vouchers.status.${v.status}`)}</State>,
                  },
                  {
                    title: t("vouchers.usedBy"),
                    wide: true,
                    cell: (v) =>
                      t("vouchers.of", {
                        used: format.number(v.devices),
                        all: format.number(v.people_per_code),
                      }),
                  },
                  {
                    title: t("users.ends"),
                    wide: true,
                    cell: (v) => (v.expires_at ? format.dateTime(v.expires_at) : "–"),
                  },
                  ...(create
                    ? [
                        {
                          title: t("list.actions"),
                          cell: (v: Voucher) =>
                            v.status === "cancelled" ? (
                              <Button
                                busy={change.isPending}
                                onClick={() => change.mutate({ id: v.id, cancelled: false })}
                              >
                                {t("vouchers.allowAgain")}
                              </Button>
                            ) : v.status === "expired" ? (
                              "–"
                            ) : (
                              <Button busy={change.isPending} onClick={() => ask(v)}>
                                {t("vouchers.cancel")}
                              </Button>
                            ),
                        },
                      ]
                    : []),
                ]}
              />
              <Pager offset={offset} size={SIZE} total={data.total} onMove={setOffset} />
            </>
          )
        }
      </Loaded>
    </section>
  );
}

function BatchForm({ done }: { done: (batch: Batch) => void }) {
  const { t } = useTranslation();
  const many = useMany();
  const zone = useMe().organization.time_zone;
  const plans = usePlans();
  const [more, setMore] = useState(false);
  const [data, setData] = useState({
    quantity: 50 as number | null,
    plan_id: "",
    valid_for_seconds: (24 * HOUR) as number | null,
    people_per_code: 1 as number | null,
    name: "",
    valid_from: "first_login",
    use_before: "",
  });
  const usual = plans.data?.find((plan) => plan.template_key === "guests") ?? plans.data?.[0];
  const plan = data.plan_id || usual?.id || "";
  const save = useChange({
    run: () =>
      api<Batch>("POST", "/voucher-batches", {
        ...data,
        quantity: data.quantity ?? 0,
        people_per_code: data.people_per_code ?? 1,
        plan_id: plan,
        name: data.name.trim() || null,
        use_before: endOfDay(data.use_before, zone),
      }),
    refresh: REFRESH,
    after: done,
  });
  if (plans.data?.length === 0)
    return (
      <Notice state="info" title={t("vouchers.planFirst")}>
        <p>{t("vouchers.planFirstText")}</p>
        <Link to="/plans/new" className={LINKS.quiet}>
          {t("plans.addFirst")}
        </Link>
      </Notice>
    );
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={many("vouchers.createButton", data.quantity ?? 0)}
      busy={save.isPending}
      error={save.error}
      fields={["quantity", "plan_id", "valid_for_seconds", "people_per_code", "name", "use_before"]}
    >
      <NumberField
        required
        label={t("vouchers.howMany")}
        help="voucher_quantity"
        name="quantity"
        error={save.error}
        hint={t("vouchers.howManyHint")}
        value={data.quantity}
        onChange={(quantity) => setData({ ...data, quantity })}
      />
      <SelectField
        required
        label={t("field.plan")}
        help="voucher_plan"
        name="plan_id"
        error={save.error}
        value={plan}
        onChange={(e) => setData({ ...data, plan_id: e.target.value })}
      >
        {plans.data?.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </SelectField>
      <DurationField
        label={t("plans.validFor")}
        help="voucher_valid_for"
        name="valid_for_seconds"
        error={save.error}
        empty={t("vouchers.asPlan")}
        usual={USUAL}
        value={data.valid_for_seconds}
        onChange={(value) => setData({ ...data, valid_for_seconds: value })}
      />
      <NumberField
        required
        label={t("vouchers.people")}
        help="people_per_code"
        name="people_per_code"
        error={save.error}
        hint={t("vouchers.peopleHint")}
        value={data.people_per_code}
        onChange={(people_per_code) => setData({ ...data, people_per_code })}
      />
      <Advanced
        open={more}
        onToggle={() => setMore(!more)}
        changed={Boolean(data.name || data.use_before || data.valid_from !== "first_login")}
      >
        <TextField
          label={t("vouchers.name")}
          help="batch_name"
          name="name"
          error={save.error}
          value={data.name}
          onChange={(e) => setData({ ...data, name: e.target.value })}
        />
        <SelectField
          label={t("plans.validFrom")}
          help="valid_from"
          name="valid_from"
          value={data.valid_from}
          onChange={(e) => setData({ ...data, valid_from: e.target.value })}
        >
          <option value="first_login">{t("plans.fromFirstLogin")}</option>
          <option value="creation">{t("vouchers.fromNow")}</option>
        </SelectField>
        <TextField
          type="date"
          label={t("vouchers.useBefore")}
          help="use_before"
          name="use_before"
          error={save.error}
          value={data.use_before}
          onChange={(e) => setData({ ...data, use_before: e.target.value })}
        />
      </Advanced>
    </Form>
  );
}

interface CardSettings {
  login_page: string | null;
  wifi_name: string | null;
}

/** What is printed on the cards besides the code. */
export function VoucherSettingsPage() {
  const settings = useGet<CardSettings>(["card-settings"], "/settings/vouchers");
  return (
    <>
      <SettingsHeader page="vouchers" />
      <Loaded query={settings}>{(data) => <CardForm start={data} />}</Loaded>
    </>
  );
}

function CardForm({ start }: { start: CardSettings }) {
  const { t } = useTranslation();
  const [data, setData] = useState({ wifi_name: start.wifi_name ?? "", login_page: start.login_page ?? "" });
  const save = useChange({
    run: () =>
      api("PUT", "/settings/vouchers", {
        wifi_name: data.wifi_name || null,
        login_page: data.login_page || null,
      }),
    done: t("common.saved"),
    refresh: ["card-settings"],
  });
  return (
    <Card>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
        busy={save.isPending}
        error={save.error}
        fields={Object.keys(data)}
      >
        <TextField
          label={t("vouchers.wifiName")}
          help="wifi_name"
          name="wifi_name"
          hint={t("vouchers.wifiNameHint")}
          error={save.error}
          value={data.wifi_name}
          onChange={(e) => setData({ ...data, wifi_name: e.target.value })}
        />
        <TextField
          technical
          label={t("vouchers.loginPage")}
          help="login_page"
          name="login_page"
          placeholder="http://10.5.50.1/login"
          hint={t("vouchers.loginPageHint")}
          error={save.error}
          value={data.login_page}
          onChange={(e) => setData({ ...data, login_page: e.target.value })}
        />
      </Form>
    </Card>
  );
}
