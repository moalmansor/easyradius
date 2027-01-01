import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useContext, useEffect } from "react";
import { api, type Me, rememberCsrf } from "../lib/api";
import { i18n, type Language, setLanguage } from "../lib/i18n";
import { setTheme } from "../lib/theme";

const Context = createContext<Me | null>(null);

export function useMeQuery() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const me = await api<Me>("GET", "/me");
      rememberCsrf(me.csrf);
      return me;
    },
    staleTime: 60_000,
    // Coming back from the code app must not redraw the page: the recovery codes are shown only once.
    refetchOnWindowFocus: false,
    retry: false,
  });
}

/** A language chosen on the sign-in page is the newest wish, so it wins over the stored one. */
export const chosenBeforeSignIn: { language: Language | null } = { language: null };

export function MeProvider({ me, children }: { me: Me; children: ReactNode }) {
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when somebody signs in, not after each change
  useEffect(() => {
    const wish = chosenBeforeSignIn.language;
    chosenBeforeSignIn.language = null;
    if (wish && wish !== me.language) void api("PATCH", "/me", { language: wish });
    else if (i18n.language !== me.language) void setLanguage(me.language);
    setTheme(me.theme);
  }, [me.id]);
  return <Context.Provider value={me}>{children}</Context.Provider>;
}

export function useMe(): Me {
  const me = useContext(Context);
  if (!me) throw new Error("useMe needs a signed-in admin");
  return me;
}

export function useMay(permission: string): boolean {
  return useMe().permissions.includes(permission);
}
