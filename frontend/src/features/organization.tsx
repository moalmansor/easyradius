import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Card, ErrorBox, Notice } from "../components/basics";
import { FileField, SelectField, TextField } from "../components/fields";
import { Form, SettingsHeader } from "../components/form";
import { Loaded, useGet } from "../components/lists";
import { useChange } from "../components/overlays";
import { api, type Organization } from "../lib/api";
import { makeFormat } from "../lib/format";
import { LANGUAGES } from "../lib/i18n";

export function OrganizationPage() {
  const data = useGet<Info>(["organization"], "/settings/organization");
  return (
    <>
      <SettingsHeader page="organization" />
      <Loaded query={data}>
        {(start) => (
          <Card>
            <OrganizationForm start={start} />
          </Card>
        )}
      </Loaded>
    </>
  );
}

interface Info extends Organization {
  has_logo: boolean;
}

/** PNG, JPEG or WebP. The server draws it again, so nothing hidden in the file stays. */
function Logo({ there }: { there: boolean }) {
  const { t } = useTranslation();
  const [version, setVersion] = useState(0);
  const change = useChange({
    run: (file: File | null) =>
      file
        ? api("PUT", "/settings/organization/logo", new Blob([file]))
        : api("DELETE", "/settings/organization/logo"),
    done: t("common.saved"),
    refresh: ["organization"],
    after: () => setVersion((n) => n + 1),
  });
  return (
    <div className="space-y-3">
      <FileField
        label={t("organization.logo")}
        help="logo"
        hint={t("organization.logoHint")}
        accept="image/png,image/jpeg,image/webp"
        busy={change.isPending}
        onFile={(file) => change.mutate(file)}
      />
      {there && (
        <div className="flex items-center gap-4">
          <img
            src={`/api/v1/settings/organization/logo?${version}`}
            alt={t("organization.logoNow")}
            className="max-h-16 max-w-40 rounded-control bg-white p-1"
          />
          <Button onClick={() => change.mutate(null)}>{t("organization.logoRemove")}</Button>
        </div>
      )}
      <ErrorBox error={change.error} />
    </div>
  );
}

/** Also a step of the setup, with another button. */
export function OrganizationForm({
  start: { has_logo, ...start },
  button,
  done,
}: {
  start: Info;
  button?: string;
  done?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState(start);
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zones = [...new Set([data.time_zone, here, "UTC", ...Intl.supportedValuesOf("timeZone")])];
  const save = useChange({
    run: () => api<Organization>("PATCH", "/settings/organization", data),
    done: button ? undefined : t("common.saved"),
    refresh: ["organization", "me"],
    after: done,
  });
  const field = <K extends keyof Organization>(name: K) => ({
    name,
    value: data[name],
    error: save.error,
    onChange: (e: { target: { value: string } }) =>
      setData({ ...data, [name]: e.target.value as Organization[K] }),
  });
  const example = makeFormat(i18n.language, data.digits, data.time_zone).dateTime(new Date().toISOString());
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={button ?? t("common.save")}
      busy={save.isPending}
      error={save.error}
      fields={Object.keys(data)}
    >
      <TextField required label={t("field.organizationName")} help="organization_name" {...field("name")} />
      <SelectField label={t("field.timeZone")} help="time_zone" {...field("time_zone")}>
        {zones.map((zone) => (
          <option key={zone} value={zone}>
            {zone.replaceAll("_", " ")}
          </option>
        ))}
      </SelectField>
      {here !== data.time_zone && (
        <Notice>
          <p>
            {t("organization.otherZone")}{" "}
            <button
              type="button"
              className="min-h-11 text-primary underline"
              onClick={() => setData({ ...data, time_zone: here })}
            >
              {t("organization.useZone", { zone: `\u2066${here.replaceAll("_", " ")}\u2069` })}
            </button>
          </p>
        </Notice>
      )}
      <SelectField label={t("field.defaultLanguage")} help="default_language" {...field("default_language")}>
        {Object.entries(LANGUAGES).map(([code, name]) => (
          <option key={code} value={code} lang={code}>
            {name}
          </option>
        ))}
      </SelectField>
      <SelectField label={t("field.digits")} help="digits" {...field("digits")}>
        <option value="western">{t("organization.western")}</option>
        <option value="arabic">{t("organization.arabic")}</option>
      </SelectField>
      <p className="text-muted">{t("organization.example", { example })}</p>
      <Logo there={has_logo} />
    </Form>
  );
}
