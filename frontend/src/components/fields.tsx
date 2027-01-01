import { CircleHelp, Copy, Eye, EyeOff } from "lucide-react";
import { Popover } from "radix-ui";
import { type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ApiError } from "../lib/api";
import { UNITS, useDuration } from "../lib/format";
import { LANGUAGES } from "../lib/i18n";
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

/** With `lines`, a value of several lines (commands for a router) is shown as a whole. */
export function CopyField({ label, value, lines }: { label: string; value: string; lines?: boolean }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const id = useId();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      // Older browsers: the value is selected, so the person can copy it by hand.
      (document.getElementById(id) as HTMLInputElement | HTMLTextAreaElement | null)?.select();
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
        {lines && (value.includes("\n") || value.length > 45) ? (
          <textarea
            id={id}
            readOnly
            dir="ltr"
            rows={Math.min(8, value.split("\n").length + Math.floor(value.length / 90))}
            value={value}
            onFocus={(e) => e.target.select()}
            className={`${BOX} font-mono text-sm`}
          />
        ) : (
          <input
            id={id}
            readOnly
            dir="ltr"
            value={value}
            onFocus={(e) => e.target.select()}
            className={`${BOX} font-mono`}
          />
        )}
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

/** One of a few possibilities, each with a sentence that explains it. */
export function ChoiceField<T extends string>({
  label,
  help,
  error,
  name,
  value,
  onChange,
  choices,
  columns,
}: Omit<Common, "hint"> & {
  value: T | null;
  onChange: (value: T) => void;
  choices: { value: T; title: ReactNode; text?: ReactNode; picture?: string }[];
  columns?: boolean;
}) {
  const id = useId();
  const message = messageFor(error, name);
  return (
    <fieldset aria-describedby={message ? `${id}-error` : undefined}>
      <legend className="contents">
        <span className="inline-flex items-center font-semibold">{label}</span>
      </legend>
      <HelpTip id={help} label={label} />
      <div className={columns ? "grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4" : "space-y-3"}>
        {choices.map((choice) => (
          <label
            key={choice.value}
            className={`flex min-h-11 cursor-pointer rounded-control border bg-surface ${columns ? "items-center gap-2 p-2.5 max-sm:text-sm sm:gap-3 sm:p-3" : "items-start gap-3 p-3"} ${value === choice.value ? "border-primary ring-1 ring-primary" : "border-control"}`}
          >
            <input
              type="radio"
              name={name}
              value={choice.value}
              checked={value === choice.value}
              onChange={() => onChange(choice.value)}
              className={`size-5 shrink-0 cursor-pointer accent-primary ${columns ? "" : "mt-0.5"}`}
            />
            {choice.picture && (
              <img
                src={choice.picture}
                alt=""
                className="size-7 shrink-0 rounded-control bg-white p-0.5 sm:size-8"
              />
            )}
            <span className="min-w-0">
              <span className={columns ? "" : "font-semibold"}>{choice.title}</span>
              {choice.text && <span className="block text-sm text-muted">{choice.text}</span>}
            </span>
          </label>
        ))}
      </div>
      {message && (
        <p id={`${id}-error`} className="mt-1 text-danger">
          {message}
        </p>
      )}
    </fieldset>
  );
}

/** Several lines. */
export function NoteField({
  label,
  help,
  hint,
  error,
  name,
  value,
  onChange,
  rows = 3,
}: Common & { value: string; onChange: (value: string) => void; rows?: number }) {
  return (
    <Field label={label} help={help} hint={hint} error={messageFor(error, name)}>
      {(a) => (
        <textarea
          name={name}
          dir="auto"
          rows={rows}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          {...a}
          className={BOX}
        />
      )}
    </Field>
  );
}

/** Mbps on the screen, kbps inside. Empty means unlimited. Arabic digits and commas are understood, too. */
export function readNumber(text: string): number | null {
  const plain = text
    .replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)))
    .replace(/[٫,]/g, ".")
    .trim();
  return /^\d+(\.\d+)?$/.test(plain) ? Number(plain) : null;
}

/** A number that may stay empty, with its unit behind it. */
export function NumberField({
  label,
  help,
  hint,
  error,
  name,
  unit,
  factor = 1,
  value,
  onChange,
  empty,
  required,
}: Common & {
  unit?: string;
  factor?: number;
  value: number | null;
  onChange: (value: number | null) => void;
  /** What an empty field means, for example “Unlimited”. */
  empty?: string;
  required?: boolean;
}) {
  const [text, setText] = useState(value === null ? "" : String(value / factor));
  const shown = readNumber(text);
  // The value changed from outside, for example by choosing a template.
  if ((shown === null ? null : Math.round(shown * factor)) !== value && (value !== null || shown !== null))
    setText(value === null ? "" : String(value / factor));
  return (
    <Field label={label} help={help} hint={hint} error={messageFor(error, name)}>
      {(a) => (
        <div className="flex items-center gap-2">
          <input
            name={name}
            dir="ltr"
            inputMode="decimal"
            placeholder={empty}
            required={required}
            value={text}
            onChange={(e) => {
              const typed = e.target.value.replace(/[^\d٠-٩.,٫]/g, "");
              const number = readNumber(typed.replace(/[.,٫]$/, ""));
              setText(typed);
              onChange(number === null ? null : Math.round(number * factor));
            }}
            {...a}
            className={`${BOX} rtl:text-end`}
          />
          {unit && (
            <bdi dir="auto" className="shrink-0 text-muted">
              {unit}
            </bdi>
          )}
        </div>
      )}
    </Field>
  );
}

/** How long something is valid: a few usual times, or an own one. */
export function DurationField({
  label,
  help,
  hint,
  error,
  name,
  value,
  onChange,
  empty,
  usual,
}: Common & {
  value: number | null;
  onChange: (value: number | null) => void;
  empty: string;
  usual: number[];
}) {
  const { t } = useTranslation();
  const words = useDuration();
  const [own, setOwn] = useState(value !== null && !usual.includes(value));
  const found = UNITS.find(([, size]) => value !== null && value % size === 0) ?? UNITS[0];
  const [unit, setUnit] = useState<number>(found[1]);
  return (
    <>
      <SelectField
        label={label}
        help={help}
        hint={hint}
        error={own ? null : error}
        name={name}
        value={own ? "own" : (value ?? "")}
        onChange={(e) => {
          setOwn(e.target.value === "own");
          if (e.target.value !== "own") onChange(e.target.value ? Number(e.target.value) : null);
        }}
      >
        <option value="">{empty}</option>
        {usual.map((seconds) => (
          <option key={seconds} value={seconds}>
            {words(seconds)}
          </option>
        ))}
        <option value="own">{t("duration.own")}</option>
      </SelectField>
      {own && (
        <div className="grid grid-cols-2 items-end gap-3">
          <NumberField
            label={t("duration.amount")}
            help="duration_amount"
            name={name}
            error={error}
            factor={unit}
            value={value}
            onChange={onChange}
            required
          />
          <SelectField
            label={t("duration.unit")}
            help="duration_unit"
            name={`${name}_unit`}
            value={unit}
            onChange={(e) => {
              const next = Number(e.target.value);
              if (value !== null) onChange((value / unit) * next);
              setUnit(next);
            }}
          >
            {UNITS.map(([key, size]) => (
              <option key={key} value={size}>
                {t(`duration.names.${key}`)}
              </option>
            ))}
          </SelectField>
        </div>
      )}
    </>
  );
}

/** Choose a file by clicking or by dropping it here. */
export function FileField({
  label,
  help,
  hint,
  accept,
  onFile,
  busy,
}: Omit<Common, "name"> & { accept: string; onFile: (file: File) => void; busy?: boolean }) {
  const { t } = useTranslation();
  const [name, setName] = useState("");
  const take = (file: File | undefined) => {
    if (!file || busy) return;
    setName(file.name);
    onFile(file);
  };
  return (
    <Field label={label} help={help} hint={hint}>
      {(a) => (
        // biome-ignore lint/a11y/noStaticElementInteractions: dropping is an extra, the button inside does the same
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            take(e.dataTransfer.files[0]);
          }}
          className="relative flex flex-wrap items-center gap-3 rounded-control border border-dashed border-control p-4 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-primary"
        >
          <span className="inline-flex min-h-11 items-center rounded-control border border-control bg-surface px-5">
            {t("common.chooseFile")}
          </span>
          <bdi className="break-all text-muted">{name || t("common.noFile")}</bdi>
          <input
            type="file"
            accept={accept}
            {...a}
            className="absolute inset-0 cursor-pointer opacity-0"
            onChange={(e) => {
              take(e.target.files?.[0]);
              e.target.value = ""; // The same file can be chosen again after it was corrected.
            }}
          />
        </div>
      )}
    </Field>
  );
}

/** Each language in its own words, also for a screen reader. */
export function LanguageOptions() {
  return Object.entries(LANGUAGES).map(([code, name]) => (
    <option key={code} value={code} lang={code}>
      {name}
    </option>
  ));
}
