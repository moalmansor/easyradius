import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { useMay } from "../app/me";
import { Card, ErrorBox, LINKS, Ltr, Notice, PageHeader, State } from "../components/basics";
import { PasswordField, SelectField, TextField } from "../components/fields";
import { Advanced, Form } from "../components/form";
import { Facts } from "../components/lists";
import { useChange } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api } from "../lib/api";
import { useFormat } from "../lib/format";
import { useDevices } from "./devices";
import { Reason } from "./reasons";
import { isolate } from "./users";

export function ToolsPage() {
  const { t } = useTranslation();
  const tools = useMay("tools.use");
  useTitle(t("menu.tools"));
  const pages = [...(tools ? [["/tools/test", "test"]] : []), ["/help/limits", "can"]] as [string, string][];
  return (
    <>
      <PageHeader title={t("menu.tools")} text={t("tools.text")} />
      <ul className="grid gap-4 sm:grid-cols-2">
        {pages.map(([to, key]) => (
          <li key={to}>
            <Link to={to} className="block h-full rounded-card border bg-surface p-5 hover:border-primary">
              <h2 className="text-xl leading-7 font-semibold">{t(`${key}.title`)}</h2>
              <p className="mt-2 text-muted">{t(`${key}.text`)}</p>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

export function TestPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  useTitle(t("test.title"));
  return (
    <>
      <PageHeader
        back={{ to: "/tools", label: t("menu.tools") }}
        title={t("test.title")}
        text={t("test.text")}
      />
      <Card>
        <TestLogin username={params.get("user") ?? ""} />
      </Card>
    </>
  );
}

interface Result {
  accepted: boolean;
  reason: string;
  username: string;
  full_name: string | null;
  user_id: string | null;
  plan: string | null;
  down_kbps: number | null;
  up_kbps: number | null;
  until: string | null;
  slowed: boolean;
  sent: { name: string; value: string }[];
}

/** Asks the real login service, as a router would. Also a step of the setup. */
export function TestLogin({ username = "", onSuccess }: { username?: string; onSuccess?: () => void }) {
  const { t } = useTranslation();
  const format = useFormat();
  const devices = useDevices();
  const [more, setMore] = useState(false);
  const [data, setData] = useState({ username, password: "", method: "pap", device_id: "" });
  const test = useChange({
    run: () =>
      api<Result>("POST", "/tools/test-login", {
        ...data,
        username: data.username.trim(),
        device_id: data.device_id || null,
      }),
    refresh: ["checklist", "user"],
    after: (result) => {
      if (result.accepted) onSuccess?.();
    },
  });
  const result = test.data;
  const change = (next: Partial<typeof data>) => {
    setData({ ...data, ...next });
    if (result) test.reset();
  };
  return (
    <div className="max-w-160 space-y-5">
      <Form
        onSubmit={() => test.mutate(undefined)}
        button={t("test.button")}
        busy={test.isPending}
        error={test.error}
        fields={["username", "password"]}
      >
        <TextField
          technical
          required
          label={t("test.who")}
          help="test_username"
          name="username"
          autoComplete="off"
          autoCapitalize="none"
          error={test.error}
          value={data.username}
          onChange={(e) => change({ username: e.target.value })}
        />
        <PasswordField
          label={t("field.password")}
          help="test_password"
          name="password"
          autoComplete="off"
          hint={t("test.passwordHint")}
          error={test.error}
          value={data.password}
          onChange={(e) => change({ password: e.target.value })}
        />
        <Advanced
          open={more}
          onToggle={() => setMore(!more)}
          changed={data.method !== "pap" || Boolean(data.device_id)}
        >
          <SelectField
            label={t("test.router")}
            help="test_router"
            name="device_id"
            value={data.device_id}
            onChange={(e) => change({ device_id: e.target.value })}
          >
            <option value="">{t("test.anyRouter")}</option>
            {devices.data?.map((device) => (
              <option key={device.id} value={device.id}>
                {device.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={t("test.method")}
            help="test_method"
            name="method"
            value={data.method}
            onChange={(e) => change({ method: e.target.value })}
          >
            {["pap", "mschap", "chap"].map((method) => (
              <option key={method} value={method}>
                {t(`test.methods.${method}`)}
              </option>
            ))}
          </SelectField>
        </Advanced>
      </Form>
      <div role="status" className="empty:hidden">
        {result && (
          <Notice
            state={result.accepted ? "ok" : "problem"}
            title={t(result.accepted ? "test.works" : "test.fails")}
          >
            {result.accepted ? (
              <div className="mt-3">
                <Facts
                  items={[
                    [t("field.name"), <bdi key="n">{result.full_name || result.username}</bdi>],
                    [t("field.plan"), <bdi key="p">{result.plan ?? t("users.noPlan")}</bdi>],
                    [
                      t("limits.down"),
                      result.down_kbps ? format.speed(result.down_kbps) : t("common.unlimited"),
                    ],
                    [t("limits.up"), result.up_kbps ? format.speed(result.up_kbps) : t("common.unlimited")],
                    ...(result.until
                      ? [[t("test.until"), format.dateTime(result.until)] as [string, string]]
                      : []),
                  ]}
                />
                {result.slowed && (
                  <p className="mt-3">
                    <State state="warning">{t("test.slowed")}</State>
                  </p>
                )}
                {more && (
                  <div className="mt-3">
                    <p className="font-semibold">{t("test.sent")}</p>
                    {result.sent.length === 0 ? (
                      <p>{t("test.nothingSent")}</p>
                    ) : (
                      <ul>
                        {result.sent.map((item) => (
                          <li key={`${item.name} ${item.value}`} className="break-all">
                            <Ltr mono>
                              {item.name} = {item.value}
                            </Ltr>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <>
                <Reason code={result.reason} accepted={false} />
                {result.user_id && (
                  <Link to={`/users/${result.user_id}`} className={LINKS.quiet}>
                    {t("test.open", { name: isolate(result.full_name || result.username) })}
                  </Link>
                )}
              </>
            )}
          </Notice>
        )}
      </div>
      <ErrorBox error={devices.error} />
    </div>
  );
}

const SECTIONS = {
  does: 3,
  router: 5,
  cannot: 5,
  know: 3,
} as const;

/** “What this system can and can't do”. */
export function LimitsPage() {
  const { t } = useTranslation();
  useTitle(t("can.title"));
  return (
    <>
      <PageHeader
        back={{ to: "/tools", label: t("menu.tools") }}
        title={t("can.title")}
        text={t("can.text")}
      />
      <div className="max-w-200 space-y-4">
        {Object.entries(SECTIONS).map(([section, count]) => (
          <Card key={section} title={t(`can.${section}.title`)}>
            <ul className="list-disc space-y-3 ps-5">
              {Array.from({ length: count }, (_, index) => `can.${section}.${index + 1}`).map((key) => (
                <li key={key}>
                  <strong className="font-semibold">{t(`${key}.name`)}</strong> {t(`${key}.text`)}
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
    </>
  );
}
