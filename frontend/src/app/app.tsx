import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Component, lazy, type ReactNode, Suspense, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router";
import { ErrorBox, Loading, PageHeader } from "../components/basics";
import { Overlays } from "../components/overlays";
import { PlainPage, Shell, WizardShell } from "../components/shell";
import { AccountPage, TwoFactorFirst } from "../features/account";
import { AdminsPage } from "../features/admins";
import { AuditPage } from "../features/audit";
import { CertificatePage } from "../features/certificate";
import { ConnectionsPage, ServerPage } from "../features/connections";
import { DevicePage, DevicesPage, NewDevicePage, ServerDownPage } from "../features/devices";
import { EmailPage } from "../features/email";
import { HomePage } from "../features/home";
import { ImportPage, YearChangePage } from "../features/import";
import { HistoryPage, LivePage } from "../features/live";
import { OrganizationPage } from "../features/organization";
import { NewPlanPage, PlanPage, PlansPage } from "../features/plans";
import { SecurityPage } from "../features/security";
import { SettingsPage } from "../features/settings";
import { ForgotPage, LoginPage, NewPasswordPage, SetupPage } from "../features/sign-in";
import { LimitsPage, TestPage, ToolsPage } from "../features/tools";
import { UserPage } from "../features/user";
import { UsersPage } from "../features/users";
import { VoucherSettingsPage, VouchersPage } from "../features/vouchers";
import { WizardPage, WizardStart } from "../features/wizard";
import { ApiError, api, onSignedOut } from "../lib/api";
import { MeProvider, useMay, useMeQuery } from "./me";

// Opened less often: loaded when needed.
const ReportsPage = lazy(async () => ({ default: (await import("../features/reports")).ReportsPage }));
const MessagesPage = lazy(async () => ({ default: (await import("../features/messages")).MessagesPage }));
const SmsPage = lazy(async () => ({ default: (await import("../features/messages")).SmsPage }));
const CalendarPage = lazy(async () => ({ default: (await import("../features/calendar")).CalendarPage }));

function makeClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (count, error) =>
          count < 2 && !(error instanceof ApiError && error.status > 0 && error.status < 500),
      },
    },
  });
}

/** Shows a page to signed-in admins, and sends everybody else to the right place. */
function SignedIn() {
  const me = useMeQuery();
  const setup = useQuery({
    queryKey: ["setup"],
    queryFn: () => api<{ needed: boolean }>("GET", "/setup"),
    enabled: me.isError,
  });
  const { pathname } = useLocation();
  const { t } = useTranslation();
  if (me.data)
    return (
      <MeProvider me={me.data}>
        <Overlays>
          {pathname.startsWith("/setup/") && !me.data.must_set_two_factor ? (
            <WizardShell>
              <Outlet />
            </WizardShell>
          ) : (
            <Shell>
              {me.data.must_set_two_factor ? (
                <TwoFactorFirst />
              ) : (
                <Suspense fallback={<Loading />}>
                  <Outlet />
                </Suspense>
              )}
            </Shell>
          )}
        </Overlays>
      </MeProvider>
    );
  const signedOut = me.error instanceof ApiError && me.error.status === 401;
  if (signedOut && setup.data)
    return setup.data.needed ? (
      <Navigate to="/setup" replace />
    ) : (
      <Navigate to="/login" replace state={{ from: pathname }} />
    );
  if (me.isError && (!signedOut || setup.isError))
    return (
      <PlainPage title={t("common.cannotOpen")}>
        <ErrorBox error={signedOut ? setup.error : me.error} again={() => me.refetch()} />
      </PlainPage>
    );
  return (
    <div className="p-10">
      <Loading />
    </div>
  );
}

function Needs({ permission, children }: { permission: string; children: ReactNode }) {
  const { t } = useTranslation();
  if (useMay(permission)) return children;
  return <PageHeader title={t("common.notYours")} text={t("common.notYoursText")} />;
}

function NotFound() {
  const { t } = useTranslation();
  return <PageHeader title={t("common.noPage")} text={t("common.noPageText")} />;
}

/** A mistake in the program must never leave an empty page. */
class Catch extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? <Broken /> : this.props.children;
  }
}

function Broken() {
  const { t } = useTranslation();
  return (
    <main className="mx-auto max-w-lg p-10">
      <h1 className="text-2xl font-semibold">{t("errors.unknown.title")}</h1>
      <a className="text-primary underline" href="/">
        {t("common.openHome")}
      </a>
    </main>
  );
}

export function Pages() {
  const needs = (permission: string, page: ReactNode) => <Needs permission={permission}>{page}</Needs>;
  const manage = (page: ReactNode) => needs("settings.manage", page);
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/setup" element={<SetupPage />} />
      <Route path="/forgot-password" element={<ForgotPage />} />
      <Route path="/reset-password" element={<NewPasswordPage />} />
      <Route path="/welcome" element={<NewPasswordPage />} />
      <Route element={<SignedIn />}>
        <Route index element={<HomePage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="/setup/start" element={<WizardStart />} />
        <Route path="/setup/:step" element={<WizardPage />} />
        <Route path="/users" element={<UsersPage />} />
        <Route path="/users/import" element={needs("users.manage", <ImportPage />)} />
        <Route path="/users/year-change" element={needs("users.manage", <YearChangePage />)} />
        <Route path="/users/:id" element={<UserPage />} />
        <Route path="/plans" element={<PlansPage />} />
        <Route path="/plans/new" element={needs("plans.manage", <NewPlanPage />)} />
        <Route path="/plans/calendar" element={<CalendarPage />} />
        <Route path="/plans/:id" element={<PlanPage />} />
        <Route path="/sessions" element={<LivePage />} />
        <Route path="/sessions/history" element={<HistoryPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/devices" element={<DevicesPage />} />
        <Route path="/devices/new" element={needs("devices.manage", <NewDevicePage />)} />
        <Route path="/devices/:id" element={<DevicePage />} />
        <Route path="/devices/:id/server-down" element={<ServerDownPage />} />
        <Route path="/guests" element={<Navigate to="/guests/vouchers" replace />} />
        <Route path="/guests/vouchers" element={<VouchersPage />} />
        <Route path="/tools" element={<ToolsPage />} />
        <Route path="/tools/test" element={needs("tools.use", <TestPage />)} />
        <Route path="/help/limits" element={<LimitsPage />} />
        <Route
          path="/settings"
          element={
            <Needs permission="audit.view">
              <SettingsPage />
            </Needs>
          }
        />
        <Route path="/settings/organization" element={manage(<OrganizationPage />)} />
        <Route path="/settings/connections" element={manage(<ConnectionsPage />)} />
        <Route path="/settings/server" element={manage(<ServerPage />)} />
        <Route path="/settings/vouchers" element={manage(<VoucherSettingsPage />)} />
        <Route path="/settings/security" element={manage(<SecurityPage />)} />
        <Route path="/settings/sms" element={manage(<SmsPage />)} />
        <Route path="/settings/messages" element={needs("messages.manage", <MessagesPage />)} />
        <Route path="/settings/email" element={manage(<EmailPage />)} />
        <Route
          path="/settings/web-certificate"
          element={
            <Needs permission="certificates.manage">
              <CertificatePage />
            </Needs>
          }
        />
        <Route
          path="/settings/admins"
          element={
            <Needs permission="admins.manage">
              <AdminsPage />
            </Needs>
          }
        />
        <Route
          path="/settings/audit-log"
          element={
            <Needs permission="audit.view">
              <AuditPage />
            </Needs>
          }
        />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export function App() {
  const [client] = useState(makeClient);
  useEffect(() => {
    // The session ended somewhere else: asking again who is signed in leads to the sign-in page.
    onSignedOut(() => {
      if (client.getQueryData(["me"])) void client.resetQueries({ queryKey: ["me"] });
    });
  }, [client]);
  return (
    <Catch>
      <QueryClientProvider client={client}>
        <BrowserRouter>
          <Pages />
        </BrowserRouter>
      </QueryClientProvider>
    </Catch>
  );
}
