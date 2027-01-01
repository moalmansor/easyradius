import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test } from "vitest";
import arHelp from "./locales/ar/help.json";
import arUi from "./locales/ar/ui.json";
import enHelp from "./locales/en/help.json";
import enUi from "./locales/en/ui.json";

type Tree = { [key: string]: string | Tree };
const flat = (tree: Tree, path = ""): Record<string, string> =>
  Object.assign(
    {},
    ...Object.entries(tree).map(([key, value]) =>
      typeof value === "string" ? { [path + key]: value } : flat(value, `${path}${key}.`),
    ),
  );
const files = (folder: string): string[] =>
  readdirSync(folder, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? files(join(folder, entry.name))
      : /(?<!test)\.tsx?$/.test(entry.name)
        ? [join(folder, entry.name)]
        : [],
  );
const code = files("src")
  .map((file) => readFileSync(file, "utf8"))
  .join("\n");
// One text has up to six forms in Arabic (1, 2, 3–10 …) and two in English. They count as one.
const FORM = /_(zero|one|two|few|many|other)$/;
const ideas = (texts: Record<string, string>) => [
  ...new Set(Object.keys(texts).map((key) => key.replace(FORM, ""))),
];
const ui = flat(enUi);
const help = flat(enHelp);

describe("texts", () => {
  test.each([
    ["ui", enUi, arUi],
    ["help", enHelp, arHelp],
  ])("%s: both languages have the same texts and values", (_name, en, ar) => {
    const [english, arabic] = [flat(en as Tree), flat(ar as Tree)];
    expect(ideas(arabic)).toEqual(ideas(english));
    const values = (text: string) => (text.match(/{{\w+}}/g) ?? []).sort();
    for (const key of ideas(english)) {
      if (key in english) {
        expect(arabic[key], key).not.toBe("");
        expect(values(arabic[key] as string), key).toEqual(values(english[key] as string));
        continue;
      }
      const forms = (texts: Record<string, string>) =>
        Object.keys(texts)
          .filter((k) => k !== key && k.replace(FORM, "") === key)
          .map((k) => k.slice(key.length + 1))
          .sort();
      expect(forms(english), key).toEqual(["one", "other"]);
      expect(forms(arabic), key).toEqual(["few", "many", "one", "other", "two", "zero"]);
      for (const form of ["zero", "few", "many", "other"])
        expect(values(arabic[`${key}_${form}`] as string), key).toEqual(
          values(english[`${key}_other`] as string),
        );
    }
  });

  test("every text that the code names exists", () => {
    const named = [...code.matchAll(/\b(?:t|many)\(\s*"([a-z][\w.-]*)"/gi)].map(
      (match) => match[1] as string,
    );
    expect(named.length).toBeGreaterThan(100);
    expect(named.filter((key) => !(key in ui) && !(`${key}_other` in ui))).toEqual([]);
  });

  test("every setting has a “What is this?” text, and no text is left over", () => {
    const quoted = [...code.matchAll(/help=(?:"([a-z_]+)"|{{[^}]*}\[\w+\]}|{[^}]*})/g)].flatMap((match) =>
      match[1]
        ? [match[1]]
        : [...match[0].matchAll(/(?<!=== )"([a-z_]+)"/g)].map((part) => part[1] as string),
    );
    const used = new Set([...quoted, ...[...code.matchAll(/<HelpTip id="([a-z_]+)"/g)].map((m) => m[1])]);
    const known = Object.keys(help)
      .filter((key) => key.startsWith("settings."))
      .map((key) => key.slice(9));
    expect([...used].sort()).toEqual(known.sort());
  });

  test("help is short enough to read", () => {
    for (const [key, text] of Object.entries(help))
      if (key.startsWith("settings.")) expect(text.split(" ").length, key).toBeLessThan(40);
  });
});
