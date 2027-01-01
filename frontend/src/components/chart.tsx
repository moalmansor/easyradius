import { type KeyboardEvent, type ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "./basics";
import { type Column, Table } from "./lists";

export interface Bar {
  key: string;
  /** Under the bar. */
  label: string;
  value: number;
  /** What the bar says when it is touched: its name, its value and more. */
  detail: string;
}

/** The next round number above, so that the line at the top is easy to read. */
export function roundUp(value: number): number {
  if (value <= 0) return 1;
  const size = 10 ** Math.floor(Math.log10(value));
  return ([1, 2, 5, 10].find((step) => step * size >= value) ?? 10) * size;
}

/** Bars over time. Time runs from left to right in both languages. The same numbers are in the table behind the button. */
export function BarChart({
  title,
  bars,
  show,
  note,
  head,
  more,
}: {
  title: string;
  bars: Bar[];
  show: (value: number) => string;
  note?: string;
  /** Names of the two columns of the table. */
  head: [string, string];
  /** Shown next to “Show as table”. */
  more?: ReactNode;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [table, setTable] = useState(false);
  const [active, setActive] = useState<number | null>(null);
  const top = roundUp(Math.max(0, ...bars.map((bar) => bar.value)));
  const every = Math.ceil(bars.length / 8);
  const now = active === null ? undefined : bars[active];
  const move = (event: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    setActive((old) => Math.min(bars.length - 1, Math.max(0, old === null ? 0 : old + step)));
  };
  const columns: Column<Bar>[] = [
    { title: head[0], cell: (bar) => bar.label },
    { title: head[1], cell: (bar) => show(bar.value) },
  ];
  return (
    <div>
      {table ? (
        // biome-ignore lint/a11y/noNoninteractiveTabindex: the keyboard must be able to scroll it
        <section aria-label={title} tabIndex={0} className="max-h-96 overflow-y-auto">
          <Table caption={title} columns={columns} rows={bars} rowKey={(bar) => bar.key} />
        </section>
      ) : (
        <>
          <p aria-live="polite" id={`${id}-now`} className="min-h-6 text-sm">
            {now ? now.detail : <span className="text-muted">{note}</span>}
          </p>
          {/* biome-ignore lint/a11y/useSemanticElements: a chart that the arrow keys walk through */}
          <div
            dir="ltr"
            role="group"
            aria-label={`${title}. ${t("chart.keys")}`}
            // biome-ignore lint/a11y/noNoninteractiveTabindex: the arrow keys show each value
            tabIndex={0}
            onKeyDown={move}
            onFocus={() => setActive((old) => old ?? 0)}
            onBlur={() => setActive(null)}
            onPointerLeave={() => setActive(null)}
            className="mt-1 ps-14"
          >
            <div aria-hidden className="relative h-40 border-b border-control">
              <span className="absolute inset-x-0 top-0 border-t" />
              <span className="absolute inset-x-0 top-1/2 border-t" />
              {[top, top / 2].map((value, index) => (
                <span
                  key={value}
                  className={`absolute end-full -translate-y-1/2 pe-2 text-xs whitespace-nowrap text-muted ${index ? "top-1/2" : "top-0"}`}
                >
                  {show(value)}
                </span>
              ))}
              <div className="absolute inset-0 flex items-end">
                {bars.map((bar, index) => (
                  <div
                    key={bar.key}
                    onPointerEnter={() => setActive(index)}
                    onPointerDown={() => setActive(index)}
                    className={`flex h-full flex-1 items-end justify-center px-px ${active === index ? "bg-primary/12" : ""}`}
                  >
                    <div
                      className="w-full max-w-6 rounded-t-[4px] bg-primary"
                      style={{ height: `${bar.value ? Math.max(1.5, (bar.value / top) * 100) : 0}%` }}
                    />
                  </div>
                ))}
              </div>
            </div>
            <div aria-hidden className="flex text-xs text-muted">
              {bars.map((bar, index) => (
                <span key={bar.key} className="flex flex-1 justify-center overflow-visible whitespace-nowrap">
                  <span
                    className={`w-0 [&>bdi]:-translate-x-1/2 ${index % every ? "hidden" : index % (every * 2) ? "max-sm:hidden" : ""}`}
                  >
                    <bdi className="inline-block">{bar.label}</bdi>
                  </span>
                </span>
              ))}
            </div>
          </div>
        </>
      )}
      <div className="mt-1 flex flex-wrap items-center gap-x-4">
        <Button look="quiet" onClick={() => setTable(!table)}>
          {t(table ? "chart.chart" : "chart.table")}
        </Button>
        {more}
      </div>
    </div>
  );
}

/** How much of something, always with words next to it. */
export function Meter({
  value,
  max,
  label,
  full,
}: {
  value: number;
  max: number;
  label: string;
  full?: boolean;
}) {
  const percent = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuenow={Math.round(percent)}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-3 overflow-hidden rounded-full bg-border forced-colors:border"
    >
      <div
        className={`h-full rounded-full ${full ? "bg-danger" : "bg-primary"} forced-colors:bg-[Highlight]`}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}
