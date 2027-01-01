import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAdvanced } from "../app/advanced";
import { useMe } from "../app/me";
import { Card, ErrorBox, Loading, Notice } from "../components/basics";
import { CheckField, TextField } from "../components/fields";
import { Advanced, Form, SettingsHeader } from "../components/form";
import { useChange } from "../components/overlays";
import { api, type Security } from "../lib/api";

export function SecurityPage() {
  const data = useQuery({
    queryKey: ["security"],
    queryFn: () => api<Security>("GET", "/settings/security"),
  });
  return (
    <>
      <SettingsHeader page="security" />
      {data.isPending && <Loading />}
      {data.isError && <ErrorBox error={data.error} again={() => data.refetch()} />}
      {data.data && <SecurityForm start={data.data} />}
    </>
  );
}

function SecurityForm({ start }: { start: Security }) {
  const { t } = useTranslation();
  const me = useMe();
  const [open, toggle] = useAdvanced();
  const [data, setData] = useState({
    two: start.require_two_factor,
    idle: String(start.idle_minutes),
    total: String(start.total_hours),
  });
  const save = useChange({
    run: () =>
      api<Security>("PATCH", "/settings/security", {
        require_two_factor: data.two,
        idle_minutes: Number(data.idle),
        total_hours: Number(data.total),
      }),
    done: t("common.saved"),
    refresh: ["security", "me"],
  });
  const hidden = save.error && !open; // never hide a field that has an error
  return (
    <Card>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("common.save")}
        busy={save.isPending}
        error={save.error}
        fields={hidden ? ["require_two_factor"] : ["require_two_factor", "idle_minutes", "total_hours"]}
      >
        <CheckField
          label={t("field.requireTwoFactor")}
          help="require_two_factor"
          name="require_two_factor"
          checked={data.two}
          onChange={(two) => setData({ ...data, two })}
          error={save.error}
          hint={t("security.twoFactorHint")}
        />
        {data.two && !me.two_factor && <Notice state="warning" title={t("security.yourselfFirst")} />}
        <Advanced
          open={open}
          onToggle={toggle}
          changed={start.idle_minutes !== 30 || start.total_hours !== 12}
        >
          <TextField
            label={t("field.idleMinutes")}
            help="idle_minutes"
            name="idle_minutes"
            type="number"
            min={5}
            max={480}
            required={open}
            value={data.idle}
            onChange={(e) => setData({ ...data, idle: e.target.value })}
            error={save.error}
          />
          <TextField
            label={t("field.totalHours")}
            help="total_hours"
            name="total_hours"
            type="number"
            min={1}
            max={72}
            required={open}
            value={data.total}
            onChange={(e) => setData({ ...data, total: e.target.value })}
            error={save.error}
          />
        </Advanced>
      </Form>
    </Card>
  );
}
