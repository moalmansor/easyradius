import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Card, ErrorBox, Loading, Notice } from "../components/basics";
import { SelectField, TextField } from "../components/fields";
import { Form, SettingsHeader } from "../components/form";
import { useChange } from "../components/overlays";
import { api, type Organization } from "../lib/api";
import { makeFormat } from "../lib/format";
import { LANGUAGES } from "../lib/i18n";

export function OrganizationPage() {
  const data = useQuery({
    queryKey: ["organization"],
    queryFn: () => api<Organization>("GET", "/settings/organization"),
  });
  return (
    <>
      <SettingsHeader page="organization" />
      {data.isPending && <Loading />}
      {data.isError && <ErrorBox error={data.error} again={() => data.refetch()} />}
      {data.data && <OrganizationForm start={data.data} />}
    </>
  );
}

function OrganizationForm({ start }: { start: Organization }) {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState(start);
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zones = [...new Set([data.time_zone, here, "UTC", ...Intl.supportedValuesOf("timeZone")])];
  const save = useChange({
    run: () => api<Organization>("PATCH", "/settings/organization", data),
    done: t("common.saved"),
    refresh: ["organization", "me"],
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
    <Card>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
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
        <SelectField
          label={t("field.defaultLanguage")}
          help="default_language"
          {...field("default_language")}
        >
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
      </Form>
    </Card>
  );
}
