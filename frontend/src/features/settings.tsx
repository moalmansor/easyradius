import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";
import { useMe } from "../app/me";
import { Button, ErrorBox, PageHeader } from "../components/basics";
import { useChange } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api } from "../lib/api";

const PAGES = [
  ["connections", "settings.manage"],
  ["organization", "settings.manage"],
  ["server", "settings.manage"],
  ["vouchers", "settings.manage"],
  ["admins", "admins.manage"],
  ["security", "settings.manage"],
  ["web-certificate", "certificates.manage"],
  ["email", "settings.manage"],
  ["sms", "settings.manage"],
  ["messages", "messages.manage"],
  ["audit-log", "audit.view"],
] as const;

export function SettingsPage() {
  const { t } = useTranslation();
  const { permissions } = useMe();
  const navigate = useNavigate();
  const again = useChange({
    run: () => api("POST", "/setup/restart"),
    refresh: ["wizard"],
    after: () => navigate("/setup/organization"),
  });
  useTitle(t("menu.settings"));
  return (
    <>
      <PageHeader title={t("menu.settings")} text={t("settings.text")} />
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {PAGES.filter(([, permission]) => permissions.includes(permission)).map(([page]) => (
          <li key={page}>
            <Link
              to={`/settings/${page}`}
              className="block h-full rounded-card border bg-surface p-5 hover:border-primary"
            >
              <h2 className="text-xl leading-7 font-semibold">{t(`settings.${page}.title`)}</h2>
              <p className="mt-2 text-muted">{t(`settings.${page}.text`)}</p>
            </Link>
          </li>
        ))}
      </ul>
      {permissions.includes("settings.manage") && (
        <p className="mt-6">
          <Button busy={again.isPending} onClick={() => again.mutate(undefined)}>
            {t("wizard.again")}
          </Button>
          <span className="mt-1 block text-sm text-muted">{t("wizard.againText")}</span>
        </p>
      )}
      <div className="mt-4 empty:hidden">
        <ErrorBox error={again.error} />
      </div>
    </>
  );
}
