import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useMay } from "../app/me";
import { Button, Card, ErrorBox, LINKS, Ltr, Notice, State } from "../components/basics";
import {
  CheckField,
  LanguageOptions,
  NoteField,
  NumberField,
  PasswordField,
  SelectField,
  TextField,
} from "../components/fields";
import { Form, SettingsHeader } from "../components/form";
import { Loaded, Table, useGet } from "../components/lists";
import { useChange } from "../components/overlays";
import { api } from "../lib/api";
import { useFormat, useMany } from "../lib/format";

// Names of companies, the same in every language.
const PROVIDERS = { twilio: "Twilio", unifonic: "Unifonic", vonage: "Vonage" } as const;

interface Switches {
  usage_email: boolean;
  usage_sms: boolean;
  expiring_email: boolean;
  expiring_sms: boolean;
  expiring_days: number;
  language: string;
  email_ready: boolean;
  sms_ready: boolean;
}
interface Words {
  event: string;
  channel: string;
  language: string;
  subject: string | null;
  body: string;
  own: boolean;
  words: string[];
}
interface Sent {
  at: string;
  event: string;
  channel: string;
  recipient: string;
  status: string;
  error: string | null;
}

export function MessagesPage() {
  const switches = useGet<Switches>(["messages"], "/settings/messages");
  return (
    <>
      <SettingsHeader page="messages" />
      <Loaded query={switches}>
        {(data) => (
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <SwitchesForm key={JSON.stringify(data)} start={data} />
            <Texts />
            <LastMessages />
          </div>
        )}
      </Loaded>
    </>
  );
}

function SwitchesForm({ start }: { start: Switches }) {
  const { t } = useTranslation();
  const providers = useMay("settings.manage");
  const [data, setData] = useState(start);
  const save = useChange({
    run: () => {
      const { email_ready, sms_ready, ...body } = data;
      return api("PUT", "/settings/messages", body);
    },
    done: t("common.saved"),
    refresh: ["messages"],
  });
  const check = (name: "usage_email" | "usage_sms" | "expiring_email" | "expiring_sms") => ({
    name,
    checked: data[name],
    onChange: (on: boolean) => setData({ ...data, [name]: on }),
  });
  const missing = (["email", "sms"] as const).filter((way) => !start[`${way}_ready`]);
  return (
    <Card title={t("messages.when")}>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
        busy={save.isPending}
        error={save.error}
        fields={["expiring_days"]}
      >
        {missing.map((way) => (
          <Notice key={way} state={way === "email" ? "warning" : "info"}>
            <p>{t(`messages.missing.${way}`)}</p>
            {providers && (
              <Link to={`/settings/${way}`} className={LINKS.quiet}>
                {t(`messages.setUp.${way}`)}
              </Link>
            )}
          </Notice>
        ))}
        <fieldset>
          <legend className="font-semibold">{t("messages.usage")}</legend>
          <CheckField label={t("messages.byEmail")} help="message_usage_email" {...check("usage_email")} />
          <CheckField label={t("messages.bySms")} help="message_usage_sms" {...check("usage_sms")} />
        </fieldset>
        <fieldset>
          <legend className="font-semibold">{t("messages.expiring")}</legend>
          <CheckField label={t("messages.byEmail")} help="message_end_email" {...check("expiring_email")} />
          <CheckField label={t("messages.bySms")} help="message_end_sms" {...check("expiring_sms")} />
        </fieldset>
        <NumberField
          required
          label={t("messages.days")}
          help="message_days"
          name="expiring_days"
          unit={t("duration.names.days")}
          error={save.error}
          value={data.expiring_days}
          onChange={(value) => setData({ ...data, expiring_days: value ?? 0 })}
        />
        <SelectField
          label={t("messages.language")}
          help="message_language"
          name="language"
          value={data.language}
          onChange={(e) => setData({ ...data, language: e.target.value })}
        >
          <LanguageOptions />
        </SelectField>
      </Form>
    </Card>
  );
}

const EVENTS = ["usage_80", "usage_100", "expiring"] as const;

function Texts() {
  const { t, i18n } = useTranslation();
  const list = useGet<Words[]>(["message-texts"], "/message-templates");
  const [which, setWhich] = useState({ event: "usage_80", channel: "email", language: i18n.language });
  const pick = (name: keyof typeof which) => ({
    name,
    value: which[name],
    onChange: (e: { target: { value: string } }) => setWhich({ ...which, [name]: e.target.value }),
  });
  return (
    <Card title={t("messages.texts")}>
      <div className="mb-5 grid gap-4 sm:grid-cols-2 sm:[&>:first-child]:col-span-2">
        <SelectField label={t("messages.event")} help="message_event" {...pick("event")}>
          {EVENTS.map((event) => (
            <option key={event} value={event}>
              {t(`messages.events.${event}`)}
            </option>
          ))}
        </SelectField>
        <SelectField label={t("messages.way")} help="message_way" {...pick("channel")}>
          <option value="email">{t("field.email")}</option>
          <option value="sms">SMS</option>
        </SelectField>
        <SelectField label={t("common.language")} help="message_text_language" {...pick("language")}>
          <LanguageOptions />
        </SelectField>
      </div>
      <Loaded query={list}>
        {(all) => {
          const one = all.find(
            (w) => w.event === which.event && w.channel === which.channel && w.language === which.language,
          );
          return one ? <TextForm key={JSON.stringify(one)} start={one} /> : null;
        }}
      </Loaded>
    </Card>
  );
}

function TextForm({ start }: { start: Words }) {
  const { t } = useTranslation();
  const many = useMany();
  const [data, setData] = useState({ subject: start.subject ?? "", body: start.body });
  const { event, channel, language } = start;
  const body = { event, channel, language, subject: data.subject || null, body: data.body };
  const look = useChange({
    run: () =>
      api<{ subject: string | null; body: string; parts: number }>(
        "POST",
        "/message-templates/preview",
        body,
      ),
  });
  const save = useChange({
    run: (reset: boolean) =>
      reset ? api("POST", "/message-templates/reset", body) : api("PUT", "/message-templates", body),
    done: t("common.saved"),
    refresh: ["message-texts"],
  });
  return (
    <Form
      onSubmit={() => save.mutate(false)}
      button={t("common.save")}
      busy={save.isPending}
      error={save.error ?? look.error}
      fields={["subject", "body"]}
      extra={
        <>
          <Button busy={look.isPending} onClick={() => look.mutate(undefined)}>
            {t("messages.preview")}
          </Button>
          {start.own && <Button onClick={() => save.mutate(true)}>{t("messages.reset")}</Button>}
        </>
      }
    >
      {channel === "email" && (
        <TextField
          required
          label={t("messages.subject")}
          help="message_subject"
          name="subject"
          maxLength={150}
          error={save.error ?? look.error}
          value={data.subject}
          onChange={(e) => setData({ ...data, subject: e.target.value })}
        />
      )}
      <NoteField
        rows={channel === "email" ? 9 : 4}
        label={t("messages.body")}
        help="message_body"
        name="body"
        error={save.error ?? look.error}
        value={data.body}
        onChange={(value) => setData({ ...data, body: value })}
      />
      <details>
        <summary className="inline-flex min-h-11 cursor-pointer items-center text-primary underline">
          {t("messages.words")}
        </summary>
        <dl className="space-y-1">
          {start.words.map((word) => (
            <div key={word} className="flex flex-wrap gap-x-3">
              <dt>
                <Ltr mono>{`{${word}}`}</Ltr>
              </dt>
              <dd className="text-muted">{t(`messages.word.${word}`)}</dd>
            </div>
          ))}
        </dl>
      </details>
      <div role="status" className="empty:hidden">
        {look.data && (
          <div className="rounded-control border border-control bg-background p-4" lang={language}>
            <p className="mb-2 text-sm text-muted">{t("messages.example")}</p>
            {look.data.subject && (
              <p dir="auto" className="font-semibold">
                {look.data.subject}
              </p>
            )}
            <p dir="auto" className="whitespace-pre-wrap">
              {look.data.body}
            </p>
            {channel === "sms" && (
              <p className="mt-2 text-sm text-muted">{many("messages.parts", look.data.parts)}</p>
            )}
          </div>
        )}
      </div>
    </Form>
  );
}

function LastMessages() {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const list = useGet<Sent[]>(["messages-sent"], "/messages", { every: 30_000 });
  const why = (error: string | null) =>
    error && i18n.exists(`messages.error.${error}`) ? t(`messages.error.${error}`) : null;
  return (
    <Card title={t("messages.last")} className="lg:col-span-2">
      <Loaded query={list}>
        {(rows) =>
          rows.length === 0 ? (
            <p className="text-muted">{t("messages.none")}</p>
          ) : (
            <Table
              caption={t("messages.last")}
              rows={rows}
              rowKey={(row) => `${row.at} ${row.recipient} ${row.channel}`}
              columns={[
                {
                  title: t("messages.recipient"),
                  cell: (row) => (
                    <>
                      <Ltr>{row.recipient}</Ltr>
                      <span className="block text-sm text-muted">{format.dateTime(row.at)}</span>
                    </>
                  ),
                },
                {
                  title: t("messages.event"),
                  wide: true,
                  cell: (row) =>
                    t(
                      i18n.exists(`messages.events.${row.event}`)
                        ? `messages.events.${row.event}`
                        : "messages.events.other",
                    ),
                },
                {
                  title: t("users.result"),
                  cell: (row) => (
                    <State
                      state={row.status === "sent" ? "ok" : row.status === "failed" ? "problem" : "unknown"}
                    >
                      {t(`messages.status.${row.status}`)}
                      {why(row.error) && <span className="block text-sm text-muted">{why(row.error)}</span>}
                    </State>
                  ),
                },
              ]}
            />
          )
        }
      </Loaded>
    </Card>
  );
}

interface SmsSettings {
  provider: "twilio" | "unifonic" | "vonage" | "other";
  account: string;
  sender: string;
  country_code: string | null;
  url: string | null;
  to_field: string;
  text_field: string;
  sender_field: string;
  body: "json" | "form";
}
interface SmsInfo {
  configured: boolean;
  settings: SmsSettings | null;
  secret_set: boolean;
  last_test_at: string | null;
  last_test_ok: boolean | null;
}
const PATH = "/settings/providers/sms";
const NEW: SmsSettings = {
  provider: "twilio",
  account: "",
  sender: "",
  country_code: null,
  url: null,
  to_field: "to",
  text_field: "text",
  sender_field: "from",
  body: "json",
};

export function SmsPage() {
  const info = useGet<SmsInfo>(["sms"], PATH);
  return (
    <>
      <SettingsHeader page="sms" />
      <Loaded query={info}>
        {(data) => (
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <SmsForm start={data} />
            <SmsTest info={data} />
          </div>
        )}
      </Loaded>
    </>
  );
}

function SmsForm({ start }: { start: SmsInfo }) {
  const { t } = useTranslation();
  const [data, setData] = useState<SmsSettings>(start.settings ?? NEW);
  const [secret, setSecret] = useState("");
  const save = useChange({
    run: () => api("PUT", PATH, { ...data, ...(secret && { secret }) }),
    done: t("common.saved"),
    refresh: ["sms", "messages"],
    after: () => setSecret(""),
  });
  const field = (name: keyof SmsSettings) => ({
    name,
    error: save.error,
    value: data[name] ?? "",
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  const own = data.provider === "other";
  return (
    <Card title={t("sms.provider")}>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
        busy={save.isPending}
        error={save.error}
        fields={[
          "account",
          "sender",
          "country_code",
          "secret",
          "url",
          "to_field",
          "text_field",
          "sender_field",
        ]}
      >
        <SelectField label={t("sms.provider")} help="sms_provider" {...field("provider")}>
          {Object.entries(PROVIDERS).map(([key, name]) => (
            <option key={key} value={key}>
              {name}
            </option>
          ))}
          <option value="other">{t("sms.other")}</option>
        </SelectField>
        {own && (
          <TextField
            technical
            required
            label={t("sms.url")}
            help="sms_url"
            placeholder="https://sms.example.com/send"
            {...field("url")}
            onChange={(e) => setData({ ...data, url: e.target.value.trim() || null })}
          />
        )}
        {(data.provider === "twilio" || data.provider === "vonage") && (
          <TextField
            technical
            required
            autoComplete="off"
            label={t(`sms.account.${data.provider}`)}
            help="sms_account"
            {...field("account")}
          />
        )}
        <PasswordField
          label={t(`sms.secret.${data.provider}`)}
          help="sms_secret"
          name="secret"
          autoComplete="new-password"
          hint={start.secret_set ? t("sms.secretKept") : undefined}
          error={save.error}
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
        />
        <TextField technical label={t("sms.sender")} help="sms_sender" maxLength={20} {...field("sender")} />
        <TextField
          technical
          inputMode="numeric"
          label={t("sms.country")}
          help="sms_country"
          placeholder="964"
          {...field("country_code")}
          onChange={(e) => setData({ ...data, country_code: e.target.value.replace(/^[+0]+/, "") || null })}
        />
        {own && (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField
                technical
                required
                label={t("sms.toField")}
                help="sms_to_field"
                {...field("to_field")}
              />
              <TextField
                technical
                required
                label={t("sms.textField")}
                help="sms_text_field"
                {...field("text_field")}
              />
              <TextField
                technical
                label={t("sms.senderField")}
                help="sms_sender_field"
                {...field("sender_field")}
              />
              <SelectField label={t("sms.format")} help="sms_format" {...field("body")}>
                <option value="json">JSON</option>
                <option value="form">{t("sms.form")}</option>
              </SelectField>
            </div>
            <p className="text-sm text-muted">{t("sms.otherText")}</p>
          </>
        )}
      </Form>
    </Card>
  );
}

function SmsTest({ info }: { info: SmsInfo }) {
  const { t } = useTranslation();
  const format = useFormat();
  const [to, setTo] = useState("");
  const send = useChange({
    run: () => api("POST", `${PATH}/test`, { to: to.trim() }),
    done: t("sms.testSent"),
    refresh: ["sms"],
  });
  const remove = useChange({
    run: () => api("DELETE", PATH),
    done: t("sms.removed"),
    refresh: ["sms", "messages"],
  });
  return (
    <Card title={t("email.test")}>
      {info.configured ? (
        <>
          <p className="mb-4">
            <State state={info.last_test_ok === null ? "unknown" : info.last_test_ok ? "ok" : "problem"}>
              {info.last_test_at
                ? t(info.last_test_ok ? "email.lastOk" : "email.lastBad", {
                    when: format.ago(info.last_test_at),
                  })
                : t("email.neverTested")}
            </State>
          </p>
          <Form
            onSubmit={() => send.mutate(undefined)}
            button={t("sms.sendTest")}
            busy={send.isPending}
            error={send.error}
            fields={["to"]}
            extra={
              <Button busy={remove.isPending} onClick={() => remove.mutate(undefined)}>
                {t("sms.remove")}
              </Button>
            }
          >
            <TextField
              technical
              required
              type="tel"
              label={t("field.phone")}
              help="sms_test_to"
              name="to"
              placeholder="+964 770 123 4567"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              error={send.error}
            />
          </Form>
          <ErrorBox error={remove.error} />
        </>
      ) : (
        <p className="text-muted">{t("sms.saveFirst")}</p>
      )}
    </Card>
  );
}
