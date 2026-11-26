"use client";

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { useMemo } from "react";

import { CredibilityBadge } from "@/components/CredibilityBadge";
import { stripMarkdown } from "@/lib/text";
import type { SourceFinding } from "@/types/agent";


type TableRow = Record<string, string | number | null | undefined>;
const MAX_ROWS = 12;

function formatHeader(key: string) {
  return key.replace(/_/g, " ");
}

function displayDomain(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function TableArtifact({
  rows,
  columns,
  sources,
}: {
  rows: TableRow[];
  columns?: string[];
  sources?: SourceFinding[];
}) {
  const keys = columns?.length ? columns : Object.keys(rows[0] ?? {});
  const orderedKeys = useMemo(() => {
    const preferred = ["title", "credibility", "url"];
    return [
      ...preferred.filter((key) => keys.includes(key)),
      ...keys.filter((key) => !preferred.includes(key)),
    ];
  }, [keys]);
  const visibleRows = useMemo(() => rows.slice(0, MAX_ROWS), [rows]);
  const hiddenRowCount = Math.max(0, rows.length - MAX_ROWS);
  const columnDefs = useMemo<ColumnDef<TableRow>[]>(
    () =>
      orderedKeys.map((key) => ({
        accessorKey: key,
        header: formatHeader(key),
        cell: (info) => {
          const value = info.getValue();
          if (key === "credibility") {
            const score = typeof value === "number" ? value : Number(value);
            return <CredibilityBadge score={Number.isFinite(score) ? score : undefined} />;
          }
          if (key === "url" && typeof value === "string") {
            const domain = displayDomain(value);
            return (
              <a
                className="text-[var(--app-accent)] underline underline-offset-2 transition hover:text-[var(--app-accent-hover)]"
                href={value}
                title={value}
                target="_blank"
                rel="noreferrer"
              >
                {domain}
              </a>
            );
          }
          return stripMarkdown(String(value ?? ""));
        },
      })),
    [orderedKeys],
  );

  const table = useReactTable({
    data: visibleRows,
    columns: columnDefs,
    getCoreRowModel: getCoreRowModel(),
  });

  if (!rows.length) {
    return <p className="mt-3 text-sm text-[var(--app-text-secondary)]">No table rows returned.</p>;
  }

  return (
    <>
      <div className="mt-4 overflow-x-auto rounded-xl border border-[var(--app-border)] bg-[var(--app-panel)]">
        <table className="min-w-full text-left text-sm">
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id} className="border-b border-[var(--app-border)] bg-[var(--app-surface)]/60">
                {headerGroup.headers.map((header) => (
                  <th key={header.id} className="px-3 py-2.5 text-xs font-medium capitalize tracking-wide text-[var(--app-text-secondary)]">
                    {flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="border-b border-[var(--app-border-soft)] transition last:border-b-0 hover:bg-[var(--app-surface)]/40">
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="max-w-xs px-3 py-2.5 align-top text-[var(--app-text-primary)]">
                    <div className="break-words">{flexRender(cell.column.columnDef.cell, cell.getContext())}</div>
                  </td>
                ))}
              </tr>
            ))}
            {hiddenRowCount ? (
              <tr>
                <td
                  colSpan={orderedKeys.length}
                  className="px-3 py-2 text-sm text-[var(--app-text-secondary)]"
                >
                  +{hiddenRowCount} more sources
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
      {sources?.length ? (
        <ul className="mt-3 flex flex-wrap gap-2">
          {sources.map((source, index) => {
            const title = stripMarkdown(source.title || displayDomain(source.url));
            const score = source.credibility?.score;
            return (
              <li
                key={`${source.url}-${index}`}
                className="flex items-center gap-2 rounded-lg border border-[var(--app-border)] bg-[var(--app-panel)] px-2.5 py-1.5 text-xs"
              >
                <a
                  className="max-w-56 truncate text-[var(--app-accent)] underline underline-offset-2"
                  href={source.url}
                  title={source.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {title}
                </a>
                <CredibilityBadge score={score} />
              </li>
            );
          })}
        </ul>
      ) : null}
    </>
  );
}
