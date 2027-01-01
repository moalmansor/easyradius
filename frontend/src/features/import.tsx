import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Button, Card, ErrorBox, LINKS, Ltr, Notice, PageHeader, State } from "../components/basics";
import { CheckField, FileField } from "../components/fields";
import { Table } from "../components/lists";
import { useChange } from "../components/overlays";
import { useTitle } from "../components/shell";
import { api, type Changed } from "../lib/api";
import { useMany } from "../lib/format";
import { nameOf, undo, usePlans } from "./users";

interface Problem {
  row: number;
  name: string;
  code: string;
  suggestion: string | null;
}
interface Preview {
  id: string;
  ready: number;
  new: number;
  changed: number;
  wrong: number;
  problems: Problem[];
  ignored: string[];
  sample: Record<string, string>[];
}
interface Imported {
  id: string;
  new: number;
  changed: number;
  passwords: { username: string; full_name: string | null; password: string }[];
}
interface Year {
  id: string;
  moves: number;
  leaves: number;
  wrong: number;
  problems: Problem[];
  leaving: { username: string; full_name: string | null; plan: string | null }[];
  plans: string[];
}
const REFRESH = ["users", "user", "plans", "dashboard", "checklist"];
const KINDS = ".xlsx,.csv";

/** Saves a text as a file, without sending it anywhere. The first sign tells Excel that it holds Arabic. */
function saveTable(name: string, rows: string[][]) {
  // A value that starts like a formula must stay a text in Excel.
  const cell = (value: string) =>
    `"${(/^[=+\-@\t\r]/.test(value) ? `'${value}` : value).replaceAll('"', '""')}"`;
  const text = rows.map((row) => row.map(cell).join(",")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([`\uFEFF${text}`], { type: "text/csv" }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function Problems({ problems, wrong }: { problems: Problem[]; wrong: number }) {
  const { t } = useTranslation();
  const many = useMany();
  if (wrong === 0) return null;
  const rows = () => [
    [t("import.row"), t("field.userName"), t("import.problem"), t("import.fix")],
    ...problems.map((p) => [
      String(p.row),
      p.name,
      t(`import.problems.${p.code}.title`),
      p.suggestion ?? t(`import.problems.${p.code}.fix`),
    ]),
  ];
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl leading-7 font-semibold">{many("import.wrong", wrong)}</h2>
        <Button onClick={() => saveTable("problems.csv", rows())}>{t("import.saveProblems")}</Button>
      </div>
      <p className="text-muted">{t("import.wrongText")}</p>
      <Table
        caption={t("import.problem")}
        rows={problems}
        rowKey={(p) => `${p.row} ${p.code}`}
        columns={[
          {
            title: t("import.row"),
            cell: (p) => (
              <>
                {p.row}{" "}
                <span className="block break-all text-sm text-muted">
                  <bdi>{p.name}</bdi>
                </span>
              </>
            ),
          },
          {
            title: t("import.problem"),
            cell: (p) => (
              <>
                <State state="problem">{t(`import.problems.${p.code}.title`)}</State>
                <span className="block text-sm text-muted">{t(`import.problems.${p.code}.fix`)}</span>
                {p.suggestion && (
                  <span className="block text-sm">
                    {t("import.suggestion")} <bdi className="font-semibold">{p.suggestion}</bdi>
                  </span>
                )}
              </>
            ),
          },
        ]}
      />
    </section>
  );
}

function Templates() {
  const { t, i18n } = useTranslation();
  return (
    <div className="flex flex-wrap gap-3">
      {["xlsx", "csv"].map((format) => (
        <a
          key={format}
          download
          href={`/api/v1/users/import/template?format=${format}&language=${i18n.language}`}
          className={LINKS.plain}
        >
          {t(`import.template.${format}`)}
        </a>
      ))}
    </div>
  );
}

export function ImportPage() {
  const { t } = useTranslation();
  const many = useMany();
  const [update, setUpdate] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<Imported | null>(null);
  const title = t("import.title");
  useTitle(title);
  const look = useChange({
    run: ({ chosen, change }: { chosen: File; change: boolean }) =>
      api<Preview>("POST", `/users/import?update=${change}`, new Blob([chosen])),
  });
  const save = useChange({
    run: (id: string) => api<Imported>("POST", `/users/import/${id}/apply`),
    done: (r) => many("import.done", r.new + r.changed),
    undo: (r) => undo(r as unknown as Changed),
    refresh: REFRESH,
    after: (r) => {
      look.reset();
      setFile(null);
      setResult(r);
    },
  });
  const choose = (chosen: File) => {
    setFile(chosen);
    setResult(null);
    save.reset();
    look.mutate({ chosen, change: update });
  };
  const data = look.data;
  const back = { to: "/users", label: t("menu.users") };
  if (result)
    return (
      <>
        <PageHeader back={back} title={title} />
        <div className="space-y-4">
          <Notice state="ok" title={many("import.done", result.new + result.changed)} />
          {result.passwords.length > 0 && (
            <Card title={many("import.passwords", result.passwords.length)}>
              <p className="mb-4">{t("import.passwordsText")}</p>
              <Button
                look="primary"
                onClick={() =>
                  saveTable("passwords.csv", [
                    [t("field.fullName"), t("field.userName"), t("field.password")],
                    ...result.passwords.map((p) => [p.full_name ?? "", p.username, p.password]),
                  ])
                }
              >
                {t("import.savePasswords")}
              </Button>
            </Card>
          )}
          <Link to="/users" className={LINKS.quiet}>
            {t("import.toUsers")}
          </Link>
        </div>
      </>
    );
  return (
    <>
      <PageHeader back={back} title={title} text={t("import.text")} />
      <div className="space-y-4">
        <Card title={t("import.step1")}>
          <p className="mb-4">{t("import.step1Text")}</p>
          <Templates />
        </Card>
        <Card title={t("import.step2")}>
          <div className="max-w-160 space-y-4">
            <FileField
              label={t("import.file")}
              help="import_file"
              accept={KINDS}
              busy={look.isPending}
              onFile={choose}
            />
            <CheckField
              label={t("import.update")}
              help="import_update"
              hint={t("import.updateText")}
              name="update"
              checked={update}
              onChange={(on) => {
                setUpdate(on);
                if (file) look.mutate({ chosen: file, change: on });
              }}
            />
            {look.isPending && <p role="status">{t("import.reading")}</p>}
            <ErrorBox error={look.error} />
          </div>
        </Card>
        {data && (
          <>
            <Card title={t("import.step3")}>
              <div className="space-y-4">
                <Notice>
                  <p>{t("import.nothingYet")}</p>
                </Notice>
                <p className="flex flex-wrap gap-x-6 gap-y-2" role="status">
                  <State state={data.ready ? "ok" : "problem"}>{many("import.ready", data.ready)}</State>
                  {data.wrong > 0 && <State state="problem">{many("import.wrong", data.wrong)}</State>}
                </p>
                {data.ignored.length > 0 && (
                  <Notice state="warning">
                    <p>
                      {t("import.ignored")} <bdi>{data.ignored.join(" · ")}</bdi>
                    </p>
                  </Notice>
                )}
                {data.sample.length > 0 && <Sample rows={data.sample} />}
                <ErrorBox error={save.error} />
                {data.ready > 0 && (
                  <Button look="primary" busy={save.isPending} onClick={() => save.mutate(data.id)}>
                    {many("import.button", data.ready)}
                  </Button>
                )}
              </div>
            </Card>
            <Problems problems={data.problems} wrong={data.wrong} />
          </>
        )}
      </div>
    </>
  );
}

const NAMES: Record<string, string> = {
  username: "field.userName",
  full_name: "field.fullName",
  plan: "field.plan",
  expires_at: "field.endsOn",
  reference_number: "field.referenceNumber",
  email: "field.email",
  phone: "field.phone",
  notes: "field.notes",
};

/** The first lines as they will be saved, so that a wrong column is seen at once. */
function Sample({ rows }: { rows: Record<string, string>[] }) {
  const { t } = useTranslation();
  const keys = Object.keys(NAMES).filter((key) => rows.some((row) => row[key]));
  return (
    <div>
      <h3 className="mb-2 font-semibold">{t("import.sample")}</h3>
      <Table<Record<string, string>>
        caption={t("import.sample")}
        rows={rows}
        rowKey={(row) => row.username ?? JSON.stringify(row)}
        columns={keys.map((key, index) => ({
          title: t(NAMES[key] as string),
          wide: index > 1,
          cell: (row) => <bdi className="break-all">{row[key] || "–"}</bdi>,
        }))}
      />
    </div>
  );
}

/** Once a year: classes move up, some leave, and the numbers of the students stay. */
export function YearChangePage() {
  const { t } = useTranslation();
  const many = useMany();
  const [data, setData] = useState<Year | null>(null); // stays while another choice is being read
  const [leave, setLeave] = useState(false);
  const title = t("year.title");
  useTitle(title);
  const look = useChange({
    run: ({ file, plans }: { file: File; plans?: string[] }) =>
      api<Year>(
        "POST",
        `/users/year-change${plans ? `?${plans.map((id) => `plans=${id}`).join("&")}` : ""}`,
        new Blob([file]),
      ),
    after: (found) => setData(found),
  });
  const plans = usePlans();
  const [file, setFile] = useState<File | null>(null);
  const save = useChange({
    run: (id: string) => api<Imported>("POST", `/users/year-change/${id}/apply`, { disable_missing: leave }),
    done: (r) => many("users.changed", r.changed),
    undo: (r) => undo(r as unknown as Changed),
    refresh: REFRESH,
    after: () => setData(null),
  });
  const count = (data?.moves ?? 0) + (leave ? (data?.leaves ?? 0) : 0);
  return (
    <>
      <PageHeader back={{ to: "/users", label: t("menu.users") }} title={title} text={t("year.text")} />
      <div className="space-y-4">
        <Card title={t("year.step1")}>
          <p>{t("year.step1Text")}</p>
          <ul className="mt-3 list-disc space-y-1 ps-6">
            {["number", "plan", "ends"].map((column) => (
              <li key={column}>{t(`year.columns.${column}`)}</li>
            ))}
          </ul>
        </Card>
        <Card title={t("import.step2")}>
          <div className="max-w-160 space-y-4">
            <FileField
              label={t("import.file")}
              help="year_file"
              accept={KINDS}
              busy={look.isPending}
              onFile={(chosen) => {
                save.reset();
                setLeave(false);
                setFile(chosen);
                look.mutate({ file: chosen });
              }}
            />
            {look.isPending && <p role="status">{t("import.reading")}</p>}
            <ErrorBox error={look.error} />
          </div>
        </Card>
        {data && (
          <>
            <Card title={t("import.step3")}>
              <div className="space-y-4">
                <Notice>
                  <p>{t("import.nothingYet")}</p>
                </Notice>
                <State state={data.moves ? "ok" : "problem"}>{many("year.moves", data.moves)}</State>
                <CheckField
                  label={t("year.leave")}
                  help="year_leave"
                  name="disable_missing"
                  checked={leave}
                  onChange={setLeave}
                />
                {leave && (
                  <fieldset className="ms-8 space-y-2">
                    <legend className="mb-2">{t("year.whichPlans")}</legend>
                    {plans.data?.map((plan) => {
                      const on = data.plans.includes(plan.id);
                      return (
                        <label key={plan.id} className="flex min-h-11 cursor-pointer items-center gap-3">
                          <input
                            type="checkbox"
                            className="size-5 cursor-pointer accent-primary"
                            checked={on}
                            // One plan has to stay: without any, nobody could be missing.
                            disabled={look.isPending || (on && data.plans.length === 1)}
                            onChange={() =>
                              file &&
                              look.mutate({
                                file,
                                plans: on
                                  ? data.plans.filter((id) => id !== plan.id)
                                  : [...data.plans, plan.id],
                              })
                            }
                          />
                          <bdi>{plan.name}</bdi>
                        </label>
                      );
                    })}
                  </fieldset>
                )}
                {leave && data.leaves === 0 && <p className="text-muted">{t("year.nobodyLeaves")}</p>}
                {leave && data.leaves > 0 && (
                  <>
                    <State state="warning">{many("year.leaves", data.leaves)}</State>
                    <Table
                      caption={t("year.leaving")}
                      rows={data.leaving}
                      rowKey={(p) => p.username}
                      columns={[
                        { title: t("year.leaving"), cell: (p) => <bdi>{nameOf(p)}</bdi> },
                        { title: t("field.userName"), wide: true, cell: (p) => <Ltr>{p.username}</Ltr> },
                        { title: t("field.plan"), cell: (p) => <bdi>{p.plan ?? t("users.noPlan")}</bdi> },
                      ]}
                    />
                  </>
                )}
                <ErrorBox error={save.error} />
                {count > 0 && (
                  <Button look="primary" busy={save.isPending} onClick={() => save.mutate(data.id)}>
                    {many("year.button", count)}
                  </Button>
                )}
              </div>
            </Card>
            <Problems problems={data.problems} wrong={data.wrong} />
          </>
        )}
      </div>
    </>
  );
}
