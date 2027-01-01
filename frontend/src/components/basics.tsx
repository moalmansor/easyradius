import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  CircleHelp,
  Info,
  LoaderCircle,
  type LucideIcon,
  XCircle,
} from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { ApiError } from "../lib/api";

const LOOK = {
  primary: "bg-primary text-on-primary font-semibold hover:underline",
  plain: "border border-control bg-surface text-text hover:bg-background",
  quiet: "text-primary underline underline-offset-4 hover:no-underline px-1!",
  danger: "bg-danger text-on-danger font-semibold hover:underline",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: keyof typeof LOOK;
  busy?: boolean;
}

export function Button({ look = "plain", busy, children, className = "", disabled, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-control px-5 py-2 disabled:cursor-not-allowed disabled:opacity-60 ${LOOK[look]} ${className}`}
    >
      {busy && <LoaderCircle aria-hidden className="size-5 animate-spin" />}
      {children}
    </button>
  );
}

export function Card({
  title,
  children,
  className = "",
}: {
  title?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-card border bg-surface p-5 ${className}`}>
      {title && <h2 className="mb-4 text-xl leading-7 font-semibold">{title}</h2>}
      {children}
    </section>
  );
}

interface Look {
  icon: LucideIcon;
  color: string;
}
const INFO: Look = { icon: Info, color: "text-info" };
const STATES: Record<string, Look> = {
  ok: { icon: CheckCircle2, color: "text-success" },
  warning: { icon: AlertTriangle, color: "text-warning" },
  problem: { icon: XCircle, color: "text-danger" },
  unknown: { icon: CircleHelp, color: "text-muted" },
};

/** Always an icon and a word, never only a color. */
export function State({ state, children }: { state: string; children: ReactNode }) {
  const { icon: Icon, color } = STATES[state] ?? INFO;
  return (
    <span className={`inline-flex items-start gap-2 ${color}`}>
      <Icon aria-hidden className="mt-1 size-4.5 shrink-0" />
      <span>{children}</span>
    </span>
  );
}

export function Notice({
  state = "info",
  title,
  children,
}: {
  state?: string;
  title?: ReactNode;
  children?: ReactNode;
}) {
  const { icon: Icon, color } = STATES[state] ?? INFO;
  return (
    <div className={`flex gap-3 rounded-control border border-s-4 border-current bg-surface p-4 ${color}`}>
      <Icon aria-hidden className="mt-0.5 size-5 shrink-0" />
      <div className="min-w-0 text-text">
        {title && <p className="font-semibold">{title}</p>}
        {children}
      </div>
    </div>
  );
}

/** What went wrong, how to fix it, and the technical part closed under "Details". */
export function ErrorBox({ error, again }: { error: unknown; again?: () => void }) {
  const { t } = useTranslation();
  if (!error) return null;
  const known = error instanceof ApiError ? error : null;
  return (
    <div role="alert">
      <Notice state="problem" title={known?.title ?? t("errors.unknown.title")}>
        <p>{known?.fix ?? t("errors.unknown.fix")}</p>
        {known?.detail && (
          <details className="mt-2 text-sm">
            <summary className="cursor-pointer text-muted">{t("common.details")}</summary>
            <pre
              dir="ltr"
              className="mt-2 max-h-48 overflow-auto rounded-control bg-background p-3 font-mono text-sm whitespace-pre-wrap"
            >
              {known.detail}
            </pre>
          </details>
        )}
        {again && (
          <Button className="mt-3" onClick={again}>
            {t("common.tryAgain")}
          </Button>
        )}
      </Notice>
    </div>
  );
}

/** An empty page explains itself and has one big button. */
export function Empty({ title, text, children }: { title: string; text: string; children?: ReactNode }) {
  return (
    <div className="rounded-card border bg-surface px-5 py-10 text-center">
      <h2 className="text-xl leading-7 font-semibold">{title}</h2>
      <p className="mx-auto mt-1 max-w-120 text-muted">{text}</p>
      {children && <div className="mt-5 flex flex-wrap justify-center gap-3">{children}</div>}
    </div>
  );
}

const LINK =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-control px-5 py-2 hover:underline";
export const LINKS = {
  primary: `${LINK} bg-primary text-on-primary font-semibold`,
  plain: `${LINK} border border-control bg-surface text-text`,
  quiet: "inline-flex min-h-11 items-center text-primary underline underline-offset-4 hover:no-underline",
};

export function PageHeader({
  title,
  text,
  action,
  back,
}: {
  title: ReactNode;
  text?: ReactNode;
  action?: ReactNode;
  /** The page above this one. */
  back?: { to: string; label: string };
}) {
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        {back && (
          <Link to={back.to} className={`${LINKS.quiet} gap-1 text-sm`}>
            <ChevronLeft aria-hidden className="size-4 rtl:-scale-x-100" />
            {back.label}
          </Link>
        )}
        <h1 className="text-[1.75rem] leading-9 font-semibold" tabIndex={-1} id="page-title">
          {title}
        </h1>
        {text && <p className="mt-1 text-muted">{text}</p>}
      </div>
      {action && <div className="flex flex-wrap gap-3">{action}</div>}
    </header>
  );
}

/** Technical values keep their direction inside Arabic text. */
export function Ltr({ children, mono }: { children: ReactNode; mono?: boolean }) {
  return (
    <bdi dir="ltr" className={mono ? "font-mono" : undefined}>
      {children}
    </bdi>
  );
}

export function Loading() {
  const { t } = useTranslation();
  return (
    <div role="status" className="loading-late space-y-4">
      <span className="sr-only">{t("common.loading")}</span>
      {["w-1/3", "w-full", "w-2/3"].map((width) => (
        <div key={width} className={`h-6 animate-pulse rounded-control bg-border ${width}`} />
      ))}
    </div>
  );
}
