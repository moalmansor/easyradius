import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Me } from "../lib/api";
import { useMe } from "./me";

/** Whether this admin keeps the advanced sections open. Remembered in their account. */
export function useAdvanced(): [boolean, () => void] {
  const me = useMe();
  const queries = useQueryClient();
  const [open, setOpen] = useState(me.advanced_mode);
  const toggle = () => {
    const next = !open;
    setOpen(next);
    queries.setQueryData<Me>(["me"], (old) => old && { ...old, advanced_mode: next });
    void api("PATCH", "/me", { advanced_mode: next }).catch(() => {}); // Then it is remembered next time.
  };
  return [open, toggle];
}
