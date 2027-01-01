import { i18n } from "./i18n";

export interface Organization {
  name: string;
  time_zone: string;
  default_language: "en" | "ar";
  digits: "western" | "arabic";
}
export type Role = "super_admin" | "admin" | "helpdesk" | "read_only";
export interface Me {
  id: string;
  name: string;
  email: string;
  role: Role;
  language: "en" | "ar";
  theme: "system" | "light" | "dark";
  advanced_mode: boolean;
  two_factor: boolean;
  must_set_two_factor: boolean;
  permissions: string[];
  organization: Organization;
  csrf: string;
}
export interface SignInResult {
  second_factor_needed: boolean;
  csrf: string | null;
}
export interface Admin {
  id: string;
  name: string;
  email: string;
  role: Role;
  two_factor: boolean;
  disabled: boolean;
  waiting: boolean;
  last_login_at: string | null;
}
export interface AdminLink {
  admin: Admin;
  link: string;
  sent: boolean;
}
export interface Session {
  id: string;
  ip: string | null;
  user_agent: string | null;
  last_seen_at: string;
  created_at: string;
  this_one: boolean;
}
export interface Check {
  key: string;
  status: "ok" | "warning" | "problem" | "unknown";
  detail: Record<string, unknown>;
  checked_at: string;
}
export interface Health {
  status: Check["status"];
  version: string | null;
  checks: Check[];
}
export interface AuditEntry {
  id: number;
  at: string;
  actor_type: string;
  actor: string;
  action: string;
  object_type: string;
  object_label: string | null;
  object_id: string | null;
  changes: Record<string, { from: unknown; to: unknown }> | null;
  ip: string | null;
}
export interface AuditPage {
  items: AuditEntry[];
  next_cursor: number | null;
}
export interface Security {
  require_two_factor: boolean;
  idle_minutes: number;
  total_hours: number;
}
export interface EmailSettings {
  configured: boolean;
  host: string;
  port: number;
  security: "starttls" | "tls" | "none";
  username: string;
  from_address: string;
  from_name: string;
  password_set: boolean;
  last_test_at: string | null;
  last_test_ok: boolean | null;
}
export interface Certificate {
  mode: "self_signed" | "upload" | "lets_encrypt";
  name: string | null;
  email: string | null;
  answering: boolean;
  issuer: string | null;
  valid_from: string | null;
  valid_until: string | null;
  fingerprint: string | null;
  names: string[];
}

/** What went wrong and how to fix it, already in the person's language. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly title: string,
    readonly fix: string,
    readonly fields: { field: string; message: string }[] = [],
    readonly detail?: string,
  ) {
    super(title);
  }

  field(name: string): string | undefined {
    return this.fields.find((f) => f.field === name)?.message;
  }
}

let csrf = "";
export function rememberCsrf(value: string | null) {
  csrf = value ?? "";
}

/** Runs when the server says that the session has ended. */
let signedOut = () => {};
export function onSignedOut(action: () => void) {
  signedOut = action;
}

interface Options {
  /** Refreshing by itself must not keep a forgotten session open. */
  background?: boolean;
}

export async function api<T>(
  method: string,
  path: string,
  body?: unknown,
  options: Options = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-Language": i18n.language };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf;
  if (options.background) headers["X-Background"] = "1";
  let answer: Response;
  try {
    answer = await fetch(`/api/v1${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline", i18n.t("errors.offline.title"), i18n.t("errors.offline.fix"));
  }
  if (!answer.ok) {
    const found = await answer.json().catch(() => null);
    if (found?.code === "not_signed_in") signedOut();
    if (!found?.code)
      throw new ApiError(answer.status, "down", i18n.t("errors.down.title"), i18n.t("errors.down.fix"));
    throw new ApiError(answer.status, found.code, found.title, found.how_to_fix, found.fields, found.detail);
  }
  return answer.json() as Promise<T>;
}
