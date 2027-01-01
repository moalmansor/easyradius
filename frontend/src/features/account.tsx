import { useQuery } from "@tanstack/react-query";
import { toString as qr } from "qrcode";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useMe } from "../app/me";
import { Button, Card, ErrorBox, Loading, Ltr, Notice, PageHeader, State } from "../components/basics";
import { CopyField, PasswordField, SelectField, TextField } from "../components/fields";
import { Form } from "../components/form";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Me, type Session } from "../lib/api";
import { browserName } from "../lib/browser";
import { useFormat } from "../lib/format";
import { LANGUAGES, type Language, setLanguage } from "../lib/i18n";
import { setTheme, type Theme } from "../lib/theme";

export function AccountPage() {
  const { t } = useTranslation();
  useTitle(t("menu.account"));
  return (
    <>
      <PageHeader title={t("menu.account")} text={t("account.text")} />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Profile />
        <TwoFactor />
        <Password />
        <Sessions />
      </div>
    </>
  );
}

/** The organization asks for two-factor sign-in, so nothing else opens before it is set up. */
export function TwoFactorFirst() {
  const { t } = useTranslation();
  useTitle(t("account.twoFactor.title"));
  return (
    <>
      <PageHeader title={t("account.twoFactor.firstTitle")} text={t("account.twoFactor.firstText")} />
      <TwoFactor />
    </>
  );
}

function Profile() {
  const { t, i18n } = useTranslation();
  const me = useMe();
  const [name, setName] = useState(me.name);
  const [theme, setChosen] = useState<Theme>(me.theme);
  const save = useChange({
    run: () => api<Me>("PATCH", "/me", { name, theme }),
    done: t("common.saved"),
    refresh: ["me"],
    after: () => setTheme(theme),
  });
  return (
    <Card title={t("account.profile")}>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
        busy={save.isPending}
        error={save.error}
        fields={["name", "theme"]}
      >
        <TextField
          required
          label={t("field.yourName")}
          help="your_name"
          name="name"
          autoComplete="name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          error={save.error}
        />
        <p>
          {t("field.email")}: <Ltr mono>{me.email}</Ltr>
        </p>
        <SelectField
          label={t("field.language")}
          help="your_language"
          name="language"
          value={i18n.language}
          onChange={(e) => {
            const language = e.target.value as Language;
            void setLanguage(language);
            void api("PATCH", "/me", { language }).catch(() => {}); // The page itself has changed already.
          }}
        >
          {Object.entries(LANGUAGES).map(([code, label]) => (
            <option key={code} value={code} lang={code}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={t("field.theme")}
          help="theme"
          name="theme"
          value={theme}
          onChange={(e) => setChosen(e.target.value as Theme)}
          error={save.error}
        >
          {(["system", "light", "dark"] as const).map((one) => (
            <option key={one} value={one}>
              {t(`account.theme.${one}`)}
            </option>
          ))}
        </SelectField>
      </Form>
    </Card>
  );
}

function Password() {
  const { t } = useTranslation();
  const me = useMe();
  const [data, setData] = useState({ current_password: "", password: "" });
  const save = useChange({
    run: () => api("POST", "/me/password", data),
    done: t("account.passwordChanged"),
    refresh: ["sessions"],
    after: () => setData({ current_password: "", password: "" }),
  });
  return (
    <Card title={t("account.password")}>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("account.changePassword")}
        busy={save.isPending}
        error={save.error}
        fields={["current_password", "password"]}
      >
        <input type="hidden" autoComplete="username" name="username" value={me.email} />
        <PasswordField
          required
          label={t("field.currentPassword")}
          help="your_password"
          name="current_password"
          autoComplete="current-password"
          value={data.current_password}
          onChange={(e) => setData({ ...data, current_password: e.target.value })}
          error={save.error}
        />
        <PasswordField
          required
          meter
          label={t("field.newPassword")}
          help="new_password"
          name="password"
          autoComplete="new-password"
          hint={t("password.rule")}
          value={data.password}
          onChange={(e) => setData({ ...data, password: e.target.value })}
          error={save.error}
        />
        <p className="text-sm text-muted">{t("account.othersSignedOut")}</p>
      </Form>
    </Card>
  );
}

export function TwoFactor() {
  const { t } = useTranslation();
  const me = useMe();
  const { confirm } = useHelpers();
  const [secret, setSecret] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const start = useChange({
    run: () => api<{ secret: string; uri: string }>("POST", "/me/two-factor/start", {}),
    after: setSecret,
  });
  const enable = useChange({
    run: () => api<{ recovery_codes: string[] }>("POST", "/me/two-factor", { code }),
    after: (result) => {
      setSecret(null);
      setCode("");
      setCodes(result.recovery_codes);
    },
  });
  const finish = useChange({
    run: async () => setCodes(null),
    done: t("account.twoFactor.nowOn"),
    refresh: ["me"],
  });
  const disable = useChange({
    run: () => api("DELETE", "/me/two-factor"),
    done: t("account.twoFactor.nowOff"),
    refresh: ["me"],
  });
  const turnOff = async () => {
    const question = {
      title: t("account.twoFactor.offTitle"),
      text: t("account.twoFactor.offText"),
      button: t("account.twoFactor.turnOff"),
      danger: true,
    };
    if (await confirm(question)) disable.mutate(undefined);
  };
  return (
    <Card title={t("account.twoFactor.title")}>
      {codes ? (
        <RecoveryCodes codes={codes} done={() => finish.mutate(undefined)} />
      ) : secret ? (
        <div className="space-y-5">
          <ol className="list-decimal space-y-4 ps-5">
            <li>{t("account.twoFactor.step1")}</li>
            <li>
              {t("account.twoFactor.step2")}
              <QrCode text={secret.uri} label={t("account.twoFactor.qr")} />
              <CopyField label={t("account.twoFactor.byHand")} value={secret.secret} />
            </li>
            <li>{t("account.twoFactor.step3")}</li>
          </ol>
          <Form
            onSubmit={() => enable.mutate(undefined)}
            button={t("account.twoFactor.turnOn")}
            busy={enable.isPending}
            error={enable.error}
            fields={["code"]}
            extra={<Button onClick={() => setSecret(null)}>{t("common.cancel")}</Button>}
          >
            <TextField
              technical
              required
              label={t("field.code")}
              help="two_factor_code"
              name="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              error={enable.error}
            />
          </Form>
        </div>
      ) : (
        <div className="space-y-4">
          <p>{t("account.twoFactor.text")}</p>
          <p>
            <State state={me.two_factor ? "ok" : "warning"}>
              {t(me.two_factor ? "account.twoFactor.on" : "account.twoFactor.off")}
            </State>
          </p>
          <ErrorBox error={start.error ?? disable.error} />
          {me.two_factor ? (
            <Button busy={disable.isPending} onClick={turnOff}>
              {t("account.twoFactor.turnOff")}
            </Button>
          ) : (
            <Button look="primary" busy={start.isPending} onClick={() => start.mutate(undefined)}>
              {t("account.twoFactor.turnOn")}
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}

function QrCode({ text, label }: { text: string; label: string }) {
  const [image, setImage] = useState("");
  useEffect(() => {
    void qr(text, { type: "svg", margin: 2 }).then((svg) =>
      setImage(`data:image/svg+xml;utf8,${encodeURIComponent(svg)}`),
    );
  }, [text]);
  return (
    <div className="my-3 size-52">{image && <img src={image} alt={label} className="rounded-control" />}</div>
  );
}

function RecoveryCodes({ codes, done }: { codes: string[]; done: () => void }) {
  const { t } = useTranslation();
  const save = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([`EasyRADIUS\n\n${codes.join("\n")}\n`], { type: "text/plain" }),
    );
    link.download = "easyradius-recovery-codes.txt";
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <div className="space-y-4">
      <Notice state="warning" title={t("account.recovery.title")}>
        <p>{t("account.recovery.text")}</p>
      </Notice>
      <ul dir="ltr" className="grid grid-cols-2 gap-2 font-mono text-lg">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-3">
        <Button onClick={save}>{t("account.recovery.download")}</Button>
        <Button look="primary" onClick={done}>
          {t("account.recovery.done")}
        </Button>
      </div>
    </div>
  );
}

function Sessions() {
  const { t } = useTranslation();
  const format = useFormat();
  const [asked, setAsked] = useState<Session | null>(null);
  const list = useQuery({ queryKey: ["sessions"], queryFn: () => api<Session[]>("GET", "/me/sessions") });
  const end = useChange({
    run: (id: string) => api("DELETE", `/me/sessions/${id}`),
    done: t("account.sessionEnded"),
    refresh: ["sessions"],
  });
  return (
    <Card title={t("account.sessions")}>
      {list.isPending && <Loading />}
      <ErrorBox error={list.error ?? end.error} again={list.error ? () => list.refetch() : undefined} />
      <ul className="divide-y">
        {list.data?.map((one) => (
          <li key={one.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0">
            <div>
              <p className="font-semibold">{browserName(one.user_agent) ?? t("account.unknownBrowser")}</p>
              <p className="text-sm text-muted">
                <Ltr>{one.ip}</Ltr> · {one.this_one ? t("account.thisDevice") : format.ago(one.last_seen_at)}
              </p>
            </div>
            {!one.this_one && <Button onClick={() => setAsked(one)}>{t("account.endSession")}</Button>}
          </li>
        ))}
      </ul>
      <Modal
        open={asked !== null}
        title={t("account.endTitle")}
        text={t("account.endText")}
        onClose={() => setAsked(null)}
      >
        <div className="flex flex-wrap gap-3">
          <Button
            look="danger"
            onClick={() => {
              if (asked) end.mutate(asked.id);
              setAsked(null);
            }}
          >
            {t("account.endSession")}
          </Button>
          <Button onClick={() => setAsked(null)}>{t("common.cancel")}</Button>
        </div>
      </Modal>
    </Card>
  );
}
