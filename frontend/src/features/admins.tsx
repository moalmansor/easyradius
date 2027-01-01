import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useMe } from "../app/me";
import { Button, Card, ErrorBox, Loading, Ltr, Notice, State } from "../components/basics";
import { CopyField, SelectField, TextField } from "../components/fields";
import { Form, SettingsHeader } from "../components/form";
import { Modal, useChange, useHelpers } from "../components/overlays";
import { type Admin, type AdminLink, api, type Role } from "../lib/api";
import { useFormat } from "../lib/format";
import { LANGUAGES } from "../lib/i18n";

const ROLES: Role[] = ["super_admin", "admin", "helpdesk", "read_only"];

export function AdminsPage() {
  const { t } = useTranslation();
  const me = useMe();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Admin | null>(null);
  const [link, setLink] = useState<AdminLink | null>(null);
  const list = useQuery({ queryKey: ["admins"], queryFn: () => api<Admin[]>("GET", "/admins") });
  return (
    <>
      <SettingsHeader page="admins" />
      {list.isPending && <Loading />}
      {list.isError && <ErrorBox error={list.error} again={() => list.refetch()} />}
      {list.data && (
        <>
          <Button look="primary" onClick={() => setAdding(true)} className="mb-4">
            {t("admins.add")}
          </Button>
          <ul className="space-y-3">
            {list.data.map((admin) => (
              <li key={admin.id}>
                <AdminRow
                  admin={admin}
                  self={admin.id === me.id}
                  onEdit={() => setEditing(admin)}
                  onLink={setLink}
                />
              </li>
            ))}
          </ul>
          {list.data.length === 1 && <p className="mt-4 text-muted">{t("admins.onlyYou")}</p>}
        </>
      )}
      <Modal
        open={adding}
        title={t("admins.add")}
        text={t("admins.addText")}
        onClose={() => setAdding(false)}
      >
        <AdminForm
          done={(result) => {
            setAdding(false);
            setLink(result as AdminLink);
          }}
        />
      </Modal>
      <Modal open={editing !== null} title={t("admins.edit")} onClose={() => setEditing(null)}>
        {editing && <AdminForm admin={editing} done={() => setEditing(null)} />}
      </Modal>
      <Modal open={link !== null} title={t("admins.linkTitle")} onClose={() => setLink(null)}>
        {link && (
          <div className="space-y-5">
            <Notice state={link.sent ? "ok" : "info"}>
              <p>{t(link.sent ? "admins.linkSent" : "admins.linkNotSent", { name: link.admin.name })}</p>
            </Notice>
            <CopyField label={t("admins.link")} value={link.link} />
            <p className="text-sm text-muted">{t("admins.linkText")}</p>
            <Button look="primary" onClick={() => setLink(null)}>
              {t("common.done")}
            </Button>
          </div>
        )}
      </Modal>
    </>
  );
}

function AdminRow({
  admin,
  self,
  onEdit,
  onLink,
}: {
  admin: Admin;
  self: boolean;
  onEdit: () => void;
  onLink: (link: AdminLink) => void;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  const { confirm } = useHelpers();
  const refresh = ["admins"];
  const path = `/admins/${admin.id}`;
  const link = useChange({ run: () => api<AdminLink>("POST", `${path}/link`, {}), refresh, after: onLink });
  const able = useChange({
    run: (disabled: boolean) => api("PATCH", path, { disabled }),
    done: t("common.saved"),
    refresh,
  });
  const remove = useChange({ run: () => api("DELETE", path), done: t("admins.deleted"), refresh });
  const reset = useChange({
    run: () => api("DELETE", `${path}/two-factor`),
    done: t("common.saved"),
    refresh,
  });
  const ask = async (kind: string, action: () => void) => {
    const words = { name: `\u2068${admin.name}\u2069` };
    const question = {
      title: t(`admins.${kind}.title`, words),
      text: t(`admins.${kind}.text`, words),
      button: t(`admins.${kind}.button`),
      danger: kind !== "resetTwoFactor",
    };
    if (await confirm(question)) action();
  };
  const state = admin.disabled ? "problem" : admin.waiting ? "warning" : "ok";
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 className="text-xl leading-7 font-semibold">
            <bdi>{admin.name}</bdi>{" "}
            {self && <span className="text-base text-muted">({t("admins.you")})</span>}
          </h2>
          <p className="break-all">
            <Ltr mono>{admin.email}</Ltr>
          </p>
          <p className="text-muted">{t(`role.${admin.role}.name`)}</p>
        </div>
        <div className="space-y-1">
          <p>
            <State state={state}>
              {t(
                admin.disabled
                  ? "admins.stateDisabled"
                  : admin.waiting
                    ? "admins.stateWaiting"
                    : "admins.stateActive",
              )}
            </State>
          </p>
          <p>
            <State state={admin.two_factor ? "ok" : "unknown"}>
              {t(admin.two_factor ? "admins.twoFactorOn" : "admins.twoFactorOff")}
            </State>
          </p>
          <p className="text-sm text-muted">
            {admin.last_login_at
              ? t("admins.lastLogin", { when: format.ago(admin.last_login_at) })
              : t("admins.neverLoggedIn")}
          </p>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={onEdit}>{t("common.edit")}</Button>
        {!self && (
          <>
            {!admin.disabled && (
              <Button busy={link.isPending} onClick={() => link.mutate(undefined)}>
                {t(admin.waiting ? "admins.newInvite" : "admins.newPassword")}
              </Button>
            )}
            {admin.two_factor && (
              <Button
                busy={reset.isPending}
                onClick={() => ask("resetTwoFactor", () => reset.mutate(undefined))}
              >
                {t("admins.resetTwoFactor.button")}
              </Button>
            )}
            {admin.disabled ? (
              <Button busy={able.isPending} onClick={() => able.mutate(false)}>
                {t("admins.enable")}
              </Button>
            ) : (
              <Button busy={able.isPending} onClick={() => ask("disable", () => able.mutate(true))}>
                {t("admins.disable.button")}
              </Button>
            )}
            <Button busy={remove.isPending} onClick={() => ask("delete", () => remove.mutate(undefined))}>
              {t("admins.delete.button")}
            </Button>
          </>
        )}
      </div>
      <div className="mt-3 empty:hidden">
        <ErrorBox error={link.error ?? able.error ?? remove.error ?? reset.error} />
      </div>
    </Card>
  );
}

function AdminForm({ admin, done }: { admin?: Admin; done: (result: AdminLink | Admin) => void }) {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState({
    name: admin?.name ?? "",
    email: admin?.email ?? "",
    role: admin?.role ?? "helpdesk",
    language: i18n.language,
  });
  const save = useChange<undefined, AdminLink | Admin>({
    run: () => {
      const { language, ...rest } = { ...data, email: data.email.trim() };
      return admin
        ? api<Admin>("PATCH", `/admins/${admin.id}`, rest)
        : api<AdminLink>("POST", "/admins", { ...rest, language });
    },
    done: admin && t("common.saved"),
    refresh: ["admins", "me"],
    after: done,
  });
  const field = (name: keyof typeof data) => ({
    name,
    value: data[name],
    error: save.error,
    onChange: (e: { target: { value: string } }) => setData({ ...data, [name]: e.target.value }),
  });
  return (
    <Form
      onSubmit={() => save.mutate(undefined)}
      button={t(admin ? "common.save" : "admins.create")}
      busy={save.isPending}
      error={save.error}
      fields={Object.keys(data)}
    >
      <TextField required label={t("field.name")} help="admin_name" {...field("name")} />
      <TextField
        technical
        required
        type="email"
        label={t("field.email")}
        help="admin_email"
        {...field("email")}
      />
      <SelectField
        label={t("field.role")}
        help="admin_role"
        hint={t(`role.${data.role}.text`)}
        {...field("role")}
      >
        {ROLES.map((role) => (
          <option key={role} value={role}>
            {t(`role.${role}.name`)}
          </option>
        ))}
      </SelectField>
      {!admin && (
        <SelectField label={t("field.language")} help="admin_language" {...field("language")}>
          {Object.entries(LANGUAGES).map(([code, name]) => (
            <option key={code} value={code} lang={code}>
              {name}
            </option>
          ))}
        </SelectField>
      )}
    </Form>
  );
}
