import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, FileText, Save, ShieldCheck, XCircle } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { QARubricConfig } from "@/types/api";

interface GradingRulesDialogProps {
  open: boolean;
  onClose: () => void;
  selectedProjectId: string | null;
  onNavigateToSettings?: () => void;
}

const DEFAULT_RUBRIC: QARubricConfig = {
  weights: {
    fact_accuracy: 0.35,
    eeat_info_gain: 0.25,
    geo_structure: 0.2,
    brand_voice: 0.2,
  },
  thresholds: {
    pass_threshold: 80,
    revise_threshold: 55,
  },
  revision_guardrails: {
    max_qa_revisions: 2,
    require_zero_hallucinations_for_pass: true,
    require_deterministic_pass: true,
    block_publish_with_placeholders: true,
    block_publish_on_unverified_high_risk_claims: true,
    require_independent_judge_for_publish: false,
  },
  deterministic_rules: {
    max_title_len: 65,
    max_meta_desc_len: 160,
    word_count_tolerance_pct: 0.2,
    forbid_links_in_headings: true,
    require_single_h1: true,
    require_valid_heading_hierarchy: true,
    forbid_production_notes_in_html: true,
    forbid_placeholders_in_meta_or_schema: true,
  },
};

export function GradingRulesDialog({
  open,
  onClose,
  selectedProjectId,
  onNavigateToSettings,
}: GradingRulesDialogProps) {
  const qc = useQueryClient();

  const rulesQuery = useQuery({
    queryKey: ["grading-rules"],
    queryFn: api.getGradingRules,
    enabled: open,
  });

  const [draft, setDraft] = useState<QARubricConfig>(DEFAULT_RUBRIC);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  useEffect(() => {
    if (rulesQuery.data?.rubric) {
      setDraft(rulesQuery.data.rubric);
    }
  }, [rulesQuery.data]);

  useEffect(() => {
    if (!open) setNotice(null);
  }, [open]);

  const weightSum =
    draft.weights.fact_accuracy +
    draft.weights.eeat_info_gain +
    draft.weights.geo_structure +
    draft.weights.brand_voice;

  const pctOf = (w: number) => (weightSum > 0 ? Math.round((w / weightSum) * 100) : 0);

  const saveMutation = useMutation({
    mutationFn: () => {
      if (weightSum <= 0) {
        throw new Error("Tổng trọng số các tiêu chí phải lớn hơn 0.");
      }
      if (draft.thresholds.revise_threshold > draft.thresholds.pass_threshold) {
        throw new Error("Ngưỡng Cần sửa (REVISE) phải nhỏ hơn hoặc bằng ngưỡng Đạt (PASS).");
      }
      return api.updateGradingRules(draft);
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["grading-rules"] });
      setNotice({
        type: "ok",
        msg: `Đã lưu quy tắc QA bằng code vào ${res.file_path} (áp dụng ngay lập tức cho lần chấm tiếp theo).`,
      });
    },
    onError: (err: Error) => {
      setNotice({ type: "err", msg: err.message });
    },
  });



  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Quy tắc QA bằng code"
      description="Chỉ áp dụng kiểm tra kỹ thuật. Không chấm điểm AI hoặc tự viết lại bài."
      maxWidthClass="max-w-3xl"
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline">Toàn hệ thống</Badge>
            <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-600">
              <FileText className="h-3.5 w-3.5 text-slate-400" />
              {rulesQuery.data?.file_path || "config/qa_rubric.yaml"}
            </span>
          </div>

        </div>

        {notice && (
          <div
            className={cn(
              "flex items-start gap-2 rounded-lg border px-3 py-2 text-xs",
              notice.type === "ok"
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-700"
            )}
          >
            {notice.type === "ok" ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
            ) : (
              <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            )}
            <span>{notice.msg}</span>
          </div>
        )}

        {rulesQuery.isLoading ? (
          <div className="py-10 text-center text-xs text-slate-500">Đang tải quy tắc QA bằng code...</div>
        ) : rulesQuery.isError ? (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
            Không tải được quy tắc QA bằng code: {rulesQuery.error.message}
          </div>
        ) : (
          <div className="space-y-4">
            {/* Deterministic rules */}
            <div className="rounded-xl border border-slate-200 p-4">
              <h4 className="mb-2.5 text-xs font-semibold text-slate-900">
                Rule kiểm tra kỹ thuật 0-token (Chặng 19)
              </h4>
              <div className="mb-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <label className="block text-xs text-slate-700">
                  Độ dài tối đa tiêu đề SEO (ký tự)
                  <Input
                    type="number"
                    min="20"
                    max="120"
                    className="mt-1 h-8 text-xs"
                    value={draft.deterministic_rules.max_title_len}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        deterministic_rules: {
                          ...prev.deterministic_rules,
                          max_title_len: Math.max(20, Math.min(120, Math.round(Number(e.target.value) || 65))),
                        },
                      }))
                    }
                  />
                </label>
                <label className="block text-xs text-slate-700">
                  Độ dài tối đa mô tả Meta (ký tự)
                  <Input
                    type="number"
                    min="50"
                    max="320"
                    className="mt-1 h-8 text-xs"
                    value={draft.deterministic_rules.max_meta_desc_len}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        deterministic_rules: {
                          ...prev.deterministic_rules,
                          max_meta_desc_len: Math.max(50, Math.min(320, Math.round(Number(e.target.value) || 160))),
                        },
                      }))
                    }
                  />
                </label>
                <label className="block text-xs text-slate-700">
                  Dung sai độ dài bài viết (%)
                  <Input
                    type="number"
                    min="5"
                    max="50"
                    step="1"
                    className="mt-1 h-8 text-xs"
                    value={Math.round(draft.deterministic_rules.word_count_tolerance_pct * 100)}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        deterministic_rules: {
                          ...prev.deterministic_rules,
                          word_count_tolerance_pct: Math.max(
                            0.05,
                            Math.min(0.5, (Number(e.target.value) || 20) / 100)
                          ),
                        },
                      }))
                    }
                  />
                </label>
              </div>
              <div className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
                {(
                  [
                    {
                      key: "forbid_links_in_headings",
                      label: "Cấm chèn liên kết bên trong H1/H2/H3",
                    },
                    {
                      key: "require_single_h1",
                      label: "Bắt buộc bài có đúng 1 thẻ H1",
                    },
                    {
                      key: "require_valid_heading_hierarchy",
                      label: "Bắt buộc heading đúng cấp (không nhảy H2 → H4)",
                    },
                    {
                      key: "forbid_production_notes_in_html",
                      label: "Cấm sót ghi chú sản xuất nội bộ trong HTML",
                    },
                    {
                      key: "forbid_placeholders_in_meta_or_schema",
                      label: "Cấm placeholder trong Meta / JSON-LD Schema",
                    },
                  ] as const
                ).map((item) => (
                  <label
                    key={item.key}
                    className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-2 font-medium text-slate-700"
                  >
                    <input
                      type="checkbox"
                      checked={Boolean(draft.deterministic_rules[item.key])}
                      onChange={(e) =>
                        setDraft((prev) => ({
                          ...prev,
                          deterministic_rules: {
                            ...prev.deterministic_rules,
                            [item.key]: e.target.checked,
                          },
                        }))
                      }
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-slate-900"
                    />
                    <span>{item.label}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 pt-3">
          <Button variant="outline" onClick={onClose}>
            Đóng
          </Button>
          <Button
            onClick={() => saveMutation.mutate()}
            disabled={saveMutation.isPending || rulesQuery.isLoading}
          >
            <Save className="h-4 w-4" />
            {saveMutation.isPending ? "Đang lưu..." : "Lưu quy tắc QA bằng code"}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
