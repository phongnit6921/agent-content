import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Download, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export interface AuditColumn<T> {
  title: string;
  render: (row: T) => ReactNode;
  value?: (row: T) => unknown;
  sortValue?: (row: T) => string | number;
  align?: "left" | "right";
}

export function AuditTable<T>({
  rows,
  columns,
  name,
  empty = "Chưa có dữ liệu cho mục này.",
  search = true,
  pageSize = 25,
}: {
  rows: T[];
  columns: AuditColumn<T>[];
  name: string;
  empty?: string;
  search?: boolean;
  pageSize?: number;
}) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [sortCol, setSortCol] = useState<number | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase();
    const base = !q
      ? rows
      : rows.filter((r) => {
          const textParts = columns
            .map((c) => {
              const v = c.value ? c.value(r) : "";
              if (v == null) return "";
              return typeof v === "object" ? JSON.stringify(v) : String(v);
            })
            .join(" ");
          return textParts.toLocaleLowerCase().includes(q);
        });
    if (sortCol === null || !columns[sortCol]?.sortValue) return base;
    const getter = columns[sortCol].sortValue!;
    return [...base].sort((a, b) => {
      const av = getter(a);
      const bv = getter(b);
      const cmp =
        typeof av === "number" && typeof bv === "number"
          ? av - bv
          : String(av ?? "").localeCompare(String(bv ?? ""), "vi");
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [rows, query, columns, sortCol, sortDir]);

  const count = Math.max(1, Math.ceil(filtered.length / pageSize));
  useEffect(() => setPage(0), [query]);
  useEffect(() => {
    if (page >= count) setPage(count - 1);
  }, [count, page]);

  function toggleSort(idx: number) {
    if (!columns[idx]?.sortValue) return;
    if (sortCol === idx) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortCol(idx);
      setSortDir("desc");
    }
  }

  function download() {
    const cell = (v: unknown) => {
      let s = typeof v === "object" ? JSON.stringify(v) : String(v ?? "");
      if (/^[=+@\-\t\r]/.test(s)) s = "'" + s;
      return `"${s.replace(/"/g, '""')}"`;
    };
    const csv =
      "\ufeff" +
      [
        columns.map((c) => cell(c.title)).join(","),
        ...filtered.map((r) =>
          columns.map((c) => cell(c.value ? c.value(r) : "")).join(",")
        ),
      ].join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {search ? (
          <div className="relative w-full max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <Input
              aria-label={`Tìm trong ${name}`}
              className="pl-8"
              placeholder="Tìm URL, tiêu đề, loại lỗi…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        ) : (
          <div />
        )}
        <div className="flex items-center gap-3 text-xs text-slate-500">
          <span className="tabular-nums">{filtered.length.toLocaleString("vi-VN")} dòng</span>
          <Button variant="outline" size="sm" disabled={!filtered.length} onClick={download}>
            <Download className="h-3.5 w-3.5" />
            Xuất CSV
          </Button>
        </div>
      </div>

      <div className="max-h-[65vh] overflow-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full min-w-[700px] text-left text-xs">
          <thead className="sticky top-0 z-10 bg-slate-50 text-slate-600">
            <tr>
              {columns.map((c, i) => {
                const isSortable = Boolean(c.sortValue);
                return (
                  <th
                    scope="col"
                    key={i}
                    className={`whitespace-nowrap border-b border-slate-200 px-4 py-3 font-semibold ${
                      c.align === "right" ? "text-right" : "text-left"
                    }`}
                  >
                    {isSortable ? (
                      <button
                        type="button"
                        onClick={() => toggleSort(i)}
                        className="inline-flex items-center gap-1 hover:text-slate-900"
                      >
                        {c.title}
                        {sortCol === i ? (
                          sortDir === "asc" ? (
                            <ArrowUp className="h-3 w-3 text-indigo-600" />
                          ) : (
                            <ArrowDown className="h-3 w-3 text-indigo-600" />
                          )
                        ) : (
                          <ArrowUpDown className="h-3 w-3 text-slate-400" />
                        )}
                      </button>
                    ) : (
                      c.title
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filtered.slice(page * pageSize, page * pageSize + pageSize).map((r, i) => (
              <tr
                key={page * pageSize + i}
                className="align-top transition-colors even:bg-slate-50/40 hover:bg-indigo-50/40"
              >
                {columns.map((c, j) => (
                  <td
                    key={j}
                    className={`max-w-lg px-4 py-3 leading-5 ${
                      c.align === "right" ? "text-right tabular-nums" : ""
                    }`}
                  >
                    {c.render(r)}
                  </td>
                ))}
              </tr>
            ))}
            {!filtered.length && (
              <tr>
                <td colSpan={columns.length} className="p-10 text-center text-sm text-slate-500">
                  {empty}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {count > 1 && (
        <div className="flex items-center justify-end gap-3 text-xs">
          <Button size="sm" variant="outline" disabled={!page} onClick={() => setPage(page - 1)}>
            Trang trước
          </Button>
          <span className="tabular-nums text-slate-600">
            Trang {page + 1} / {count}
          </span>
          <Button
            size="sm"
            variant="outline"
            disabled={page + 1 >= count}
            onClick={() => setPage(page + 1)}
          >
            Trang sau
          </Button>
        </div>
      )}
    </div>
  );
}
