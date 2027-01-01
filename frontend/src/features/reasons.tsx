import { useTranslation } from "react-i18next";
import { State } from "../components/basics";

/** Why a sign-in failed, in plain words, and what to do about it. */
export function Reason({ code, accepted }: { code: string; accepted: boolean }) {
  const { t, i18n } = useTranslation();
  const key = i18n.exists(`reason.${code}.title`) ? code : "unknown_error";
  return (
    <div>
      <State state={accepted ? "ok" : "problem"}>{t(`reason.${key}.title`)}</State>
      {!accepted && <p className="ms-6.5 text-sm text-muted">{t(`reason.${key}.fix`)}</p>}
    </div>
  );
}
