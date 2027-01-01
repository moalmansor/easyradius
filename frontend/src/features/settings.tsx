import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useMe } from "../app/me";
import { PageHeader } from "../components/basics";
import { useTitle } from "../components/shell";

const PAGES = [
  ["organization", "settings.manage"],
  ["admins", "admins.manage"],
  ["security", "settings.manage"],
  ["web-certificate", "certificates.manage"],
  ["email", "settings.manage"],
  ["audit-log", "audit.view"],
] as const;

export function SettingsPage() {
  const { t } = useTranslation();
  const { permissions } = useMe();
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
    </>
  );
}
