import { useInfiniteQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Card, ErrorBox, Loading, Ltr } from "../components/basics";
import { SelectField, TextField } from "../components/fields";
import { SettingsHeader } from "../components/form";
import { type AuditEntry, api, type AuditPage as Page } from "../lib/api";
import { useFormat } from "../lib/format";

const GROUPS = [
  "user",
  "plan",
  "device",
  "voucher",
  "session",
  "calendar",
  "report",
  "login",
  "admin",
  "password",
  "two_factor",
  "settings",
  "web_certificate",
];

export function AuditPage() {
  const { t, i18n } = useTranslation();
  const format = useFormat();
  const [typed, setTyped] = useState("");
  const [filter, setFilter] = useState({ q: "", action: "", days: "30" });
  const query = new URLSearchParams(Object.entries(filter).filter(([, value]) => value));
  const list = useInfiniteQuery({
    queryKey: ["audit", filter],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api<Page>("GET", `/audit-log?${query}${pageParam ? `&cursor=${pageParam}` : ""}`),
    getNextPageParam: (last) => last.next_cursor,
  });
  const rows = list.data?.pages.flatMap((page) => page.items) ?? [];
  const search = (event: FormEvent) => {
    event.preventDefault();
    setFilter({ ...filter, q: typed.trim() });
  };
  const filtered = filter.q || filter.action || filter.days;

  const words = (entry: AuditEntry) => {
    const key = `audit.action.${entry.action}`;
    return i18n.exists(key) ? t(key) : entry.action;
  };
  const about = (entry: AuditEntry) => {
    const place = `audit.place.${entry.object_id}`;
    return entry.object_label ?? (i18n.exists(place) ? t(place) : null);
  };
  const value = (found: unknown) => {
    if (found === null || found === undefined || found === "") return t("audit.empty");
    if (typeof found === "boolean") return t(found ? "common.yes" : "common.no");
    const key = `audit.value.${found}`;
    return i18n.exists(key) ? t(key) : String(found);
  };
  return (
    <>
      <SettingsHeader page="audit-log" />
      <Card className="mb-4">
        <form onSubmit={search} className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <TextField
            type="search"
            label={t("field.search")}
            help="audit_search"
            name="q"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
          <SelectField
            label={t("field.action")}
            help="audit_action"
            name="action"
            value={filter.action}
            onChange={(e) => setFilter({ ...filter, action: e.target.value })}
          >
            <option value="">{t("audit.all")}</option>
            {GROUPS.map((group) => (
              <option key={group} value={group}>
                {t(`audit.group.${group}`)}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={t("field.period")}
            help="audit_period"
            name="days"
            value={filter.days}
            onChange={(e) => setFilter({ ...filter, days: e.target.value })}
          >
            {["1", "7", "30", "365", ""].map((days) => (
              <option key={days} value={days}>
                {t(`audit.days.${days || "all"}`)}
              </option>
            ))}
          </SelectField>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" look="primary">
              {t("common.search")}
            </Button>
            <a
              href={`/api/v1/audit-log?${query}&format=csv`}
              download
              className="inline-flex min-h-11 items-center rounded-control border border-control px-5"
            >
              {t("audit.download")}
            </a>
          </div>
        </form>
      </Card>
      {list.isPending && <Loading />}
      {list.isError && <ErrorBox error={list.error} again={() => list.refetch()} />}
      {list.data && rows.length === 0 && (
        <Card title={t(filtered ? "audit.nothingFound" : "audit.nothingYet")}>
          <p>{t(filtered ? "audit.nothingFoundText" : "audit.nothingYetText")}</p>
        </Card>
      )}
      <ul className="space-y-3">
        {rows.map((entry) => (
          <li key={entry.id} className="rounded-card border bg-surface p-4">
            <p className="font-semibold">
              {words(entry)}
              {about(entry) && (
                <>
                  : <bdi>{about(entry)}</bdi>
                </>
              )}
            </p>
            <p className="text-sm text-muted">
              <bdi>{entry.actor_type === "cli" ? t("audit.server") : entry.actor}</bdi> ·{" "}
              {format.dateTime(entry.at)}
              {entry.ip && (
                <>
                  {" "}
                  · <Ltr>{entry.ip}</Ltr>
                </>
              )}
            </p>
            {entry.changes && Object.keys(entry.changes).length > 0 && (
              <details className="mt-2">
                <summary className="inline-flex min-h-11 cursor-pointer items-center text-primary underline">
                  {t("common.details")}
                </summary>
                <dl className="space-y-1">
                  {Object.entries(entry.changes).map(([name, change]) => (
                    <div key={name} className="flex flex-wrap gap-x-2">
                      <dt className="font-semibold">{t(`audit.field.${name}`, { defaultValue: name })}:</dt>
                      <dd>
                        {change !== null && typeof change === "object" && "to" in change ? (
                          <>
                            <bdi>{value(change.from)}</bdi> {t("audit.became")} <bdi>{value(change.to)}</bdi>
                          </>
                        ) : (
                          <bdi>{value(change)}</bdi>
                        )}
                      </dd>
                    </div>
                  ))}
                </dl>
              </details>
            )}
          </li>
        ))}
      </ul>
      {list.hasNextPage && (
        <Button className="mt-4" busy={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
          {t("common.more")}
        </Button>
      )}
    </>
  );
}
