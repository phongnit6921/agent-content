import { displayLabel } from "@/lib/labels";
import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, AlertTriangle, ArrowRight } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { ProjectListItem } from "@/types/api";

interface CreateJobModalProps {
  open: boolean;
  onClose: () => void;
  projects: ProjectListItem[];
  defaultProjectId: string | null;
  onCreated?: (jobId?: string) => void;
}

const WORKFLOW_STEPS = [
  "Đối chiếu & Lập dàn ý",
  "1. Duyệt nội dung",
  "2. Liên kết nội bộ",
  "3. Tạo & Duyệt ảnh",
  "4. Hoàn thiện & Xuất bản",
];

export function CreateJobModal({
  open,
  onClose,
  projects,
  defaultProjectId,
  onCreated,
}: CreateJobModalProps) {
  const qc = useQueryClient();
  const [projectId, setProjectId] = useState(defaultProjectId || projects[0]?.id || "");
  const [actionTag, setActionTag] = useState<"NEW" | "REFRESH" | "MERGE">("NEW");
  const [mainKeyword, setMainKeyword] = useState("");
  const [targetUrl, setTargetUrl] = useState("");
  const [clusterId, setClusterId] = useState("");
  const [mergeSources, setMergeSources] = useState("");
  const [difference, setDifference] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setProjectId(defaultProjectId || projects[0]?.id || "");
      setErrorMsg(null);
    }
  }, [open, defaultProjectId, projects]);

  useEffect(() => {
    setClusterId("");
  }, [projectId]);

  const map = useQuery({
    queryKey: ["topical-map", projectId],
    queryFn: () => api.getTopicalMap(projectId),
    enabled: open && Boolean(projectId),
  });

  const item = {
    action_tag: actionTag,
    main_keyword: mainKeyword.trim() || undefined,
    target_url: targetUrl.trim() || undefined,
    cluster_id: clusterId || undefined,
    cannibal_urls:
      actionTag === "MERGE"
        ? mergeSources
            .split(/\r?\n/)
            .map((s) => s.trim())
            .filter(Boolean)
        : [],
    differentiation_reason: difference.trim(),
  };

  const body = { project_id: projectId, items: [item], auto_process: true, run_async: true };
  const inputKey = JSON.stringify(body);

  const preflight = useMutation({
    mutationFn: async () => ({ key: inputKey, plan: await api.preflightJob(body) }),
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const plan = preflight.data?.key === inputKey ? preflight.data.plan : null;

  const create = useMutation({
    mutationFn: () => api.createJobs(body),
    onSuccess: (res) => {
      ["jobs", "approvals", "dashboard", "topical-map"].forEach((key) =>
        qc.invalidateQueries({ queryKey: [key] })
      );
      if (!res.created_jobs.length) {
        setErrorMsg(res.skipped_duplicates[0]?.reason || "Chưa tạo được bài viết.");
        return;
      }
      setMainKeyword("");
      setTargetUrl("");
      setMergeSources("");
      setDifference("");
      preflight.reset();
      onClose();
      onCreated?.(res.created_jobs[0]?.job_id);
    },
    onError: (err: Error) => {
      setErrorMsg(err.message);
      preflight.reset();
    },
  });

  const busy = preflight.isPending || create.isPending;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!projectId || (!mainKeyword.trim() && !targetUrl.trim())) {
      setErrorMsg("Vui lòng chọn dự án và nhập từ khóa chính hoặc đường dẫn đích.");
      return;
    }
    if (plan?.decision === "READY") create.mutate();
    else preflight.mutate();
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Tạo bài viết mới"
      description="Hệ thống sẽ đối chiếu chiến lược & bài cũ trước khi khởi tạo luồng sản xuất."
      maxWidthClass="max-w-2xl"
    >
      <form onSubmit={submit} className="space-y-4">
        {/* Compact Workflow Pill Bar */}
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-slate-100 bg-slate-50/80 px-3 py-2 text-[11px] text-slate-600">
          {WORKFLOW_STEPS.map((st, idx) => (
            <React.Fragment key={st}>
              <span className="font-medium text-slate-700">{st}</span>
              {idx < WORKFLOW_STEPS.length - 1 && (
                <ArrowRight className="h-3 w-3 shrink-0 text-slate-400" />
              )}
            </React.Fragment>
          ))}
        </div>

        <fieldset disabled={busy} className="space-y-4 disabled:opacity-60">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block text-xs font-semibold text-slate-700">
              Dự án (Website cô lập) *
              <Select
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                required
                className="mt-1 font-normal"
              >
                <option value="">-- Chọn dự án --</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.domain.replace(/^https?:\/\//, "")})
                  </option>
                ))}
              </Select>
            </label>

            <label className="block text-xs font-semibold text-slate-700">
              Hành động yêu cầu
              <Select
                value={actionTag}
                onChange={(e) => setActionTag(e.target.value as typeof actionTag)}
                className="mt-1 font-normal"
              >
                <option value="NEW">Viết mới — Đối chiếu tránh trùng lặp</option>
                <option value="REFRESH">Cập nhật — Tối ưu đường dẫn hiện hữu</option>
                <option value="MERGE">Hợp nhất — Gộp nhiều đường dẫn về 1 đích</option>
              </Select>
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block text-xs font-semibold text-slate-700">
              Từ khóa chính
              <Input
                value={mainKeyword}
                onChange={(e) => setMainKeyword(e.target.value)}
                placeholder="VD: hướng dẫn chọn dịch vụ phù hợp"
                className="mt-1 font-normal"
              />
            </label>

            <label className="block text-xs font-semibold text-slate-700">
              Cụm chủ đề
              <Select
                value={clusterId}
                onChange={(e) => setClusterId(e.target.value)}
                className="mt-1 font-normal"
              >
                <option value="">Tự đối chiếu theo chiến lược hiện có</option>
                {map.data?.draft?.clusters.map((c) => (
                  <option key={c.cluster_id} value={c.cluster_id}>
                    {c.cluster_name}
                  </option>
                ))}
              </Select>
            </label>
          </div>

          <label className="block text-xs font-semibold text-slate-700">
            Đường dẫn đích {actionTag !== "NEW" ? "(bắt buộc)" : "(tùy chọn)"}
            <Input
              value={targetUrl}
              onChange={(e) => setTargetUrl(e.target.value)}
              required={actionTag !== "NEW"}
              placeholder="https://website.vn/bai-viet/"
              className="mt-1 font-normal"
            />
          </label>

          {actionTag === "MERGE" && (
            <label className="block text-xs font-semibold text-slate-700">
              Đường dẫn nguồn cần gộp (mỗi dòng một đường dẫn)
              <Textarea
                value={mergeSources}
                onChange={(e) => setMergeSources(e.target.value)}
                required
                rows={3}
                placeholder={"https://website.vn/bai-cu-1/\nhttps://website.vn/bai-cu-2/"}
                className="mt-1 font-normal"
              />
            </label>
          )}

          {actionTag === "NEW" && (
            <label className="block text-xs font-semibold text-slate-700">
              Góc độ / Nhu cầu tìm kiếm khác biệt (nếu có bài cũ liên quan)
              <Input
                value={difference}
                onChange={(e) => setDifference(e.target.value)}
                placeholder="Nêu rõ bài mới trả lời nhu cầu nào khác với bài cũ"
                className="mt-1 font-normal"
              />
            </label>
          )}
        </fieldset>

        {map.isError && (
          <p role="alert" className="text-xs text-rose-700">
            {(map.error as Error).message}
          </p>
        )}

        {plan && (
          <div
            className={
              "space-y-2 rounded-xl border p-3.5 text-xs " +
              (plan.decision === "READY"
                ? "border-emerald-200 bg-emerald-50/70 text-emerald-950"
                : "border-amber-200 bg-amber-50/70 text-amber-950")
            }
          >
            <p className="flex items-center gap-1.5 font-semibold">
              {plan.decision === "READY" ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              ) : (
                <AlertTriangle className="h-4 w-4 text-amber-600" />
              )}
              {plan.decision === "READY"
                ? "Sẵn sàng: " + displayLabel(plan.effective_action)
                : "Cần xử lý trước khi viết"}
            </p>
            {plan.inventory_generated_at && (
              <p className="text-[11px] text-slate-500">
                Đối chiếu theo danh mục website:{" "}
                {new Date(plan.inventory_generated_at).toLocaleString("vi-VN")}
              </p>
            )}
            {plan.messages.map((m, i) => (
              <p key={i}>{m}</p>
            ))}
            {plan.node && (
              <div className="space-y-1 rounded-lg bg-white/80 p-2.5 text-[11px] text-slate-700">
                <p className="break-all">
                  <strong>Đường dẫn đích:</strong> {plan.node.target_url}
                </p>
                <p>
                  <strong>Nhu cầu tìm kiếm / Loại trang:</strong>{" "}
                  {displayLabel(plan.node.search_intent)} / {displayLabel(plan.node.page_type)}
                </p>
                <p>
                  <strong>Từ khóa phụ:</strong>{" "}
                  {plan.node.secondary_keywords.join(", ") || "Chưa có dữ liệu"}
                </p>
                <p>
                  <strong>Liên kết dự kiến:</strong>{" "}
                  {plan.node.internal_links_out?.map((l) => l.anchor_texts[0]).join("; ") ||
                    "Chưa có đường dẫn phù hợp"}
                </p>
              </div>
            )}
            {plan.candidates.length > 0 && (
              <div className="space-y-1.5 border-t border-amber-200/80 pt-2">
                <p className="font-semibold">Bài cũ liên quan:</p>
                {plan.candidates.map((c) => (
                  <div key={c.url} className="flex items-start justify-between gap-2">
                    <a
                      href={c.url}
                      target="_blank"
                      rel="noreferrer"
                      className="break-all text-indigo-700 underline"
                    >
                      {c.title}
                    </a>
                    <button
                      type="button"
                      disabled={busy}
                      className="shrink-0 font-semibold text-indigo-700 underline hover:text-indigo-900"
                      onClick={() => {
                        setTargetUrl(c.url);
                        setActionTag("REFRESH");
                      }}
                    >
                      Dùng đường dẫn này
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700"
          >
            {errorMsg}
          </div>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-slate-100 pt-3">
          <Button type="button" variant="outline" onClick={onClose} disabled={busy}>
            Hủy
          </Button>
          <Button type="submit" disabled={busy}>
            {busy
              ? "Đang xử lý..."
              : plan?.decision === "READY"
              ? "Tạo bài viết: " + displayLabel(plan.effective_action)
              : "Đối chiếu chiến lược"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
