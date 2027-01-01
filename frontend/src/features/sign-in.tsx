import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { chosenBeforeSignIn } from "../app/me";
import { Button, ErrorBox, Loading, Notice } from "../components/basics";
import { CheckField, ChoiceField, PasswordField, TextField } from "../components/fields";
import { Form } from "../components/form";
import { PlainPage } from "../components/shell";
import { ApiError, api, type SignInResult } from "../lib/api";
import { i18n, LANGUAGES, type Language, setLanguage } from "../lib/i18n";
import { Progress } from "./wizard";

const LINK = "inline-flex min-h-11 items-center text-primary underline underline-offset-4";

/** Only pages of this site, never an address somebody put into a link. */
export function safeTarget(from: unknown): string {
  return typeof from === "string" && /^\/(?![/\\])/.test(from) ? from : "/";
}

function useEnter() {
  const queries = useQueryClient();
  const navigate = useNavigate();
  const { state } = useLocation();
  return async (to?: string) => {
    queries.removeQueries({ queryKey: ["me"] });
    queries.removeQueries({ queryKey: ["setup"] });
    await navigate(to ?? safeTarget(state?.from), { replace: true });
  };
}

export function LoginPage() {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [second, setSecond] = useState(false);
  const enter = useEnter();
  const changed = useLocation().state?.changed === true;
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => api<{ needed: boolean }>("GET", "/setup") });
  const send = useMutation({
    mutationFn: () => api<SignInResult>("POST", "/auth/login", { email: email.trim(), password }),
    onSuccess: (result) => {
      setPassword("");
      if (result.second_factor_needed) setSecond(true);
      else void enter();
    },
  });
  if (setup.data?.needed) return <Navigate to="/setup" replace />;
  if (second) return <SecondStep back={() => setSecond(false)} />;
  return (
    <PlainPage title={t("signIn.title")} text={t("signIn.text")}>
      {changed && (
        <div className="mb-5" role="status">
          <Notice state="ok" title={t("newPassword.done")} />
        </div>
      )}
      <Form
        onSubmit={() => send.mutate()}
        button={t("signIn.button")}
        busy={send.isPending}
        error={send.error}
        fields={["email", "password"]}
        extra={
          <Link to="/forgot-password" className={LINK}>
            {t("signIn.forgot")}
          </Link>
        }
      >
        <TextField
          technical
          label={t("field.email")}
          help="sign_in_email"
          name="email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={send.error}
        />
        <PasswordField
          label={t("field.password")}
          help="sign_in_password"
          name="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={send.error}
        />
      </Form>
    </PlainPage>
  );
}

function SecondStep({ back }: { back: () => void }) {
  const { t } = useTranslation();
  const [recovery, setRecovery] = useState(false);
  const [code, setCode] = useState("");
  const enter = useEnter();
  const send = useMutation({
    mutationFn: () =>
      api<SignInResult>("POST", "/auth/second-factor", recovery ? { recovery_code: code } : { code }),
    onSuccess: () => void enter(),
  });
  const expired = send.error instanceof ApiError && send.error.code === "second_step_expired";
  return (
    <PlainPage title={t("second.title")} text={t(recovery ? "second.recoveryText" : "second.text")}>
      <Form
        key={String(recovery)}
        onSubmit={() => send.mutate()}
        button={t("signIn.button")}
        busy={send.isPending}
        error={send.error}
        fields={["code", "recovery_code"]}
        extra={
          <>
            <button
              type="button"
              className={LINK}
              onClick={() => {
                setRecovery(!recovery);
                setCode("");
                send.reset();
              }}
            >
              {t(recovery ? "second.useApp" : "second.useRecovery")}
            </button>
            {expired && (
              <button type="button" className={LINK} onClick={back}>
                {t("second.back")}
              </button>
            )}
          </>
        }
      >
        <TextField
          technical
          autoFocus
          label={t(recovery ? "field.recoveryCode" : "field.code")}
          help={recovery ? "recovery_code" : "two_factor_code"}
          name={recovery ? "recovery_code" : "code"}
          autoComplete="one-time-code"
          inputMode={recovery ? "text" : "numeric"}
          required
          value={code}
          onChange={(e) => setCode(e.target.value)}
          error={send.error}
        />
      </Form>
    </PlainPage>
  );
}

export function SetupPage() {
  const { t } = useTranslation();
  const [data, setData] = useState({ setup_code: "", name: "", email: "", password: "" });
  const [welcome, setWelcome] = useState(true);
  const [phone, setPhone] = useState(false);
  const enter = useEnter();
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => api<{ needed: boolean }>("GET", "/setup") });
  const send = useMutation({
    mutationFn: () =>
      api<SignInResult>("POST", "/setup/claim", {
        ...data,
        email: data.email.trim(),
        language: i18n.language,
      }),
    onSuccess: () => {
      chosenBeforeSignIn.language = null;
      void enter(phone ? "/setup/two-factor" : "/setup/start");
    },
  });
  const field = (name: keyof typeof data) => ({
    name,
    value: data[name],
    error: send.error,
    required: true,
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  if (setup.data && !setup.data.needed && !send.isSuccess) return <Navigate to="/setup/start" replace />;
  if (welcome)
    return (
      <PlainPage title={t("setup.title")} text={t("wizard.welcome.text")}>
        <Progress step={1} />
        <ChoiceField
          label={t("wizard.welcome.language")}
          help="your_language"
          name="language"
          value={i18n.language as Language}
          onChange={(language) => {
            chosenBeforeSignIn.language = language;
            void setLanguage(language);
          }}
          choices={(Object.keys(LANGUAGES) as Language[]).map((value) => ({
            value,
            title: <span lang={value}>{LANGUAGES[value]}</span>,
          }))}
        />
        <p className="mt-3 text-sm text-muted">{t("wizard.welcome.change")}</p>
        <Button look="primary" className="mt-6" onClick={() => setWelcome(false)}>
          {t("wizard.welcome.start")}
        </Button>
      </PlainPage>
    );
  return (
    <PlainPage title={t("wizard.account.title")} text={t("setup.text")}>
      <Progress step={2} />
      <Form
        onSubmit={() => send.mutate()}
        button={t("setup.button")}
        busy={send.isPending}
        error={send.error}
        fields={Object.keys(data)}
      >
        <TextField
          technical
          label={t("field.setupCode")}
          help="setup_code"
          autoComplete="off"
          hint={
            <>
              {t("setup.lostCode")}{" "}
              <bdi dir="ltr" className="font-mono">
                sudo easyradius setup-code
              </bdi>
            </>
          }
          {...field("setup_code")}
        />
        <TextField label={t("field.yourName")} help="your_name" autoComplete="name" {...field("name")} />
        <TextField
          technical
          label={t("field.email")}
          help="your_email"
          type="email"
          autoComplete="username"
          {...field("email")}
        />
        <PasswordField
          meter
          label={t("field.newPassword")}
          help="new_password"
          autoComplete="new-password"
          hint={t("password.rule")}
          {...field("password")}
        />
        <CheckField
          label={t("wizard.account.phone")}
          help="require_phone_code"
          hint={t("wizard.account.phoneText")}
          name="phone"
          checked={phone}
          onChange={setPhone}
        />
      </Form>
    </PlainPage>
  );
}

export function ForgotPage() {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const send = useMutation({
    mutationFn: () => api("POST", "/auth/forgot-password", { email: email.trim() }),
  });
  const back = (
    <Link to="/login" className={LINK}>
      {t("signIn.back")}
    </Link>
  );
  return (
    <PlainPage title={t("forgot.title")} text={t("forgot.text")}>
      {send.isSuccess ? (
        <div role="status" className="space-y-4">
          <Notice state="ok" title={t("forgot.sent")}>
            <p>{t("forgot.sentText")}</p>
          </Notice>
          {back}
        </div>
      ) : (
        <Form
          onSubmit={() => send.mutate()}
          button={t("forgot.button")}
          busy={send.isPending}
          error={send.error}
          fields={["email"]}
          extra={back}
        >
          <TextField
            technical
            label={t("field.email")}
            help="sign_in_email"
            name="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            error={send.error}
          />
        </Form>
      )}
      <p className="mt-8 text-sm text-muted">
        {t("forgot.noEmail")}{" "}
        <bdi dir="ltr" className="font-mono">
          sudo easyradius reset-admin-password
        </bdi>
      </p>
    </PlainPage>
  );
}

/** Reset and invitation links. The secret part is after the #, so it never reaches a server log. */
export function NewPasswordPage() {
  const { t } = useTranslation();
  const [token] = useState(() => window.location.hash.slice(1));
  const [password, setPassword] = useState("");
  const navigate = useNavigate();
  const link = useQuery({
    queryKey: ["link", token],
    queryFn: () =>
      api<{ purpose: string; email: string; name: string }>("POST", "/auth/check-link", { token }),
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
  });
  useEffect(() => window.history.replaceState(window.history.state, "", window.location.pathname), []);
  const send = useMutation({
    mutationFn: () => api("POST", "/auth/reset-password", { token, password }),
    onSuccess: () => navigate("/login", { replace: true, state: { changed: true } }),
  });
  if (link.isPending)
    return (
      <PlainPage title={t("newPassword.title")}>
        <Loading />
      </PlainPage>
    );
  if (link.isError)
    return (
      <PlainPage title={t("newPassword.badLink")}>
        <ErrorBox error={link.error} />
        <Link to="/forgot-password" className={`${LINK} mt-4`}>
          {t("newPassword.askAgain")}
        </Link>
      </PlainPage>
    );
  const invited = link.data.purpose === "admin_invite";
  return (
    <PlainPage
      title={invited ? t("newPassword.welcome", { name: link.data.name }) : t("newPassword.title")}
      text={t(invited ? "newPassword.welcomeText" : "newPassword.text")}
    >
      <Form
        onSubmit={() => send.mutate()}
        button={t("newPassword.button")}
        busy={send.isPending}
        error={send.error}
        fields={["password"]}
      >
        <input type="hidden" autoComplete="username" name="username" value={link.data.email} />
        <p>
          {t("field.email")}:{" "}
          <bdi dir="ltr" className="font-mono">
            {link.data.email}
          </bdi>
        </p>
        <PasswordField
          meter
          label={t("field.newPassword")}
          help="new_password"
          name="password"
          autoComplete="new-password"
          hint={t("password.rule")}
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={send.error}
        />
      </Form>
    </PlainPage>
  );
}
