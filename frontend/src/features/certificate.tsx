import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAdvanced } from "../app/advanced";
import { useMe } from "../app/me";
import { Card, ErrorBox, Loading, Ltr, Notice, State } from "../components/basics";
import { HelpTip, TextField } from "../components/fields";
import { Advanced, Form, SettingsHeader } from "../components/form";
import { useChange } from "../components/overlays";
import { ApiError, api, type Certificate } from "../lib/api";
import { useFormat } from "../lib/format";

const MODES = ["lets_encrypt", "upload", "self_signed"] as const;

export function CertificatePage() {
  const { t } = useTranslation();
  const format = useFormat();
  const data = useQuery({
    queryKey: ["certificate"],
    queryFn: () => api<Certificate>("GET", "/certificates/web"),
  });
  const now = data.data;
  const left = now?.valid_until ? (new Date(now.valid_until).getTime() - Date.now()) / 86_400_000 : 0;
  return (
    <>
      <SettingsHeader page="web-certificate" />
      {data.isPending && <Loading />}
      {data.isError && <ErrorBox error={data.error} again={() => data.refetch()} />}
      {now && (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <ChangeForm start={now} />
          <Card title={t("certificate.now")}>
            {now.answering && now.valid_until ? (
              <dl className="space-y-3">
                <div>
                  <dt className="font-semibold">{t(`certificate.${now.mode}.title`)}</dt>
                  <dd>
                    <State state={left < 0 ? "problem" : now.mode === "self_signed" ? "warning" : "ok"}>
                      {t(`certificate.${now.mode}.state`)}
                    </State>
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold">{t("certificate.until")}</dt>
                  <dd>{format.date(now.valid_until)}</dd>
                </div>
                <div>
                  <dt className="font-semibold">{t("certificate.names")}</dt>
                  <dd className="break-all">
                    {now.names.map((one) => (
                      <span key={one} className="block">
                        <Ltr mono>{one}</Ltr>
                      </span>
                    ))}
                  </dd>
                </div>
                <div>
                  <dt className="flex items-center font-semibold">
                    {t("certificate.fingerprint")}
                    <HelpTip id="fingerprint" label={t("certificate.fingerprint")} />
                  </dt>
                  <dd className="text-sm break-all">
                    <Ltr mono>{now.fingerprint}</Ltr>
                  </dd>
                </div>
              </dl>
            ) : (
              <Notice state="problem" title={t("certificate.noAnswer")} />
            )}
          </Card>
        </div>
      )}
    </>
  );
}

function FilePick({
  name,
  help,
  onText,
  error,
}: {
  name: "certificate" | "key";
  help: string;
  onText: (text: string) => void;
  error: unknown;
}) {
  const { t } = useTranslation();
  const [file, setFile] = useState("");
  const label = t(`certificate.${name}File`);
  const message = error instanceof ApiError ? error.field(name) : undefined;
  return (
    <div>
      <div className="flex items-center">
        <span id={`${name}-label`} className="font-semibold">
          {label}
        </span>
        <HelpTip id={help} label={label} />
      </div>
      <label className="flex min-h-11 cursor-pointer items-center gap-3 rounded-control border border-dashed border-control px-4 py-2 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-primary">
        <input
          type="file"
          accept=".pem,.crt,.cer,.key"
          aria-labelledby={`${name}-label`}
          className="sr-only"
          onChange={async (e) => {
            const chosen = e.target.files?.[0];
            setFile(chosen?.name ?? "");
            onText(chosen && chosen.size < 100_000 ? await chosen.text() : "");
          }}
        />
        <span className="text-primary underline">{t("common.chooseFile")}</span>
        <bdi className="truncate">{file || t("common.noFile")}</bdi>
      </label>
      {message && <p className="mt-1 text-danger">{message}</p>}
    </div>
  );
}

function ChangeForm({ start }: { start: Certificate }) {
  const { t } = useTranslation();
  const me = useMe();
  const [open, toggle] = useAdvanced();
  const [mode, setMode] = useState<Certificate["mode"]>(
    start.mode === "self_signed" ? "lets_encrypt" : start.mode,
  );
  const [name, setName] = useState(start.name ?? "");
  const [email, setEmail] = useState(start.email ?? me.email);
  const [files, setFiles] = useState({ certificate: "", key: "" });
  const save = useChange({
    run: () =>
      api<Certificate>("POST", "/certificates/web", {
        mode,
        name: name.trim() || null,
        ...(mode === "lets_encrypt" ? { email: email.trim() || null } : {}),
        ...(mode === "upload" ? files : {}),
      }),
    done: t("certificate.done"),
    refresh: ["certificate", "health"],
  });
  return (
    <Card title={t("certificate.change")}>
      <Form
        onSubmit={() => save.mutate(undefined)}
        button={t("certificate.button")}
        busy={save.isPending}
        error={save.error}
        fields={mode === "upload" ? ["certificate", "key", "name"] : open ? ["name", "email"] : ["name"]}
      >
        <fieldset className="space-y-2">
          <legend className="sr-only">{t("certificate.change")}</legend>
          {MODES.map((one) => (
            <label
              key={one}
              className={`flex cursor-pointer gap-3 rounded-control border p-4 ${mode === one ? "border-primary" : ""}`}
            >
              <input
                type="radio"
                name="mode"
                value={one}
                checked={mode === one}
                onChange={() => setMode(one)}
                className="mt-1 size-5 shrink-0 accent-primary"
              />
              <span>
                <span className="font-semibold">{t(`certificate.${one}.title`)}</span>
                <span className="block text-muted">{t(`certificate.${one}.text`)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <TextField
          technical
          label={t("field.webName")}
          help="web_name"
          name="name"
          placeholder="wifi.example.com"
          required={mode === "lets_encrypt"}
          value={name}
          onChange={(e) => setName(e.target.value)}
          error={save.error}
        />
        {mode === "lets_encrypt" && (
          <>
            <Notice title={t("certificate.needs")}>
              <p>{t("certificate.needsText")}</p>
            </Notice>
            <Advanced open={open} onToggle={toggle}>
              <TextField
                technical
                type="email"
                label={t("field.letsEncryptEmail")}
                help="lets_encrypt_email"
                name="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                error={save.error}
              />
            </Advanced>
          </>
        )}
        {mode === "upload" && (
          <>
            <FilePick
              name="certificate"
              help="certificate_file"
              error={save.error}
              onText={(certificate) => setFiles((old) => ({ ...old, certificate }))}
            />
            <FilePick
              name="key"
              help="key_file"
              error={save.error}
              onText={(key) => setFiles((old) => ({ ...old, key }))}
            />
          </>
        )}
        {save.isPending && <p role="status">{t("certificate.working")}</p>}
      </Form>
    </Card>
  );
}
