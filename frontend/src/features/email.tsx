import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAdvanced } from "../app/advanced";
import { useMe } from "../app/me";
import { Card, ErrorBox, Loading, Notice, State } from "../components/basics";
import { PasswordField, SelectField, TextField } from "../components/fields";
import { Advanced, Form, SettingsHeader } from "../components/form";
import { useChange } from "../components/overlays";
import { api, type EmailSettings } from "../lib/api";
import { useFormat } from "../lib/format";

const PATH = "/settings/providers/email";

export function EmailPage() {
  const data = useQuery({ queryKey: ["email"], queryFn: () => api<EmailSettings>("GET", PATH) });
  return (
    <>
      <SettingsHeader page="email" />
      {data.isPending && <Loading />}
      {data.isError && <ErrorBox error={data.error} again={() => data.refetch()} />}
      {data.data && (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <EmailForm start={data.data} />
          <EmailTest settings={data.data} />
        </div>
      )}
    </>
  );
}

function EmailForm({ start }: { start: EmailSettings }) {
  const { t } = useTranslation();
  const [open, toggle] = useAdvanced();
  const [data, setData] = useState({
    host: start.host,
    port: String(start.port),
    security: start.security,
    username: start.username,
    from_address: start.from_address,
    from_name: start.from_name,
    password: "",
  });
  const save = useChange({
    run: () => {
      const { password, ...rest } = data;
      const body = { ...rest, port: Number(data.port), from_address: data.from_address.trim() };
      return api<EmailSettings>("PUT", PATH, password ? { ...body, password } : body);
    },
    done: t("common.saved"),
    refresh: ["email"],
    after: () => setData((old) => ({ ...old, password: "" })),
  });
  const field = (name: keyof typeof data) => ({
    name,
    value: data[name],
    error: save.error,
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  const shown = ["host", "username", "password", "from_address", "from_name"];
  return (
    <Card title={t("email.server")}>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
        busy={save.isPending}
        error={save.error}
        fields={open ? [...shown, "port", "security"] : shown}
      >
        <TextField
          technical
          required
          label={t("field.smtpHost")}
          help="smtp_host"
          placeholder="smtp.example.com"
          {...field("host")}
        />
        <TextField
          technical
          label={t("field.smtpUser")}
          help="smtp_user"
          autoComplete="off"
          {...field("username")}
        />
        <PasswordField
          label={t("field.smtpPassword")}
          help="smtp_password"
          autoComplete="new-password"
          hint={start.password_set ? t("email.passwordKept") : undefined}
          {...field("password")}
        />
        <TextField
          technical
          required
          type="email"
          label={t("field.fromAddress")}
          help="from_address"
          placeholder="wifi@example.com"
          {...field("from_address")}
        />
        <TextField label={t("field.fromName")} help="from_name" {...field("from_name")} />
        <Advanced open={open} onToggle={toggle} changed={start.port !== 587 || start.security !== "starttls"}>
          <SelectField
            label={t("field.smtpSecurity")}
            help="smtp_security"
            {...field("security")}
            onChange={(e) => {
              const security = e.target.value as EmailSettings["security"];
              setData({ ...data, security, port: { starttls: "587", tls: "465", none: "25" }[security] });
            }}
          >
            <option value="starttls">{t("email.starttls")}</option>
            <option value="tls">{t("email.tls")}</option>
            <option value="none">{t("email.none")}</option>
          </SelectField>
          {data.security === "none" && <Notice state="warning" title={t("email.noneWarning")} />}
          <TextField
            label={t("field.smtpPort")}
            help="smtp_port"
            type="number"
            min={1}
            max={65535}
            {...field("port")}
          />
        </Advanced>
      </Form>
    </Card>
  );
}

function EmailTest({ settings }: { settings: EmailSettings }) {
  const { t } = useTranslation();
  const format = useFormat();
  const queries = useQueryClient();
  const [to, setTo] = useState(useMe().email);
  const send = useChange({
    run: () =>
      api("POST", `${PATH}/test`, { to: to.trim() }).finally(() =>
        queries.invalidateQueries({ queryKey: ["email"] }),
      ),
    done: t("email.testSent"),
  });
  return (
    <Card title={t("email.test")}>
      {settings.configured ? (
        <>
          <p className="mb-4">
            <State
              state={settings.last_test_ok === null ? "unknown" : settings.last_test_ok ? "ok" : "problem"}
            >
              {settings.last_test_at
                ? t(settings.last_test_ok ? "email.lastOk" : "email.lastBad", {
                    when: format.ago(settings.last_test_at),
                  })
                : t("email.neverTested")}
            </State>
          </p>
          <Form
            onSubmit={() => send.mutate(undefined)}
            button={t("email.sendTest")}
            busy={send.isPending}
            error={send.error}
            fields={["to"]}
          >
            <TextField
              technical
              required
              type="email"
              label={t("field.testTo")}
              help="test_to"
              name="to"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              error={send.error}
            />
          </Form>
        </>
      ) : (
        <p className="text-muted">{t("email.saveFirst")}</p>
      )}
    </Card>
  );
}
