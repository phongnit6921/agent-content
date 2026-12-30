import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { extractDomainHost } from "@/lib/utils";
import type { ModuleResetResponse, ResetModuleId } from "@/types/api";

interface ModuleResetDialogProps {
  open: boolean;
  onClose: () => void;
  projectId: string | null;
  moduleId: ResetModuleId | null;
  onResetSuccess?: (res: ModuleResetResponse) => void;
}

export function ModuleResetDialog({
  open,
  onClose,
  projectId,
  moduleId,
  onResetSuccess,
}: ModuleResetDialogProps) {
  const qc = useQueryClient();
  const [confirmDomain, setConfirmDomain] = useState("");
  const [resultBanner, setResultBanner] = useState<{
    type: "ok" | "err";
    msg: string;
    backupPath?: string;
  } | null>(null);

  useEffect(() => {
    if (open) {
      setConfirmDomain("");
      setResultBanner(null);
    }
  }, [open, projectId, moduleId]);

  const previewQuery = useQuery({
    queryKey: ["module-reset-preview", projectId, moduleId],
    queryFn: () => api.previewModuleReset(projectId!, moduleId!),
    enabled: open && Boolean(projectId && moduleId),
    refetchInterval: open ? 5_000 : false,
  });

  const resetMutation = useMutation({
    mutationFn: () =>
      api.resetModuleData(projectId!, moduleId!, confirmDomain.trim()),
    onSuccess: async (res) => {
      setConfirmDomain("");
      setResultBanner({
        type: "ok",
        msg: res.message,
        backupPath: res.backup_path,
      });
      await qc.cancelQueries();
      await qc.invalidateQueries();
      onResetSuccess?.(res);
    },
    onError: (err: Error) => {
      setResultBanner({ type: "err", msg: err.message });
    },
  });

  const preview = previewQuery.data;
  const expectedHost = extractDomainHost(preview?.domain || "");
  const domainMatches =
    Boolean(expectedHost) && extractDomainHost(confirmDomain) === expectedHost;

  return (
    <Dialog
      open={open}
      onClose={() => {
        if (!resetMutation.isPending) onClose();
      }}
      title={
        preview
          ? `Xóa sạch dữ liệu: ${preview.title}`
          : "Xóa sạch dữ liệu module"
      }
      description={
        preview
          ? `${preview.module_badge} · Dự án ${preview.slug} (${expectedHost}) — Hệ thống tự tạo bản sao lưu trước khi xóa.`
          : "Kiểm tra số lượng dữ liệu trước khi xóa sạch."
      }
      maxWidthClass="max-w-xl"
    >
      <div className="space-y-4">
        {resultBanner && (
          <div
            role={resultBanner.type === "err" ? "alert" : "status"}
            className={
              resultBanner.type === "ok"
                ? "rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900"
                : "rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
            }
          >
            <div className="flex items-start gap-2">
              {resultBanner.type === "ok" ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              ) : (
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              )}
              <div className="min-w-0 space-y-1">
                <p className="font-semibold">{resultBanner.msg}</p>
                {resultBanner.backupPath && (
                  <p className="break-all text-[11px] text-emerald-800">
                    Bản sao lưu an toàn:{" "}
                    <code className="rounded bg-emerald-100 px-1 py-0.5">
                      {resultBanner.backupPath}
                    </code>
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {previewQuery.isPending ? (
          <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-6 text-xs text-slate-600">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            <span>Đang quét dữ liệu hiện có của module...</span>
          </div>
        ) : previewQuery.isError ? (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
          >
            {previewQuery.error.message}
          </div>
        ) : preview ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge variant="outline">{preview.module_badge}</Badge>
                {!preview.can_reset ? (
                  <Badge variant="warning">Đang bận</Badge>
                ) : preview.has_data ? (
                  <Badge variant="destructive">Có dữ liệu sẽ xóa</Badge>
                ) : (
                  <Badge variant="secondary">Hiện đang trống</Badge>
                )}
              </div>
              <span className="text-[11px] text-slate-500">
                Dự án: <strong>{preview.slug}</strong>
              </span>
            </div>

            <p className="text-xs leading-relaxed text-slate-600">
              {preview.description}
            </p>

            {/* Live metrics grid */}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {preview.metrics.map((m) => (
                <div
                  key={m.key}
                  className="rounded-xl border border-slate-200/80 bg-slate-50/80 px-3 py-2"
                >
                  <p className="text-[11px] text-slate-500">{m.label}</p>
                  <p className="mt-0.5 text-sm font-bold text-slate-900">
                    {m.count.toLocaleString("vi-VN")}
                  </p>
                </div>
              ))}
            </div>

            {/* Deleted vs Preserved breakdown */}
            <div className="space-y-2 text-xs">
              <div className="rounded-xl border border-rose-200/80 bg-rose-50/60 p-3 text-rose-900">
                <p className="font-semibold">Dữ liệu sẽ xóa sạch:</p>
                <p className="mt-1 leading-relaxed text-rose-800">
                  {preview.deleted_summary}
                </p>
              </div>
              <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/60 p-3 text-emerald-900">
                <div className="flex items-center gap-1.5 font-semibold">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                  <span>Được giữ nguyên &amp; tự động sao lưu:</span>
                </div>
                <p className="mt-1 leading-relaxed text-emerald-800">
                  {preview.preserved_summary}
                </p>
              </div>
            </div>

            {!preview.can_reset && preview.blocked_reason && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs font-medium text-amber-900"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <span>{preview.blocked_reason}</span>
              </div>
            )}

            {/* Confirmation input */}
            <div className="space-y-2 border-t border-slate-100 pt-3">
              <label
                htmlFor="module-reset-confirm-domain"
                className="block text-xs font-medium text-slate-800"
              >
                Nhập tên miền{" "}
                <strong className="font-mono text-rose-700">
                  {expectedHost}
                </strong>{" "}
                để xác nhận xóa sạch dữ liệu module này:
              </label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="module-reset-confirm-domain"
                  value={confirmDomain}
                  onChange={(e) => setConfirmDomain(e.target.value)}
                  disabled={resetMutation.isPending || !preview.can_reset}
                  placeholder={expectedHost}
                  autoComplete="off"
                />
                <Button
                  variant="destructive"
                  disabled={
                    resetMutation.isPending ||
                    !preview.can_reset ||
                    !domainMatches
                  }
                  onClick={() => resetMutation.mutate()}
                >
                  {resetMutation.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Trash2 className="h-4 w-4" />
                  )}
                  {resetMutation.isPending
                    ? "Đang sao lưu & xóa..."
                    : "Xóa sạch module"}
                </Button>
              </div>
            </div>
          </>
        ) : null}

        <div className="flex justify-end border-t border-slate-100 pt-3">
          <Button
            variant="outline"
            size="sm"
            disabled={resetMutation.isPending}
            onClick={onClose}
          >
            Đóng
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
