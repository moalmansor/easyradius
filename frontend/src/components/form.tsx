import { ChevronRight } from "lucide-react";
import { type FormEvent, type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { ApiError } from "../lib/api";
import { Button, ErrorBox } from "./basics";
import { useTitle } from "./shell";

/** Shows the error box only when the message is not already shown at a field of this form. */
export function FormError({ error, fields }: { error: unknown; fields: string[] }) {
  if (
    error instanceof ApiError &&
    error.fields.length > 0 &&
    error.fields.every((f) => fields.includes(f.field))
  )
    return null;
  return <ErrorBox error={error} />;
}

export function Form({
  onSubmit,
  button,
  busy,
  error,
  fields,
  children,
  extra,
  danger,
}: {
  /** The button deletes something. */
  danger?: boolean;
  onSubmit: () => void;
  button: string;
  busy: boolean;
  error: unknown;
  fields: string[];
  children: ReactNode;
  extra?: ReactNode;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    event.stopPropagation();
    if (!busy) onSubmit();
  };
  return (
    <form onSubmit={submit} className="max-w-160 space-y-5">
      {children}
      <FormError error={error} fields={fields} />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" look={danger ? "danger" : "primary"} busy={busy}>
          {button}
        </Button>
        {extra}
      </div>
    </form>
  );
}

/** Closed for most people. Says so when something inside differs from the usual value. */
export function Advanced({
  open,
  onToggle,
  changed,
  children,
  title,
  changedText,
}: {
  /** Another name than “Advanced options”. */
  title?: string;
  changedText?: string;
  open: boolean;
  onToggle: () => void;
  changed?: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <div className="rounded-card border border-dashed border-control">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={onToggle}
        className="flex min-h-11 w-full items-center gap-2 px-4 py-2 text-start"
      >
        <ChevronRight aria-hidden className={`size-5 shrink-0 ${open ? "rotate-90" : "rtl:-scale-x-100"}`} />
        <span>
          {title ?? t("common.advanced")}
          {!open && changed && (
            <span className="block text-sm text-warning">{changedText ?? t("common.advancedChanged")}</span>
          )}
        </span>
      </button>
      <div id={id} hidden={!open} className="space-y-5 p-4 pt-2">
        {children}
      </div>
    </div>
  );
}

/** Title, way back, and one sentence, for every page below Settings. */
export function SettingsHeader({ page }: { page: string }) {
  const { t } = useTranslation();
  const title = t(`settings.${page}.title`);
  useTitle(title);
  return (
    <header className="mb-6">
      <nav aria-label={t("common.path")} className="flex items-center gap-1 text-sm">
        <Link
          to="/settings"
          className="inline-flex min-h-11 items-center text-primary underline underline-offset-4"
        >
          {t("menu.settings")}
        </Link>
        <ChevronRight aria-hidden className="size-4 rtl:-scale-x-100" />
        <span aria-current="page">{title}</span>
      </nav>
      <h1 id="page-title" tabIndex={-1} className="text-[1.75rem] leading-9 font-semibold">
        {title}
      </h1>
      <p className="mt-1 text-muted">{t(`settings.${page}.text`)}</p>
    </header>
  );
}
