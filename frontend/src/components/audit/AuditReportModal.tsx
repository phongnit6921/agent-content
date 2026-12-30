import { useEffect, useState } from "react";
import { Check, Copy, Download, FileText, X } from "lucide-react";
import { Button } from "@/components/ui/button";

export function AuditReportModal({
  open,
  title,
  filename,
  markdown,
  loading,
  downloadUrl,
  onClose,
}: {
  open: boolean;
  title: string;
  filename: string;
  markdown: string;
  loading: boolean;
  downloadUrl: string;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  async function handleCopy() {
    await navigator.clipboard.writeText(markdown);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={onClose}
    >
      <div
        className="flex h-[88vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-indigo-600" />
            <div>
              <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
              {filename && <p className="text-[11px] text-slate-500">{filename}</p>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="outline" disabled={loading || !markdown} onClick={handleCopy}>
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Đã copy Markdown" : "Copy Markdown"}
            </Button>
            <a
              href={downloadUrl}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-slate-900 px-3 text-xs font-medium text-white hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              Tải file .md
            </a>
            <Button aria-label="Đóng" size="sm" variant="ghost" onClick={onClose}>
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto bg-slate-50 p-5">
          {loading ? (
            <p className="py-12 text-center text-sm text-slate-500">Đang tổng hợp báo cáo từ dữ liệu thực đo…</p>
          ) : (
            <pre className="whitespace-pre-wrap rounded-xl border border-slate-200 bg-white p-5 font-mono text-xs leading-relaxed text-slate-800">
              {markdown}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}
