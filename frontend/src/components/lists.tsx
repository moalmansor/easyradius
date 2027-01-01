import { useQuery } from "@tanstack/react-query";
import type { Key, ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { type ApiError, api } from "../lib/api";
import { useFormat } from "../lib/format";
import { Button, ErrorBox, Loading } from "./basics";

export function useGet<T>(key: unknown[], path: string, options: { every?: number; enabled?: boolean } = {}) {
  return useQuery<T, ApiError>({
    queryKey: key,
    queryFn: () => api<T>("GET", path, undefined, { background: options.every !== undefined }),
    refetchInterval: options.every,
    enabled: options.enabled,
  });
}

/** Shows the grey shapes, the problem with a way to try again, or the page. */
export function Loaded<T>({
  query,
  children,
}: {
  query: { data: T | undefined; isError: boolean; error: unknown; refetch: () => unknown };
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return children(query.data);
  return query.isError ? <ErrorBox error={query.error} again={query.refetch} /> : <Loading />;
}

export interface Column<T> {
  title: string;
  cell: (row: T) => ReactNode;
  /** Left out on phones. What matters there stands under the first column. */
  wide?: boolean;
}

/** `caption` is read out by screen readers. The first column names the row. */
export function Table<T>({
  caption,
  columns,
  rows,
  rowKey,
  chosen,
  onChoose,
  nameOf,
}: {
  caption: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => Key;
  chosen?: Set<Key>;
  onChoose?: (keys: Set<Key>) => void;
  nameOf?: (row: T) => string;
}) {
  const { t } = useTranslation();
  const toggle = (keys: Key[], on: boolean) => {
    const next = new Set(chosen);
    for (const key of keys) on ? next.add(key) : next.delete(key);
    onChoose?.(next);
  };
  const all = rows.length > 0 && rows.every((row) => chosen?.has(rowKey(row)));
  const box = "size-5 cursor-pointer accent-primary";
  const look = (column: Column<T>) => (column.wide ? "max-md:hidden" : "");
  return (
    <div className="overflow-x-auto rounded-card border bg-surface">
      <table className="w-full text-start">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b">
            {onChoose && (
              <th className="w-12 p-0">
                <label className="flex size-12 items-center justify-center">
                  <input
                    type="checkbox"
                    className={box}
                    checked={all}
                    onChange={(e) => toggle(rows.map(rowKey), e.target.checked)}
                  />
                  <span className="sr-only">{t("list.choosePage")}</span>
                </label>
              </th>
            )}
            {columns.map((column) => (
              <th
                key={column.title}
                scope="col"
                className={`px-4 py-3 text-start text-sm font-semibold text-muted ${look(column)}`}
              >
                {column.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const key = rowKey(row);
            return (
              <tr key={key} className="border-b last:border-b-0">
                {onChoose && (
                  <td className="p-0">
                    <label className="flex size-12 items-center justify-center">
                      <input
                        type="checkbox"
                        className={box}
                        checked={chosen?.has(key) ?? false}
                        onChange={(e) => toggle([key], e.target.checked)}
                      />
                      <span className="sr-only">{t("list.choose", { name: nameOf?.(row) ?? "" })}</span>
                    </label>
                  </td>
                )}
                {columns.map((column, index) =>
                  index === 0 ? (
                    <th key={column.title} scope="row" className="px-4 py-3 text-start font-normal">
                      {column.cell(row)}
                    </th>
                  ) : (
                    <td key={column.title} className={`px-4 py-3 align-middle ${look(column)}`}>
                      {column.cell(row)}
                    </td>
                  ),
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({
  offset,
  size,
  total,
  onMove,
}: {
  offset: number;
  size: number;
  total: number;
  onMove: (offset: number) => void;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  if (total <= size) return null;
  return (
    <nav aria-label={t("list.pages")} className="mt-4 flex flex-wrap items-center justify-between gap-3">
      <p className="text-muted">
        {t("list.range", {
          from: format.number(offset + 1),
          to: format.number(Math.min(offset + size, total)),
          total: format.number(total),
        })}
      </p>
      <div className="flex gap-3">
        <Button disabled={offset === 0} onClick={() => onMove(Math.max(0, offset - size))}>
          {t("list.before")}
        </Button>
        <Button disabled={offset + size >= total} onClick={() => onMove(offset + size)}>
          {t("list.next")}
        </Button>
      </div>
    </nav>
  );
}

/** Name and value pairs, one under the other. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="space-y-3">
      {items.map(([name, value]) => (
        <div key={name} className="sm:flex sm:gap-4">
          <dt className="shrink-0 text-muted sm:w-44">{name}</dt>
          <dd className="min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
