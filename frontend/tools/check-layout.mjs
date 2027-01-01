// Right-to-left works only when nothing says "left" or "right", and translation only when no words are in the code.
import { readdirSync, readFileSync } from "node:fs";

const sides =
  /(?<![\w-])-?(?:ml|mr|pl|pr|left|right|border-l|border-r|rounded-l|rounded-r|rounded-tl|rounded-tr|rounded-bl|rounded-br)-[\w[]|(?<![\w-])(?:text|float|clear)-(?:left|right)(?![\w-])/;
const words = />\s*[A-Za-z][a-z]+(?: [a-z]+)*[.!?]?\s*<\//;
const allowed = /EasyRADIUS|sudo easyradius/;
let bad = 0;
for (const name of readdirSync("src", { recursive: true })) {
  if (!name.endsWith(".tsx") || name.endsWith(".test.tsx")) continue;
  readFileSync(`src/${name}`, "utf8")
    .split("\n")
    .forEach((line, number) => {
      for (const [rule, text] of [
        [sides, "use start/end, not left/right"],
        [words, "put this text into the language files"],
      ])
        if (rule.test(line) && !allowed.test(line)) {
          console.error(`src/${name}:${number + 1}: ${text}\n  ${line.trim()}`);
          bad += 1;
        }
    });
}
process.exit(bad ? 1 : 0);
