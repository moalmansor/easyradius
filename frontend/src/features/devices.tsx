import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useMay } from "../app/me";
import {
  Button,
  Card,
  Empty,
  ErrorBox,
  LINKS,
  Loading,
  Ltr,
  Notice,
  PageHeader,
  State,
} from "../components/basics";
import { ChoiceField, CopyField, NumberField, SelectField, TextField } from "../components/fields";
import { Advanced, Form } from "../components/form";
import { Facts, Loaded, useGet } from "../components/lists";
import { Cancelled, Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import {
  type Ability,
  ApiError,
  api,
  type Brand,
  type Device,
  type GuideSection,
  type Site,
} from "../lib/api";
import { useFormat, useMany } from "../lib/format";
import { isolate } from "./users";

const REFRESH = ["devices", "device", "unknown", "dashboard", "checklist", "sites", "alerts"];
const LOOK = {
  online: "ok",
  quiet: "warning",
  never: "unknown",
  password_wrong: "problem",
  older_method: "problem",
};
export const useDevices = () => useGet<Device[]>(["devices"], "/devices", { every: 30_000 });
export const useSites = () => useGet<Site[]>(["sites"], "/sites");

export function DeviceState({ device }: { device: Device }) {
  const { t } = useTranslation();
  return <State state={LOOK[device.status]}>{t(`devices.status.${device.status}`)}</State>;
}

interface Stranger {
  address: string;
  last_seen_at: string;
  attempts: number;
}

/** Routers that asked this server but are not in the list. */
export function UnknownDevices() {
  const { t } = useTranslation();
  const format = useFormat();
  const manage = useMay("devices.manage");
  const found = useGet<Stranger[]>(["unknown"], "/unknown-devices", { every: 30_000 });
  const ignore = useChange({
    run: (address: string) => api("POST", `/unknown-devices/${encodeURIComponent(address)}/dismiss`),
    refresh: ["unknown"],
  });
  if (!found.data?.length) return null;
  return (
    <ul className="mb-4 space-y-3">
      {found.data.slice(0, 5).map((device) => (
        <li key={device.address}>
          <Notice state="warning" title={t("devices.unknown")}>
            <p>
              {t("devices.unknownText", {
                address: `\u2066${device.address}\u2069`,
                when: format.ago(device.last_seen_at),
              })}
            </p>
            {manage && (
              <div className="mt-3 flex flex-wrap gap-3">
                <Link
                  to={`/devices/new?address=${encodeURIComponent(device.address)}`}
                  className={LINKS.primary}
                >
                  {t("devices.addThis")}
                </Link>
                <Button busy={ignore.isPending} onClick={() => ignore.mutate(device.address)}>
                  {t("devices.ignore")}
                </Button>
              </div>
            )}
          </Notice>
        </li>
      ))}
    </ul>
  );
}

export function DevicesPage() {
  const { t } = useTranslation();
  const format = useFormat();
  const manage = useMay("devices.manage");
  const devices = useDevices();
  const sites = useSites();
  const [editing, setEditing] = useState(false);
  const several = (sites.data?.length ?? 0) > 1;
  useTitle(t("devices.title"));
  const add = (
    <Link to="/devices/new" className={LINKS.primary}>
      {t("devices.add")}
    </Link>
  );
  return (
    <>
      <PageHeader
        title={t("devices.title")}
        text={t("devices.text")}
        action={
          manage && (
            <>
              <Button onClick={() => setEditing(true)}>{t("sites.title")}</Button>
              {devices.data?.length !== 0 && add}
            </>
          )
        }
      />
      <UnknownDevices />
      <Loaded query={devices}>
        {(list) =>
          list.length === 0 ? (
            <Empty title={t("devices.empty")} text={t("devices.emptyText")}>
              {manage && add}
            </Empty>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {list.map((device) => (
                <li key={device.id}>
                  <Link
                    to={`/devices/${device.id}`}
                    className="flex h-full gap-4 rounded-card border bg-surface p-5 hover:border-primary"
                  >
                    <img
                      src={`/api/v1/brands/${device.brand}/logo`}
                      alt=""
                      className="size-10 shrink-0 rounded-control bg-white p-1"
                    />
                    <div className="min-w-0">
                      <h2 className="text-lg leading-7 font-semibold">
                        <bdi>{device.name}</bdi>
                      </h2>
                      <p className="text-sm text-muted">
                        {device.brand_name} · <Ltr>{device.address}</Ltr>
                        {several && (
                          <>
                            {" · "}
                            <bdi>{device.site}</bdi>
                          </>
                        )}
                      </p>
                      <p className="mt-2">
                        <DeviceState device={device} />
                      </p>
                      {device.last_seen_at && (
                        <p className="text-sm text-muted">
                          {t("devices.lastContact", { when: format.ago(device.last_seen_at) })}
                        </p>
                      )}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
      <Modal open={editing} title={t("sites.title")} text={t("sites.text")} onClose={() => setEditing(false)}>
        <Sites />
      </Modal>
    </>
  );
}

function Sites() {
  const { t } = useTranslation();
  const many = useMany();
  const sites = useSites();
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<Site | null>(null);
  const save = useChange({
    run: () => (editing ? api("PATCH", `/sites/${editing.id}`, { name }) : api("POST", "/sites", { name })),
    done: t("common.saved"),
    refresh: REFRESH,
    after: () => {
      setName("");
      setEditing(null);
    },
  });
  const remove = useChange({ run: (site: Site) => api("DELETE", `/sites/${site.id}`), refresh: REFRESH });
  return (
    <div className="space-y-5">
      <ul className="divide-y">
        {sites.data?.map((site) => (
          <li key={site.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span>
              <bdi className="font-semibold">{site.name}</bdi>
              <span className="block text-sm text-muted">{many("sites.devices", site.devices)}</span>
            </span>
            <span className="flex gap-2">
              <Button
                onClick={() => {
                  setEditing(site);
                  setName(site.name);
                }}
              >
                {t("common.rename")}
              </Button>
              {site.devices === 0 && (sites.data?.length ?? 0) > 1 && (
                <Button busy={remove.isPending} onClick={() => remove.mutate(site)}>
                  {t("common.delete")}
                </Button>
              )}
            </span>
          </li>
        ))}
      </ul>
      <ErrorBox error={remove.error} />
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t(editing ? "common.save" : "sites.add")}
        busy={save.isPending}
        error={save.error}
        fields={["name"]}
      >
        <TextField
          required
          label={editing ? t("sites.newName", { name: isolate(editing.name) }) : t("sites.name")}
          help="site_name"
          name="name"
          error={save.error}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </Form>
    </div>
  );
}

// ---------------------------------------------------------------- add
export function NewDevicePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  useTitle(t("devices.add"));
  return (
    <>
      <PageHeader back={{ to: "/devices", label: t("devices.title") }} title={t("devices.add")} />
      <AddDevice
        address={params.get("address") ?? ""}
        done={(device) =>
          navigate(device.when_server_down ? `/devices/${device.id}` : `/devices/${device.id}/server-down`)
        }
      />
    </>
  );
}

/** Brand, address, instructions, check. Also a step of the setup. */
export function AddDevice({
  address = "",
  added,
  done,
}: {
  address?: string;
  /** The device is saved; its instructions are shown now. */
  added?: () => void;
  done: (device: Device) => void;
}) {
  const { t } = useTranslation();
  const brands = useGet<Brand[]>(["brands"], "/brands");
  const [brand, setBrand] = useState<Brand | null>(null);
  const [device, setDevice] = useState<Device | null>(null);
  if (device)
    return (
      <div className="space-y-5">
        <Instructions device={device} />
        <CheckDevice device={device} />
        <Button look="primary" onClick={() => done(device)}>
          {t("common.continue")}
        </Button>
      </div>
    );
  return (
    <Loaded query={brands}>
      {(list) => (
        <div className="space-y-6">
          <ChoiceField
            columns
            label={t("devices.whichBrand")}
            help="brand"
            name="brand"
            value={brand?.key ?? null}
            onChange={(key) => setBrand(list.find((b) => b.key === key) ?? null)}
            choices={list.map((b) => ({
              value: b.key,
              title: b.name,
              picture: `/api/v1/brands/${b.key}/logo`,
            }))}
          />
          {brand && (
            <DeviceForm
              key={brand.key}
              brands={list}
              brand={brand}
              address={address}
              done={(saved) => {
                setDevice(saved);
                added?.();
              }}
            />
          )}
        </div>
      )}
    </Loaded>
  );
}

/** For adding, and for changing everything later, the brand too. */
function DeviceForm({
  brands,
  brand,
  device,
  address = "",
  done,
}: {
  brands: Brand[];
  brand: Brand;
  device?: Device;
  address?: string;
  done: (device: Device) => void;
}) {
  const { t } = useTranslation();
  const { confirm } = useHelpers();
  const sites = useSites();
  const devices = useDevices();
  const [more, setMore] = useState(false);
  const [data, setData] = useState({
    name: device?.name ?? "",
    address: device?.address ?? address,
    brand: brand.key,
    model: device?.model ?? brand.models[0]?.key ?? "",
    kind: device?.kind ?? brand.kinds[0] ?? "router",
    site_id: device?.site_id ?? "",
    location_note: device?.location_note ?? "",
    interim_seconds: device?.interim_seconds ?? 300,
    coa_port: device?.coa_port ?? null,
  });
  const now = brands.find((b) => b.key === data.brand) ?? brand;
  // Some makers have one password for all access points: the next one gets the same.
  const same =
    now.one_password_for_all && !device ? devices.data?.find((d) => d.brand === now.key) : undefined;
  const save = useChange({
    run: async () => {
      const body = {
        ...data,
        address: data.address.trim(),
        model: data.model || null,
        site_id: data.site_id || null,
        location_note: data.location_note || null,
        ...(same && { same_password_as: same.id }),
      };
      const send = (ok: boolean) =>
        device
          ? api<Device>("PATCH", `/devices/${device.id}`, { ...body, public_address_ok: ok })
          : api<Device>("POST", "/devices", { ...body, public_address_ok: ok });
      try {
        return await send(false);
      } catch (error) {
        if (!(error instanceof ApiError) || error.code !== "public_address") throw error;
        const question = { title: error.title, text: error.fix, button: t("devices.publicOk") };
        if (!(await confirm(question))) throw error;
        return send(true);
      }
    },
    done: t("common.saved"),
    refresh: REFRESH,
    after: done,
  });
  // A mistake inside the closed part must be seen.
  const wrongInside =
    save.error instanceof ApiError &&
    save.error.fields.some((f) => ["location_note", "coa_port"].includes(f.field));
  const field = (name: "name" | "address" | "location_note") => ({
    name,
    value: data[name],
    error: save.error,
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t(device ? "common.save" : "common.continue")}
      busy={save.isPending}
      error={save.error}
      fields={[
        "name",
        "address",
        "location_note",
        "site_id",
        "brand",
        "model",
        "kind",
        "interim_seconds",
        "coa_port",
      ]}
    >
      {device && (
        <SelectField
          label={t("devices.brand")}
          help="brand"
          hint={t("devices.brandHint")}
          name="brand"
          value={data.brand}
          onChange={(e) => {
            const next = brands.find((b) => b.key === e.target.value) ?? now;
            const kind = next.kinds.includes(data.kind) ? data.kind : (next.kinds[0] ?? "router");
            setData({ ...data, brand: next.key, model: next.models[0]?.key ?? "", kind });
          }}
        >
          {brands.map((b) => (
            <option key={b.key} value={b.key}>
              {b.name}
            </option>
          ))}
        </SelectField>
      )}
      {now.models.length > 0 && (
        <SelectField
          label={t("devices.model")}
          help="device_model"
          name="model"
          value={data.model}
          onChange={(e) => setData({ ...data, model: e.target.value })}
        >
          {now.models.map((model) => (
            <option key={model.key} value={model.key}>
              {model.name}
            </option>
          ))}
        </SelectField>
      )}
      <TextField
        required
        label={t("field.name")}
        help="device_name"
        hint={t("devices.nameHint")}
        {...field("name")}
      />
      <TextField
        technical
        required
        label={t("devices.address")}
        help="device_address"
        hint={t("devices.addressHint")}
        autoComplete="off"
        {...field("address")}
      />
      {(sites.data?.length ?? 0) > 1 && (
        <SelectField
          label={t("devices.site")}
          help="device_site"
          name="site_id"
          value={data.site_id}
          onChange={(e) => setData({ ...data, site_id: e.target.value })}
        >
          {sites.data?.map((site) => (
            <option key={site.id} value={site.id}>
              {site.name}
            </option>
          ))}
        </SelectField>
      )}
      {same && (
        <Notice>
          <p>{t("devices.samePassword", { name: isolate(same.name) })}</p>
        </Notice>
      )}
      <Advanced
        open={more || wrongInside}
        onToggle={() => setMore(!more)}
        changed={data.interim_seconds !== 300 || data.coa_port !== null}
      >
        <TextField
          label={t("devices.place")}
          help="device_place"
          hint={t("devices.placeHint")}
          {...field("location_note")}
        />
        {now.kinds.length > 1 && (
          <SelectField
            label={t("devices.kind")}
            help="device_kind"
            name="kind"
            value={data.kind}
            onChange={(e) => setData({ ...data, kind: e.target.value })}
          >
            {now.kinds.map((kind) => (
              <option key={kind} value={kind}>
                {t(`devices.kinds.${kind}`)}
              </option>
            ))}
          </SelectField>
        )}
        <SelectField
          label={t("devices.interim")}
          help="device_interim"
          hint={t("devices.interimHint")}
          name="interim_seconds"
          value={data.interim_seconds}
          onChange={(e) => setData({ ...data, interim_seconds: Number(e.target.value) })}
        >
          {[...new Set([60, 120, 300, 600, 900, data.interim_seconds])]
            .sort((a, b) => a - b)
            .map((seconds) => (
              <Minutes key={seconds} seconds={seconds} />
            ))}
        </SelectField>
        <NumberField
          label={t("devices.coaPort")}
          help="device_coa_port"
          name="coa_port"
          empty={device ? String(device.usual_coa_port) : "3799"}
          error={save.error}
          value={data.coa_port}
          onChange={(value) => setData({ ...data, coa_port: value })}
        />
      </Advanced>
    </Form>
  );
}

function Minutes({ seconds }: { seconds: number }) {
  const many = useMany();
  return <option value={seconds}>{many("duration.minutes", seconds / 60)}</option>;
}

// ---------------------------------------------------------------- instructions
interface Guide {
  brand: string;
  password: string;
  visible_seconds: number;
  server_address: string;
  sections: GuideSection[];
}

/** `steps` of one topic, with a copy button at every value. */
export function GuideSteps({ section }: { section: GuideSection }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-4">
      {section.intro.map((line) => (
        <p key={line}>{line}</p>
      ))}
      <ol className="space-y-4">
        {section.steps.map((step, index) => (
          <li key={step.text} className="flex gap-3">
            <span
              aria-hidden
              className="inline-flex size-7 shrink-0 items-center justify-center rounded-full border border-primary text-sm font-semibold text-primary"
            >
              {index + 1}
            </span>
            <div className="min-w-0 flex-1 space-y-3">
              <p>{step.text}</p>
              {step.copy_values.map((value) => (
                <CopyField
                  key={`${value.label} ${value.value}`}
                  label={value.label ?? t("guide.paste")}
                  value={value.value}
                  lines
                />
              ))}
            </div>
          </li>
        ))}
      </ol>
      {section.warnings.map((line) => (
        <Notice key={line} state="warning">
          <p>{line}</p>
        </Notice>
      ))}
      {section.checked && (
        <p className="text-sm text-muted">{t("guide.checked", { when: isolate(section.checked) })}</p>
      )}
    </div>
  );
}

/** The steps for this brand, with this server's address and the router's password filled in. */
export function Instructions({ device }: { device: Device }) {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const { guarded } = useHelpers();
  const [over, setOver] = useState(false);
  const guide = useMutation({
    gcTime: 0,
    mutationFn: async () => {
      const found = await guarded(() =>
        api<Guide>("GET", `/devices/${device.id}/guide?language=${i18n.language}`),
      );
      // Counted from now, because the clock of this computer may be wrong.
      return { ...found, end: Date.now() + found.visible_seconds * 1000 };
    },
  });
  const { mutate, reset } = guide;
  // Each reading is written down, because it shows the password. So it is loaded once, not again and again.
  // biome-ignore lint/correctness/useExhaustiveDependencies: again only for another router or language
  useEffect(() => mutate(), [device.id, device.brand, device.model, i18n.language]);
  // The password leaves the page by itself when its time is over.
  // It looks each second, because the computer may sleep in between.
  const end = guide.data?.end;
  useEffect(() => {
    if (end === undefined) return;
    const timer = window.setInterval(() => {
      if (Date.now() < end) return;
      setOver(true);
      reset();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [end, reset]);
  const show = () => {
    setOver(false);
    mutate();
  };
  if (over || guide.error instanceof Cancelled)
    return (
      <Card title={t("guide.hidden")}>
        <p className="mb-4">{t("guide.hiddenText")}</p>
        <Button look="primary" onClick={show}>
          {t("guide.show")}
        </Button>
      </Card>
    );
  if (guide.error) return <ErrorBox error={guide.error} again={() => mutate()} />;
  if (!guide.data) return <Loading />;
  const [first, ...others] = guide.data.sections;
  return (
    <div className="space-y-4">
      {first && (
        <Card title={t("guide.title", { brand: isolate(guide.data.brand) })}>
          <GuideSteps section={first} />
          <p className="mt-4 text-sm text-muted">
            {t("guide.until", { when: isolate(format.timeOf(guide.data.end)) })}
          </p>
        </Card>
      )}
      {others.map((section) => (
        <details key={section.key} className="rounded-card border bg-surface">
          <summary className="min-h-11 cursor-pointer p-5 text-lg font-semibold">
            {t(`guide.sections.${section.key}`)}
          </summary>
          <div className="p-5 pt-0">
            <GuideSteps section={section} />
          </div>
        </details>
      ))}
    </div>
  );
}

interface CheckAnswer {
  now: string;
  state: "waiting" | "password_wrong" | "older_method" | "good";
  accounting: boolean;
  reached_from_elsewhere: string | null;
}

/** Waits up to two minutes for the router to talk to this server. */
export function CheckDevice({ device }: { device: Device }) {
  const { t } = useTranslation();
  const [since, setSince] = useState<string | null>(null);
  const ends = useRef(0);
  const [tired, setTired] = useState(false);
  const check = useGet<CheckAnswer>(
    ["check", device.id, since],
    `/devices/${device.id}/check?since=${encodeURIComponent(since ?? "")}`,
    { every: 2000, enabled: since !== null && !tired },
  );
  const state = check.data?.state;
  useEffect(() => {
    if (state && state !== "waiting") setTired(true);
    else if (check.dataUpdatedAt > ends.current && ends.current) setTired(true);
  }, [state, check.dataUpdatedAt]);
  const start = () => {
    ends.current = Date.now() + 120_000;
    setTired(false);
    // A minute back: whoever saved the router and then pressed the button is not too late.
    setSince(new Date(Date.now() - 60_000).toISOString());
  };
  const waiting = since !== null && !tired;
  return (
    <Card title={t("check.title")}>
      <p className="mb-4">{t("check.text")}</p>
      <Button look="primary" busy={waiting} onClick={start}>
        {t(waiting ? "check.waiting" : "check.button")}
      </Button>
      <div className="mt-4 space-y-3 empty:hidden" role="status">
        {check.error && <ErrorBox error={check.error} />}
        {waiting && <p className="text-muted">{t("check.waitingText")}</p>}
        {since !== null && state === "good" && (
          <Notice state="ok" title={t("check.good")}>
            <p>{t(check.data?.accounting ? "check.goodText" : "check.noReports")}</p>
          </Notice>
        )}
        {since !== null && (state === "password_wrong" || state === "older_method") && (
          <Notice state="problem" title={t(`check.${state}.title`)}>
            <p>{t(`check.${state}.fix`)}</p>
          </Notice>
        )}
        {since !== null && state === "waiting" && check.data?.reached_from_elsewhere && (
          <Notice state="warning" title={t("check.elsewhere.title")}>
            <p>{t("check.elsewhere.fix", { address: `\u2066${check.data.reached_from_elsewhere}\u2069` })}</p>
          </Notice>
        )}
        {since !== null && tired && state === "waiting" && (
          <Notice state="problem" title={t("check.nothing.title")}>
            <ul className="list-disc space-y-1 ps-5">
              {(["login", "address", "password", "firewall"] as const).map((hint) => (
                <li key={hint}>{t(`check.nothing.${hint}`, { address: `\u2066${device.address}\u2069` })}</li>
              ))}
            </ul>
          </Notice>
        )}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- one router
export function DevicePage() {
  const { id } = useParams();
  const device = useGet<Device>(["device", id], `/devices/${id}`, { every: 30_000 });
  return <Loaded query={device}>{(data) => <Details key={data.id} device={data} />}</Loaded>;
}

function Details({ device }: { device: Device }) {
  const { t } = useTranslation();
  const format = useFormat();
  const navigate = useNavigate();
  const { confirm } = useHelpers();
  const manage = useMay("devices.manage");
  const tools = useMay("tools.use");
  const brands = useGet<Brand[]>(["brands"], "/brands");
  const [open, setOpen] = useState<"edit" | null>(null);
  const [guide, setGuide] = useState(0);
  const name = isolate(device.name);
  useTitle(device.name);
  const remove = useChange({
    run: () => api("DELETE", `/devices/${device.id}`),
    done: t("devices.deleted", { name }),
    undo: () => () => api("POST", `/devices/${device.id}/restore`),
    refresh: REFRESH,
    after: () => navigate("/devices"),
  });
  const password = useChange({
    run: () => api("POST", `/devices/${device.id}/new-password`),
    done: t("devices.passwordChanged"),
    refresh: REFRESH,
    after: () => setGuide((n) => n + 1),
  });
  const older = useChange({
    run: (allow: boolean) => api("POST", `/devices/${device.id}/allow-older`, { allow, confirm: allow }),
    done: t("common.saved"),
    refresh: REFRESH,
  });
  const ask = async (kind: "delete" | "newPassword" | "older", action: () => void) => {
    const question = {
      title: t(`devices.ask.${kind}.title`, { name }),
      text: t(`devices.ask.${kind}.text`),
      button: t(`devices.ask.${kind}.button`),
      danger: kind !== "newPassword",
    };
    if (await confirm(question)) action();
  };
  const own = brands.data?.find((b) => b.key === device.brand);
  const model = own?.models.find((m) => m.key === device.model)?.name;
  return (
    <>
      <PageHeader
        back={{ to: "/devices", label: t("devices.title") }}
        title={<bdi>{device.name}</bdi>}
        text={<DeviceState device={device} />}
        action={
          manage && (
            <>
              <Button look="primary" aria-expanded={guide > 0} onClick={() => setGuide(guide ? 0 : 1)}>
                {t("devices.instructions")}
              </Button>
              <Button onClick={() => setOpen("edit")}>{t("common.edit")}</Button>
              <Button busy={remove.isPending} onClick={() => ask("delete", () => remove.mutate(undefined))}>
                {t("common.delete")}
              </Button>
            </>
          )
        }
      />
      <div className="space-y-4">
        {device.status === "password_wrong" && (
          <Notice state="problem" title={t("check.password_wrong.title")}>
            <p>{t("check.password_wrong.fix")}</p>
          </Notice>
        )}
        {(device.status === "older_method" || device.allow_older) && (
          <Notice state="warning" title={t("devices.older.title")}>
            <p>{t(device.allow_older ? "devices.older.allowed" : "devices.older.text")}</p>
            {manage && (
              <Button
                className="mt-3"
                busy={older.isPending}
                onClick={() =>
                  device.allow_older ? older.mutate(false) : ask("older", () => older.mutate(true))
                }
              >
                {t(device.allow_older ? "devices.older.stop" : "devices.older.allow")}
              </Button>
            )}
          </Notice>
        )}
        {device.when_server_down === null && (
          <Notice state="warning" title={t("down.openTitle")}>
            <p>{t("down.openText")}</p>
            <Link to={`/devices/${device.id}/server-down`} className={LINKS.quiet}>
              {t("down.answer")}
            </Link>
          </Notice>
        )}
        <ErrorBox error={remove.error ?? password.error ?? older.error} />
        {guide > 0 && (
          <>
            <Instructions key={guide} device={device} />
            <Button
              busy={password.isPending}
              onClick={() => ask("newPassword", () => password.mutate(undefined))}
            >
              {t("devices.ask.newPassword.button")}
            </Button>
          </>
        )}
        {tools && <CheckDevice device={device} />}
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <Card title={t("devices.about")}>
            <Facts
              items={[
                [t("devices.brand"), <bdi key="b">{model ?? device.brand_name}</bdi>],
                [
                  t("devices.address"),
                  <Ltr key="a" mono>
                    {device.address}
                  </Ltr>,
                ],
                [t("devices.site"), <bdi key="s">{device.site}</bdi>],
                [t("devices.place"), device.location_note ? <bdi key="p">{device.location_note}</bdi> : "–"],
                [
                  t("devices.lastContactTitle"),
                  device.last_seen_at ? format.dateTime(device.last_seen_at) : t("users.never"),
                ],
                [
                  t("down.title"),
                  <Link key="d" to={`/devices/${device.id}/server-down`} className={LINKS.quiet}>
                    {t(
                      device.when_server_down
                        ? `down.choices.${device.when_server_down}.title`
                        : "down.unknown",
                    )}
                  </Link>,
                ],
              ]}
            />
          </Card>
          <Abilities features={device.features} />
        </div>
        {device.vpn_looks_like_login && (
          <Notice state="info">
            <p>{t("devices.vpnLooksLikeLogin")}</p>
          </Notice>
        )}
      </div>
      <Modal open={open === "edit"} title={t("devices.edit")} onClose={() => setOpen(null)}>
        {brands.data && own && (
          <DeviceForm brands={brands.data} brand={own} device={device} done={() => setOpen(null)} />
        )}
      </Modal>
    </>
  );
}

function Abilities({ features }: { features: Record<string, Ability> }) {
  const { t } = useTranslation();
  const look: Record<string, string> = { yes: "ok", no: "unknown", partial: "warning", unverified: "info" };
  return (
    <Card title={t("devices.can")}>
      <ul className="space-y-3">
        {Object.entries(features).map(([name, ability]) => (
          <li key={name}>
            <State state={look[ability.support] ?? "info"}>
              <span className="text-text">
                {t(`devices.features.${name}`)}: {t(`devices.support.${ability.support}`)}
              </span>
            </State>
            {ability.note && <p className="ms-6.5 text-sm text-muted">{ability.note}</p>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ---------------------------------------------------------------- if this server can't be reached
interface Down {
  answer: Device["when_server_down"];
  confirmed_at: string | null;
  section: GuideSection;
}

export function ServerDownPage() {
  const { t, i18n } = useTranslation();
  const { id } = useParams();
  const device = useGet<Device>(["device", id], `/devices/${id}`);
  const down = useGet<Down>(
    ["device", id, "down", i18n.language],
    `/devices/${id}/router-steps/server-down?language=${i18n.language}`,
  );
  useTitle(t("down.title"));
  return (
    <>
      <PageHeader
        back={{ to: `/devices/${id}`, label: device.data?.name ?? t("devices.title") }}
        title={t("down.title")}
        text={t("down.text")}
      />
      <Loaded query={down}>{(data) => <DownForm id={id as string} data={data} />}</Loaded>
    </>
  );
}

function DownForm({ id, data }: { id: string; data: Down }) {
  const { t } = useTranslation();
  const format = useFormat();
  const navigate = useNavigate();
  const manage = useMay("devices.manage");
  const [answer, setAnswer] = useState(data.answer);
  const save = useChange({
    run: () => api("PUT", `/devices/${id}/router-steps/server-down`, { answer }),
    done: t("common.saved"),
    refresh: REFRESH,
    after: () => navigate(`/devices/${id}`),
  });
  return (
    <div className="space-y-4">
      <Card title={t("down.know")}>
        <GuideSteps section={data.section} />
      </Card>
      <Card>
        <fieldset disabled={!manage}>
          <Form
            onSubmit={() => save.mutate(undefined)}
            button={t("down.save")}
            busy={save.isPending}
            error={save.error}
            fields={["answer"]}
          >
            <ChoiceField
              label={t("down.question")}
              help="server_down"
              name="answer"
              error={save.error}
              value={answer}
              onChange={setAnswer}
              choices={(["refuse", "known_devices", "everyone"] as const).map((value) => ({
                value,
                title: t(`down.choices.${value}.title`),
                text: t(`down.choices.${value}.text`),
              }))}
            />
            {answer === "everyone" && (
              <Notice state="warning">
                <p>{t("down.everyoneWarning")}</p>
              </Notice>
            )}
            {data.confirmed_at && (
              <p className="text-sm text-muted">
                {t("down.answered", { when: format.date(data.confirmed_at) })}
              </p>
            )}
          </Form>
        </fieldset>
      </Card>
    </div>
  );
}
