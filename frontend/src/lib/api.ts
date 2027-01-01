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

export type PersonStatus = "active" | "paused" | "disabled" | "expired" | "deleted";
export interface Person {
  id: string;
  username: string;
  full_name: string | null;
  plan_id: string | null;
  plan: string | null;
  status: PersonStatus;
  online: boolean;
  expires_at: string | null;
  last_login_at: string | null;
}
export interface Limits {
  down_kbps: number | null;
  up_kbps: number | null;
  max_devices: number | null;
  data_limit_bytes: number | null;
  time_limit_seconds: number | null;
  unlimited: ("speed" | "devices" | "data" | "time")[];
}
export interface PersonDetails extends Person {
  email: string | null;
  phone: string | null;
  reference_number: string | null;
  notes: string | null;
  paused_until: string | null;
  first_login_at: string | null;
  created_at: string;
  password_kind: "nt" | "pbkdf2" | "vpn" | null;
  works_with: string[];
  limits: Limits;
}
export interface LoginEvent {
  at: string;
  accepted: boolean;
  reason: string;
  method: string | null;
  mac: string | null;
  device: string | null;
  test: boolean;
}
/** A change that can be taken back with POST /undo/{id}. */
export interface Changed {
  id: string;
  changed: number;
  skipped: number;
}
export interface Hours {
  weekdays: number[];
  start: string;
  end: string;
}
export interface PlanFields {
  description: string | null;
  down_kbps: number | null;
  up_kbps: number | null;
  max_devices: number | null;
  data_limit_bytes: number | null;
  data_period: "day" | "week" | "month" | "total";
  time_limit_seconds: number | null;
  time_period: "day" | "month" | "total";
  reset_day: number;
  reset_weekday: number;
  reset_hour: number;
  on_limit: "block" | "slow";
  slow_down_kbps: number | null;
  slow_up_kbps: number | null;
  valid_for_seconds: number | null;
  valid_from: "first_login" | "creation";
  hours: Hours[];
}
export interface Plan extends PlanFields {
  id: string;
  name: string;
  template_key: string | null;
  is_default: boolean;
  users: number;
}
export interface Ability {
  support: string;
  note: string | null;
}
export interface Brand {
  key: string;
  name: string;
  kinds: string[];
  models: { key: string; name: string }[];
  one_password_for_all: boolean;
  own: boolean;
  features: Record<string, Ability>;
}
export interface Site {
  id: string;
  name: string;
  devices: number;
}
export interface Device {
  id: string;
  brand: string;
  brand_name: string;
  model: string | null;
  kind: string;
  name: string;
  address: string;
  public_address: boolean;
  site_id: string;
  site: string;
  location_note: string | null;
  interim_seconds: number;
  coa_port: number | null;
  usual_coa_port: number;
  allow_older: boolean;
  when_server_down: "refuse" | "known_devices" | "everyone" | null;
  status: "online" | "quiet" | "never" | "password_wrong" | "older_method";
  last_seen_at: string | null;
  last_problem_at: string | null;
  vpn_looks_like_login: boolean;
  features: Record<string, Ability>;
}
export interface GuideSection {
  key: string;
  intro: string[];
  steps: { text: string; copy_values: { label: string | null; value: string }[] }[];
  warnings: string[];
  checked: string | null;
}
export interface Batch {
  id: string;
  name: string;
  plan: string;
  quantity: number;
  people_per_code: number;
  valid_for_seconds: number | null;
  valid_from: string;
  use_before: string | null;
  created_at: string;
  unused: number;
  in_use: number;
  expired: number;
  cancelled: number;
}
export interface Connections {
  secure_wifi: boolean;
  guest_page: boolean;
  vpn: boolean;
  cable: boolean;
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
  const file = body instanceof Blob;
  if (body !== undefined) headers["Content-Type"] = file ? "application/octet-stream" : "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf;
  if (options.background) headers["X-Background"] = "1";
  let answer: Response;
  try {
    answer = await fetch(`/api/v1${path}`, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : file ? body : JSON.stringify(body),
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
