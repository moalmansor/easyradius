/** "Firefox · Windows": enough to recognize a device. Names of products stay in Latin letters. */
export function browserName(agent: string | null): string | null {
  if (!agent) return null;
  const pick = (list: [RegExp, string][]) => list.find(([pattern]) => pattern.test(agent))?.[1];
  const browser = pick([
    [/Edg/, "Edge"],
    [/OPR/, "Opera"],
    [/SamsungBrowser/, "Samsung Internet"],
    [/Firefox|FxiOS/, "Firefox"],
    [/Chrome|CriOS/, "Chrome"],
    [/Safari/, "Safari"],
  ]);
  const system = pick([
    [/Windows/, "Windows"],
    [/Android/, "Android"],
    [/iPhone/, "iPhone"],
    [/iPad/, "iPad"],
    [/Mac OS/, "Mac"],
    [/Linux/, "Linux"],
  ]);
  return [browser, system].filter(Boolean).join(" · ") || null;
}
