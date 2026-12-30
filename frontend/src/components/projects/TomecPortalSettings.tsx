import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ExternalLink,
  FolderOpen,
  Link2,
  Loader2,
  Plug,
  Send,
  Unlink,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { TomecPortalTestResponse } from "@/types/api";

interface TomecPortalSettingsProps {
  projectId: string;
}

export function TomecPortalSettings({ projectId }: TomecPortalSettingsProps) {
  const qc = useQueryClient();

  const [enabled, setEnabled] = useState(false);
  const [portalBaseUrl, setPortalBaseUrl] = useState("https://hanhtomec.truongdx.id.vn");
  const [agentToken, setAgentToken] = useState("");
  const [defaultWriter, setDefaultWriter] = useState("Trường");
  const [defaultDesigner, setDefaultDesigner] = useState("AI");
  const [driveFolder, setDriveFolder] = useState("Tomec 2026/SEO Agent");
  const [docShareRole, setDocShareRole] = useState<"reader" | "commenter">("commenter");
  const [localExportDir, setLocalExportDir] = useState("");
  const [autoSyncPublished, setAutoSyncPublished] = useState(true);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [testResult, setTestResult] = useState<TomecPortalTestResponse | null>(null);

  const cfgQuery = useQuery({
    queryKey: ["tomec-portal-config", projectId],
    queryFn: () => api.getTomecPortalConfig(projectId),
    enabled: Boolean(projectId),
  });

  useEffect(() => {
    const cfg = cfgQuery.data;
    if (!cfg) return;
    setEnabled(cfg.enabled);
    setPortalBaseUrl(cfg.portal_base_url || "https://hanhtomec.truongdx.id.vn");
    setDefaultWriter(cfg.default_writer || "Trường");
    setDefaultDesigner(cfg.default_designer || "AI");
    setDriveFolder(cfg.drive_folder_id_or_path || "Tomec 2026/SEO Agent");
    setDocShareRole(cfg.doc_share_role || "commenter");
    setLocalExportDir(cfg.local_export_dir || "");
    setAutoSyncPublished(cfg.auto_sync_published ?? true);
  }, [cfgQuery.data]);

  // Listen for OAuth completion popup postMessage
  useEffect(() => {
    const handler = (ev: MessageEvent) => {
      if (ev.data && ev.data.type === "tomec-gdrive-connected") {
        qc.invalidateQueries({ queryKey: ["tomec-portal-config", projectId] });
        setNotice({ type: "ok", msg: "Đã kết nối Google Drive thành công!" });
      }
    };
    window.addEventListener("message", handler);
    return () => window.removeEventListener("message", handler);
  }, [projectId, qc]);

  const saveMutation = useMutation({
    mutationFn: () =>
      api.updateTomecPortalConfig(projectId, {
        enabled,
        portal_base_url: portalBaseUrl.trim(),
        default_writer: defaultWriter.trim(),
        default_designer: defaultDesigner.trim(),
        drive_folder_id_or_path: driveFolder.trim(),
        doc_share_role: docShareRole,
        local_export_dir: localExportDir.trim(),
        auto_sync_published: autoSyncPublished,
        ...(agentToken.trim() ? { agent_token: agentToken.trim() } : {}),
      }),
    onSuccess: () => {
      setAgentToken("");
      qc.invalidateQueries({ queryKey: ["tomec-portal-config", projectId] });
      setNotice({ type: "ok", msg: "Đã lưu cấu hình Portal Duyệt bài cho dự án này." });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const testMutation = useMutation({
    mutationFn: () => api.testTomecPortalConnection(projectId),
    onSuccess: (res) => {
      setTestResult(res);
      setNotice({
        type: res.ok ? "ok" : "err",
        msg: res.ok
          ? "Cả Portal TOMEC và Google Drive đều sẵn sàng!"
          : "Một trong hai kết nối (Portal hoặc Google Drive) chưa sẵn sàng — xem chi tiết bên dưới.",
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const connectDriveMutation = useMutation({
    mutationFn: () => api.getTomecGoogleDriveAuthUrl(projectId),
    onSuccess: (res) => {
      window.open(res.auth_url, "tomec_gdrive_oauth", "width=560,height=680");
      setNotice({
        type: "ok",
        msg: "Đã mở cửa sổ đăng nhập Google Drive. Sau khi bấm Cho phép, trạng thái sẽ tự cập nhật.",
      });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const disconnectDriveMutation = useMutation({
    mutationFn: () => api.disconnectTomecGoogleDrive(projectId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tomec-portal-config", projectId] });
      setNotice({ type: "ok", msg: "Đã ngắt kết nối Google Drive của dự án này." });
    },
    onError: (err: Error) => setNotice({ type: "err", msg: err.message }),
  });

  const cfg = cfgQuery.data;
  const drive = cfg?.google_drive;

  if (cfgQuery.isLoading) {
    return <p className="text-xs text-slate-500">Đang tải cấu hình Portal Duyệt bài...</p>;
  }

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Send className="h-4 w-4 text-amber-700" />
              <p className="text-sm font-semibold text-amber-950">
                Cấu hình riêng: Đẩy bài hoàn chỉnh sang Portal Hạnh duyệt (hanhtomec)
              </p>
            </div>
            <p className="mt-1 text-xs text-amber-900/90">
              Khi bật, ở Bước 4 (sau khi bài đã có đủ link nội bộ &amp; ảnh) sẽ hiện thêm nút{" "}
              <strong>Đẩy sang Hạnh duyệt</strong>: tự xin mã <code>Bxxx</code>, upload Google Docs + PDF + Ảnh lên Google Drive,
              đưa thẳng vào hàng chờ duyệt của Hạnh và đồng bộ ngược ghi chú trả sửa / trạng thái Sếp duyệt OK về Agent.
            </p>
          </div>
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-950">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
              className="rounded border-amber-400 accent-amber-600"
            />
            {enabled ? "Đang bật" : "Đang tắt"}
          </label>
        </div>
      </div>

      {notice && (
        <div
          className={cn(
            "rounded-lg border px-3 py-2 text-xs",
            notice.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          )}
        >
          {notice.msg}
        </div>
      )}

      {/* Portal Endpoint & Identity */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
          1. Kết nối Portal TOMEC (Cloudflare Worker)
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Portal Base URL
            </label>
            <Input
              value={portalBaseUrl}
              onChange={(e) => setPortalBaseUrl(e.target.value)}
              placeholder="https://hanhtomec.truongdx.id.vn"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Agent Bearer Token{" "}
              {cfg?.has_agent_token && (
                <Badge variant="success" className="ml-1 text-[10px]">
                  Đã lưu
                </Badge>
              )}
            </label>
            <Input
              type="password"
              value={agentToken}
              onChange={(e) => setAgentToken(e.target.value)}
              placeholder={
                cfg?.has_agent_token
                  ? "•••• (để trống nếu giữ nguyên token cũ)"
                  : "Dán AUTO_PUBLISH_TOKEN của tomec-seo-portal..."
              }
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Tên Người viết mặc định trên Portal
            </label>
            <Input
              value={defaultWriter}
              onChange={(e) => setDefaultWriter(e.target.value)}
              placeholder="VD: Trường"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Tên Người thiết kế mặc định (tránh lẫn KPI team TK)
            </label>
            <Input
              value={defaultDesigner}
              onChange={(e) => setDefaultDesigner(e.target.value)}
              placeholder="VD: AI"
            />
          </div>
        </div>
        <label className="flex cursor-pointer items-center gap-2 pt-1 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={autoSyncPublished}
            onChange={(e) => setAutoSyncPublished(e.target.checked)}
            className="rounded border-slate-300 accent-indigo-600"
          />
          Tự động báo trạng thái <strong>Đã đăng web (PUBLISHED)</strong> + link bài lên{" "}
          <code>seotomec.truongdx.id.vn</code> khi xác nhận bài đã xuất bản trên WordPress
        </label>
      </div>

      {/* Google Drive OAuth & Folder */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              2. Google Drive API (Tự tạo Google Docs, PDF &amp; Ảnh có link chia sẻ)
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Tự tạo thư mục theo mã bài <code>Bxxx - Tiêu đề</code> trong Google Drive của anh (tự đồng bộ về{" "}
              <code>G:\My Drive\...</code>), convert DOCX thành Google Docs thật và bật quyền xem cho Hạnh/Sếp.
            </p>
          </div>
          <Badge variant={drive?.connected ? "success" : "warning"}>
            {drive?.connected
              ? `Đã kết nối${drive.email ? `: ${drive.email}` : ""}`
              : "Chưa kết nối Google Drive"}
          </Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant={drive?.connected ? "outline" : "default"}
            disabled={connectDriveMutation.isPending}
            onClick={() => connectDriveMutation.mutate()}
          >
            {connectDriveMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Link2 className="h-3.5 w-3.5" />
            )}
            {drive?.connected ? "Kết nối lại / Đổi tài khoản Google Drive" : "Kết nối Google Drive (OAuth 1 lần)"}
            <ExternalLink className="h-3 w-3" />
          </Button>
          {drive?.connected && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="text-rose-600 hover:bg-rose-50"
              disabled={disconnectDriveMutation.isPending}
              onClick={() => disconnectDriveMutation.mutate()}
            >
              <Unlink className="h-3.5 w-3.5" />
              Ngắt kết nối
            </Button>
          )}
        </div>

        {drive?.error && !drive.connected && (
          <p className="text-[11px] text-amber-800">{drive.error}</p>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Thư mục gốc trên Google Drive (Đường dẫn hoặc Folder ID/URL)
            </label>
            <Input
              value={driveFolder}
              onChange={(e) => setDriveFolder(e.target.value)}
              placeholder="Tomec 2026/SEO Agent"
            />
            <p className="mt-1 text-[11px] text-slate-500">
              VD: <code>Tomec 2026/SEO Agent</code> (tự tìm trong My Drive, nếu chưa có sẽ tự tạo) hoặc dán URL/ID thư mục Drive.
            </p>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Quyền chia sẻ file Google Docs cho Hạnh / Sếp
            </label>
            <Select
              value={docShareRole}
              onChange={(e) => setDocShareRole(e.target.value as "reader" | "commenter")}
            >
              <option value="commenter">Nhận xét (Commenter — Hạnh có thể góp ý trực tiếp)</option>
              <option value="reader">Chỉ xem (Reader)</option>
            </Select>
          </div>
        </div>

        <div>
          <label className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <FolderOpen className="h-3.5 w-3.5 text-slate-500" />
            Thư mục lưu bản sao local bổ sung (không bắt buộc)
          </label>
          <Input
            value={localExportDir}
            onChange={(e) => setLocalExportDir(e.target.value)}
            placeholder="Để trống nếu đã dùng Google Drive Desktop (G:\My Drive\Tomec 2026\SEO Agent tự đồng bộ)"
          />
        </div>
      </div>

      {testResult && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <div
            className={cn(
              "flex items-start gap-2 rounded-lg border px-3 py-2 text-xs",
              testResult.portal.ok
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-700"
            )}
          >
            {testResult.portal.ok ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            ) : (
              <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
            )}
            <div>
              <p className="font-semibold">Portal TOMEC</p>
              <p className="text-[11px]">{testResult.portal.detail}</p>
            </div>
          </div>
          <div
            className={cn(
              "flex items-start gap-2 rounded-lg border px-3 py-2 text-xs",
              testResult.google_drive.ok
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-700"
            )}
          >
            {testResult.google_drive.ok ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            ) : (
              <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
            )}
            <div>
              <p className="font-semibold">Google Drive API</p>
              <p className="text-[11px]">{testResult.google_drive.detail}</p>
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={testMutation.isPending}
          onClick={() => testMutation.mutate()}
        >
          {testMutation.isPending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Plug className="h-3.5 w-3.5" />
          )}
          Kiểm tra kết nối Portal &amp; Drive
        </Button>
        <Button
          type="button"
          size="sm"
          disabled={saveMutation.isPending}
          onClick={() => saveMutation.mutate()}
        >
          {saveMutation.isPending ? "Đang lưu..." : "Lưu cấu hình Portal TOMEC"}
        </Button>
      </div>
    </div>
  );
}
