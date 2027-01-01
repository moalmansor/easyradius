import { CircleHelp, Copy, Eye, EyeOff } from "lucide-react";
import { Popover } from "radix-ui";
import { type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ApiError } from "../lib/api";
import { strength } from "../lib/strength";

/** "What is this?": opens with a click, a tap or the keyboard. Every setting has one (checked by a test). */
export function HelpTip({ id, label }: { id: string; label: string }) {
  const { t } = useTranslation();
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={t("common.whatIsThis", { label })}
        className="-my-2.5 inline-flex size-11 items-center justify-center text-muted hover:text-primary"
      >
        <CircleHelp aria-hidden className="size-5" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          collisionPadding={12}
          className="z-50 max-w-80 rounded-card border border-control bg-surface p-4 text-text shadow-lg"
        >
          <p className="font-semibold">{label}</p>
          <p className="mt-1">{t(`settings.${id}`, { ns: "help" })}</p>
          <Popover.Arrow className="fill-control" />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

interface FieldProps {
  label: string;
  help: string;
  error?: string;
  hint?: ReactNode;
  children: (attributes: { id: string; "aria-invalid"?: true; "aria-describedby"?: string }) => ReactNode;
}

export function Field({ label, help, error, hint, children }: FieldProps) {
  const id = useId();
  const described = [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(" ");
  return (
    <div>
      <div className="flex items-center">
        <label htmlFor={id} className="font-semibold">
          {label}
        </label>
        <HelpTip id={help} label={label} />
      </div>
      {children({ id, "aria-invalid": error ? true : undefined, "aria-describedby": described || undefined })}
      {error && (
        <p id={`${id}-error`} className="mt-1 text-danger">
          {error}
        </p>
      )}
      {hint && (
        <div id={`${id}-hint`} className="mt-1 text-sm text-muted">
          {hint}
        </div>
      )}
    </div>
  );
}

const BOX =
  "min-h-11 w-full rounded-control border border-control bg-surface px-3 py-2 text-text aria-invalid:border-2 aria-invalid:border-danger";

type Common = Pick<FieldProps, "label" | "help" | "hint"> & { name: string; error?: unknown };
type InputProps = Common & Omit<InputHTMLAttributes<HTMLInputElement>, "id">;

function messageFor(error: unknown, name: string) {
  return (error as ApiError | null)?.field?.(name);
}

/** `technical` values (addresses, names of servers, codes) are always written from left to right. */
export function TextField({
  label,
  help,
  hint,
  error,
  name,
  technical,
  ...rest
}: InputProps & { technical?: boolean }) {
  return (
    <Field label={label} help={help} hint={hint} error={messageFor(error, name)}>
      {(a) => (
        <input
          name={name}
          dir={technical ? "ltr" : "auto"}
          {...rest}
          {...a}
          className={`${BOX} ${technical ? "text-start font-mono rtl:text-end" : ""}`}
        />
      )}
    </Field>
  );
}

export function PasswordField({
  label,
  help,
  hint,
  error,
  name,
  meter,
  value,
  ...rest
}: InputProps & { meter?: boolean }) {
  const { t } = useTranslation();
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  const level = strength(String(value ?? ""));
  return (
    <Field
      label={label}
      help={help}
      error={messageFor(error, name)}
      hint={
        meter && value ? (
          <span className="flex items-center gap-3" aria-live="polite">
            <span aria-hidden className="flex w-32 gap-1">
              {[1, 2, 3, 4].map((step) => (
                <span
                  key={step}
                  className={`h-2 flex-1 rounded-full ${step <= level ? (level < 2 ? "bg-danger" : level < 3 ? "bg-warning" : "bg-success") : "bg-border"}`}
                />
              ))}
            </span>
            {t(`password.level${level}`)}
          </span>
        ) : (
          hint
        )
      }
    >
      {(a) => (
        <div className="relative">
          <input
            name={name}
            dir="ltr"
            value={value}
            {...rest}
            {...a}
            type={shown ? "text" : "password"}
            className={`${BOX} pe-14 rtl:text-end`}
          />
          <button
            type="button"
            onClick={() => setShown(!shown)}
            aria-label={t(shown ? "password.hide" : "password.show")}
            className="absolute end-0 top-0 inline-flex size-11 items-center justify-center text-muted hover:text-primary"
          >
            <Icon aria-hidden className="size-5" />
          </button>
        </div>
      )}
    </Field>
  );
}

export function SelectField({
  label,
  help,
  hint,
  error,
  name,
  children,
  ...rest
}: Common & Omit<SelectHTMLAttributes<HTMLSelectElement>, "id">) {
  return (
    <Field label={label} help={help} hint={hint} error={messageFor(error, name)}>
      {(a) => (
        <select name={name} {...rest} {...a} className={`${BOX} cursor-pointer`}>
          {children}
        </select>
      )}
    </Field>
  );
}

export function CheckField({
  label,
  help,
  hint,
  error,
  name,
  checked,
  onChange,
}: Common & { checked: boolean; onChange: (value: boolean) => void }) {
  const id = useId();
  const message = messageFor(error, name);
  return (
    <div>
      <div className="flex items-center">
        <label htmlFor={id} className="flex min-h-11 cursor-pointer items-center gap-3 font-semibold">
          <input
            id={id}
            type="checkbox"
            name={name}
            checked={checked}
            onChange={(e) => onChange(e.target.checked)}
            aria-invalid={message ? true : undefined}
            aria-describedby={message ? `${id}-error` : undefined}
            className="size-5 cursor-pointer accent-primary"
          />
          {label}
        </label>
        <HelpTip id={help} label={label} />
      </div>
      {message && (
        <p id={`${id}-error`} className="text-danger">
          {message}
        </p>
      )}
      {hint && <p className="text-sm text-muted">{hint}</p>}
    </div>
  );
}

export function CopyField({ label, value }: { label: string; value: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const id = useId();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      // Older browsers: the value is selected, so the person can copy it by hand.
      (document.getElementById(id) as HTMLInputElement | null)?.select();
      return;
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <div>
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      <div className="mt-1 flex gap-2">
        <input
          id={id}
          readOnly
          dir="ltr"
          value={value}
          onFocus={(e) => e.target.select()}
          className={`${BOX} font-mono`}
        />
        <button
          type="button"
          onClick={copy}
          className="inline-flex min-h-11 shrink-0 items-center gap-2 rounded-control border border-control px-4"
        >
          <Copy aria-hidden className="size-4.5" />
          <span aria-live="polite">{copied ? t("common.copied") : t("common.copy")}</span>
        </button>
      </div>
    </div>
  );
}
