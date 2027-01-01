import { Check } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate, useParams } from "react-router";
import { useMay, useMe } from "../app/me";
import { Button, Card, ErrorBox, LINKS, Ltr, Notice, State } from "../components/basics";
import { Loaded, useGet } from "../components/lists";
import { useChange } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Connections, type Organization, type PersonDetails, type Plan } from "../lib/api";
import { useMany } from "../lib/format";
import { TwoFactor } from "./account";
import { ConnectionsForm, ServerAddressForm } from "./connections";
import { AddDevice, useDevices } from "./devices";
import { OrganizationForm } from "./organization";
import { NewPlan, usePlanLine } from "./plans";
import { TestLogin } from "./tools";
import { nameOf, PersonForm, usePlans } from "./users";

const STEPS = ["organization", "users", "connections", "router", "plan", "test"] as const;
type Step = (typeof STEPS)[number];
/** Language and the admin account come first, and the summary last. */
const TOTAL = STEPS.length + 3;

export interface WizardState {
  steps: { key: Step; status: "open" | "done" | "skipped" }[];
  next: Step | null;
  finished: boolean;
}
export const useWizard = (enabled = true) => useGet<WizardState>(["wizard"], "/setup/steps", { enabled });

export function Progress({ step }: { step: number }) {
  const { t } = useTranslation();
  return (
    <div className="mb-6">
      <p className="text-sm text-muted">{t("wizard.step", { step: String(step), total: String(TOTAL) })}</p>
      <div aria-hidden className="mt-2 flex gap-1">
        {Array.from({ length: TOTAL }, (_, index) => index + 1).map((n) => (
          <span key={n} className={`h-2 flex-1 rounded-full ${n <= step ? "bg-primary" : "bg-border"}`} />
        ))}
      </div>
    </div>
  );
}

/** Opens the first step that is not finished yet. */
export function WizardStart() {
  const wizard = useWizard();
  return (
    <Loaded query={wizard}>{(state) => <Navigate to={`/setup/${state.next ?? "summary"}`} replace />}</Loaded>
  );
}

export function WizardPage() {
  const { t } = useTranslation();
  const { step = "" } = useParams();
  const title = t(`wizard.${step}.title`);
  const known = step === "summary" || step === "two-factor" || (STEPS as readonly string[]).includes(step);
  useTitle(known ? title : t("common.noPage"));
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs for each new step
  useEffect(() => {
    window.scrollTo(0, 0);
    document.getElementById("page-title")?.focus({ preventScroll: true });
  }, [step]);
  if (!useMay("settings.manage") || !known) return <Navigate to="/" replace />;
  const index = (STEPS as readonly string[]).indexOf(step);
  return (
    <div className="mx-auto max-w-200">
      <Progress step={step === "summary" ? TOTAL : step === "two-factor" ? 2 : index + 3} />
      <h1 id="page-title" tabIndex={-1} className="text-[1.75rem] leading-9 font-semibold">
        {title}
      </h1>
      <p className="mt-1 mb-6 text-muted">{t(`wizard.${step}.text`)}</p>
      {step === "summary" ? (
        <Summary />
      ) : step === "two-factor" ? (
        <TwoFactorStep />
      ) : (
        <StepBody key={step} step={step as Step} />
      )}
    </div>
  );
}

function TwoFactorStep() {
  const { t } = useTranslation();
  const me = useMe();
  const next = (
    <Link to="/setup/start" className={me.two_factor ? LINKS.primary : LINKS.plain}>
      {t(me.two_factor ? "common.continue" : "wizard.later")}
    </Link>
  );
  return (
    <div className="space-y-5">
      <TwoFactor />
      {next}
    </div>
  );
}

function StepBody({ step }: { step: Step }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const index = STEPS.indexOf(step);
  const before = STEPS[index - 1];
  const go = useChange({
    run: (status: "done" | "skipped") => api("PUT", `/setup/steps/${step}`, { status }),
    refresh: ["wizard"],
    after: () => navigate(`/setup/${STEPS[index + 1] ?? "summary"}`),
  });
  const next = () => go.mutate("done");
  const body: Record<Step, ReactNode> = {
    organization: <OrganizationStep next={next} />,
    users: <UsersStep next={next} />,
    connections: <ConnectionsStep next={next} />,
    router: <RouterStep next={next} />,
    plan: <PlanStep next={next} />,
    test: <TestStep next={next} />,
  };
  return (
    <div className="space-y-6">
      {body[step]}
      <ErrorBox error={go.error} />
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-t pt-4">
        {before && (
          <Link to={`/setup/${before}`} className={LINKS.quiet}>
            {t("wizard.back")}
          </Link>
        )}
        <Button look="quiet" busy={go.isPending} onClick={() => go.mutate("skipped")}>
          {t("wizard.skip")}
        </Button>
      </div>
    </div>
  );
}

interface StepProps {
  next: () => void;
}

function Continue({ next }: StepProps) {
  const { t } = useTranslation();
  return (
    <Button look="primary" onClick={next}>
      {t("common.continue")}
    </Button>
  );
}

/** Nobody has chosen a time zone yet: the one of this computer is a better first guess. */
const atHome = <T extends Organization>(data: T): T => ({
  ...data,
  time_zone:
    data.time_zone === "UTC" ? Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" : data.time_zone,
});

function OrganizationStep({ next }: StepProps) {
  const { t } = useTranslation();
  const info = useGet<Organization & { has_logo: boolean }>(["organization"], "/settings/organization");
  return (
    <div className="space-y-4">
      <Card title={t("wizard.organization.server")}>
        <ServerAddressForm />
      </Card>
      <Card>
        <Loaded query={info}>
          {(data) => <OrganizationForm start={atHome(data)} button={t("common.continue")} done={next} />}
        </Loaded>
      </Card>
    </div>
  );
}

function UsersStep({ next }: StepProps) {
  const { t } = useTranslation();
  return (
    <div className="space-y-5">
      <Notice state="ok" title={t("wizard.users.here")}>
        <p>{t("wizard.users.hereText")}</p>
      </Notice>
      <p className="text-muted">{t("wizard.users.later")}</p>
      <Continue next={next} />
    </div>
  );
}

function ConnectionsStep({ next }: StepProps) {
  const { t } = useTranslation();
  const info = useGet<Connections & { need_new_password: number }>(["connections"], "/settings/connections");
  return (
    <Card>
      <Loaded query={info}>
        {(data) => <ConnectionsForm start={data} button={t("common.continue")} done={next} />}
      </Loaded>
    </Card>
  );
}

function RouterStep({ next }: StepProps) {
  const { t } = useTranslation();
  const devices = useDevices();
  const [adding, setAdding] = useState(false); // its instructions have their own button to continue
  return (
    <div className="space-y-5">
      {devices.data?.length && !adding ? (
        <Notice state="ok" title={t("wizard.router.have")}>
          <ul>
            {devices.data.map((device) => (
              <li key={device.id}>
                <bdi>{device.name}</bdi> · {device.brand_name} · <Ltr>{device.address}</Ltr>
              </li>
            ))}
          </ul>
          <div className="mt-3">
            <Continue next={next} />
          </div>
        </Notice>
      ) : null}
      <AddDevice added={() => setAdding(true)} done={next} />
    </div>
  );
}

function PlanStep({ next }: StepProps) {
  const { t } = useTranslation();
  const line = usePlanLine();
  const plans = usePlans();
  return (
    <Loaded query={plans}>
      {(list) =>
        list.length ? (
          <div className="space-y-5">
            <Notice state="ok" title={t("wizard.plan.have")}>
              <ul>
                {list.map((plan: Plan) => (
                  <li key={plan.id}>
                    <bdi>{plan.name}</bdi>: {line(plan)}
                  </li>
                ))}
              </ul>
            </Notice>
            <Continue next={next} />
          </div>
        ) : (
          <NewPlan short done={next} />
        )
      }
    </Loaded>
  );
}

function TestStep({ next }: StepProps) {
  const { t } = useTranslation();
  const users = useGet<{ items: PersonDetails[]; total: number }>(
    ["users", "first"],
    "/users?sort=-created&limit=1",
  );
  return (
    <Loaded query={users}>
      {(data) => <TestBody first={data.items[0]} next={next} text={t("wizard.test.first")} />}
    </Loaded>
  );
}

function TestBody({ first, next, text }: StepProps & { first?: PersonDetails; text: string }) {
  const { t } = useTranslation();
  const done = useChange({
    run: async (result: { user: PersonDetails; password: string | null }) => result,
  });
  const made = done.data;
  const person = made?.user ?? first;
  if (!person)
    return (
      <div className="space-y-4">
        <p>{text}</p>
        <Card>
          <PersonForm done={(result) => done.mutate(result)} />
        </Card>
      </div>
    );
  return (
    <div className="space-y-4">
      {made?.password && (
        <Notice state="ok" title={t("wizard.test.made", { name: nameOf(person) })}>
          <p>
            {t("field.userName")}: <Ltr mono>{person.username}</Ltr>
            <br />
            {t("field.password")}: <Ltr mono>{made.password}</Ltr>
          </p>
          <p className="text-sm text-muted">{t("wizard.test.write")}</p>
        </Notice>
      )}
      <Card>
        <TestLogin username={person.username} />
      </Card>
      <Continue next={next} />
    </div>
  );
}

interface Finished {
  ready: boolean;
  tests: { key: string; status: string; detail: { silent?: string[]; unsaid?: string[]; count?: number } }[];
}

function Summary() {
  const { t } = useTranslation();
  const many = useMany();
  const me = useMe();
  const wizard = useWizard();
  const devices = useDevices();
  const plans = usePlans();
  const users = useGet<{ total: number }>(["users", "count"], "/users?limit=1");
  const ways = useGet<Connections>(["connections"], "/settings/connections");
  const finish = useChange({
    run: () => api<Finished>("POST", "/setup/finish"),
    refresh: ["wizard", "checklist", "dashboard", "alerts"],
  });
  const chosen = (["secure_wifi", "guest_page", "vpn", "cable"] as const)
    .filter((way) => ways.data?.[way])
    .map((way) => t(`connections.${way}.title`));
  const names = (list?: { name: string }[]) => list?.map((item) => `\u2068${item.name}\u2069`).join(" · ");
  const facts: Record<Step, string | undefined> = {
    organization: me.organization.name,
    users: users.data && many("users.total", users.data.total),
    connections: chosen.join(" · "),
    router: names(devices.data),
    plan: names(plans.data),
    test: undefined,
  };
  const words: Record<string, string> = { done: "ok", skipped: "warning", open: "unknown" };
  const result = finish.data;
  return (
    <div className="space-y-5">
      <ul className="divide-y rounded-card border bg-surface">
        {wizard.data?.steps.map(({ key, status }) => (
          <li key={key} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
            <div className="min-w-0">
              <p className="font-semibold">{t(`wizard.${key}.short`)}</p>
              {facts[key] ? (
                <p className="text-muted">
                  <bdi>{facts[key]}</bdi>
                </p>
              ) : (
                <State state={words[status] ?? "unknown"}>{t(`wizard.status.${status}`)}</State>
              )}
            </div>
            <Link to={`/setup/${key}`} className={LINKS.quiet}>
              {t("wizard.change")}
            </Link>
          </li>
        ))}
      </ul>
      <ErrorBox error={finish.error} />
      {result && (
        <Card title={t("wizard.selfTest")}>
          <div role="status">
            <ul className="space-y-3">
              {result.tests.map(({ key, status, detail }) => (
                <li key={key}>
                  <State state={status}>{t(`wizard.tests.${key}.name`)}</State>
                  {status !== "ok" && (
                    <p className="ms-6.5 text-sm text-muted">
                      {t(`wizard.tests.${key}.fix`)}{" "}
                      <bdi>{(detail.silent ?? detail.unsaid ?? []).join(" · ")}</bdi>
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </Card>
      )}
      {result?.ready ? (
        <Link to="/" className={LINKS.primary}>
          <Check aria-hidden className="size-5" />
          {t("wizard.toHome")}
        </Link>
      ) : (
        <Button look="primary" busy={finish.isPending} onClick={() => finish.mutate(undefined)}>
          {t(result ? "common.tryAgain" : "wizard.finish")}
        </Button>
      )}
    </div>
  );
}
