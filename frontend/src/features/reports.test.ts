import { describe, expect, test } from "vitest";
import { roundUp } from "../components/chart";
import { daysOf, everyDay } from "./reports";

describe("the days of a report", () => {
  test.each([
    ["today", "2027-03-01", ["2027-03-01", "2027-03-01"]],
    ["yesterday", "2027-03-01", ["2027-02-28", "2027-02-28"]],
    ["week", "2027-03-01", ["2027-02-23", "2027-03-01"]],
    ["last30", "2027-01-30", ["2027-01-01", "2027-01-30"]],
    ["month", "2027-03-31", ["2027-03-01", "2027-03-31"]],
    ["lastMonth", "2027-03-31", ["2027-02-01", "2027-02-28"]],
    ["lastMonth", "2027-01-15", ["2026-12-01", "2026-12-31"]],
  ] as const)("%s on %s", (period, today, days) => expect(daysOf(period, today)).toEqual(days));

  test("quiet days are shown as zero", () => {
    const rows = [
      { day: "2027-02-27", total: 5 },
      { day: "2027-03-01", total: 7 },
    ];
    expect(everyDay({ first_day: "2027-02-26", last_day: "2027-03-09", rows })).toEqual([
      { day: "2027-02-26", total: 0 },
      rows[0],
      { day: "2027-02-28", total: 0 },
      rows[1],
    ]);
  });
});

test("the scale of a chart ends with a round number", () => {
  expect([0, 0.3, 1, 3, 7, 12, 99, 100, 4.2e9].map(roundUp)).toEqual([1, 0.5, 1, 5, 10, 20, 100, 100, 5e9]);
});
