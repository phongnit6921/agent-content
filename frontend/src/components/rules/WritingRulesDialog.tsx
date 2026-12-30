import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCircle2, FileText, Save, XCircle } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface WritingRulesDialogProps {
  open: boolean;
  onClose: () => void;
  selectedProjectId: string | null;
  onNavigateToSettings?: () => void;
}

const splitLines = (text: string) =>
  text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);

export function WritingRulesDialog({
  open,
  onClose,
  selectedProjectId,
  onNavigateToSettings,
}: WritingRulesDialogProps) {
  const qc = useQueryClient();
  const [scopeProjectId, setScopeProjectId] = useState<string>(selectedProjectId || "__global__");

  useEffect(() => {
    if (open) {
      setScopeProjectId(selectedProjectId || "__global__");
    }
  }, [open, selectedProjectId]);

  const effectiveProjectId = scopeProjectId === "__global__" ? null : scopeProjectId;

  const projectsQuery = useQuery({
    queryKey: ["projects", false],
    queryFn: () => api.listProjects(false),
    enabled: open,
  });

  const rulesQuery = useQuery({
    queryKey: ["writing-rules", effectiveProjectId],
    queryFn: () => api.getWritingRules(effectiveProjectId),
    enabled: open,
  });

  const aiConfigQuery = useQuery({
    queryKey: ["ai-config", effectiveProjectId],
    queryFn: () => api.getAIConfig(effectiveProjectId),
    enabled: open,
  });

  const [toneOfVoice, setToneOfVoice] = useState("");
  const [pronounRules, setPronounRules] = useState("");
  const [writingInstructions, setWritingInstructions] = useState("");
  const [minWords, setMinWords] = useState("");
  const [maxWords, setMaxWords] = useState("");
  const [minSources, setMinSources] = useState("0");
  const [forbiddenPhrases, setForbiddenPhrases] = useState("");
  const [formattingRules, setFormattingRules] = useState("");
  const [defaultCta, setDefaultCta] = useState("");
  const [requireDefaultCta, setRequireDefaultCta] = useState(false);
  const [requireKeyTakeaways, setRequireKeyTakeaways] = useState(true);
  const [referenceSources, setReferenceSources] = useState("");
  const [authorityDomains, setAuthorityDomains] = useState("");
  const [notice, setNotice] = useState<{ type: "ok" | "err"; msg: string } | null>(null);

  useEffect(() => {
    const data = rulesQuery.data;
    if (!data) return;
    const r = data.rules;
    setToneOfVoice(r.tone_of_voice || "");
    setPronounRules(r.pronoun_rules || "");
    setWritingInstructions(r.writing_instructions || "");
    setMinWords(r.target_word_count_range ? String(r.target_word_count_range[0]) : "");
    setMaxWords(r.target_word_count_range ? String(r.target_word_count_range[1]) : "");
    setMinSources(String(r.min_external_sources ?? 0));
    setForbiddenPhrases((r.forbidden_phrases || []).join("\n"));
    setFormattingRules((r.formatting_rules || []).join("\n"));
    setDefaultCta(r.default_cta_block || "");
    setRequireDefaultCta(Boolean(r.require_default_cta));
    setRequireKeyTakeaways(r.require_key_takeaways !== false);
    setReferenceSources((r.reference_source_urls || []).join("\n"));
    setAuthorityDomains((r.authority_source_domains || []).join("\n"));
  }, [rulesQuery.data]);

  useEffect(() => {
    if (!open) setNotice(null);
  }, [open]);

  const saveMutation = useMutation({
    mutationFn: () => {
      const hasMin = minWords.trim() !== "";
      const hasMax = maxWords.trim() !== "";
      let range: [number, number] | null = null;
      if (hasMin || hasMax) {
        const lo = Number(minWords);
        const hi = Number(maxWords);
        if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo < 100 || hi > 20000 || lo > hi) {
          throw new Error("Khoảng số từ phải thỏa mãn 100 ≤ tối thiểu ≤ tối đa ≤ 20000.");
        }
        range = [Math.round(lo), Math.round(hi)];
      }
      return api.updateWritingRules({
        project_id: effectiveProjectId,
        rules: {
          tone_of_voice: toneOfVoice.trim(),
          pronoun_rules: pronounRules.trim(),
          writing_instructions: writingInstructions.trim(),
          target_word_count_range: range,
          min_external_sources: Math.max(0, Math.min(6, Number(minSources) || 0)),
          forbidden_phrases: splitLines(forbiddenPhrases),
          formatting_rules: splitLines(formattingRules),
          default_cta_block: defaultCta.trim(),
          require_default_cta: requireDefaultCta,
          require_key_takeaways: requireKeyTakeaways,
          reference_source_urls: splitLines(referenceSources),
          authority_source_domains: splitLines(authorityDomains),
        },
      });
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["writing-rules"] });
      if (effectiveProjectId) {
        qc.invalidateQueries({ queryKey: ["project-detail", effectiveProjectId] });
      }
      setNotice({
        type: "ok",
        msg: `Đã lưu rule viết bài vào ${res.file_path} (áp dụng ngay cho các bài viết tiếp theo).`,
      });
    },
    onError: (err: Error) => {
      setNotice({ type: "err", msg: err.message });
    },
  });

  const data = rulesQuery.data;
  const tasks = aiConfigQuery.data?.tasks;
  const writerTask = tasks?.["stage9_section_writer"];
  const editorTask = tasks?.["stage9_editor_polish"];
  const briefTask = tasks?.["stage7_content_brief"];

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Rule Viết bài"
      description={
        data
          ? `Đang áp dụng từ: ${data.file_path}${
              data.scope === "project" && !data.is_project_override
                ? " (đang kế thừa mặc định toàn hệ thống — bấm Lưu sẽ tạo bản riêng cho dự án)"
                : ""
            }`
          : "Xem và chỉnh sửa trực tiếp các quy tắc viết bài, giọng văn, độ dài và nguồn tham khảo."
      }
      maxWidthClass="max-w-3xl"
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Chọn phạm vi rule viết bài"
              value={scopeProjectId}
              onChange={(e) => {
                setScopeProjectId(e.target.value);
                setNotice(null);
              }}
              className="h-8 rounded-lg border border-slate-300 bg-white px-2.5 text-xs font-semibold text-slate-900 focus:border-blue-500 focus:outline-none"
            >
              <option value="__global__">Mặc định toàn hệ thống</option>
              {(projectsQuery.data || []).map((p) => (
                <option key={p.id} value={p.id}>
                  Dự án: {p.name} ({p.slug})
                </option>
              ))}
            </select>
            {data?.scope === "project" && (
              <Badge variant={data.is_project_override ? "info" : "warning"}>
                {data.is_project_override ? "Rule riêng của dự án" : "Đang kế thừa mặc định"}
              </Badge>
            )}
            {data?.file_path && (
              <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-600">
                <FileText className="h-3.5 w-3.5 text-slate-400" />
                {data.file_path}
              </span>
            )}
          </div>
          {onNavigateToSettings && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onNavigateToSettings();
              }}
              className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline"
            >
              <Bot className="h-3.5 w-3.5" />
              Đổi mô hình AI
            </button>
          )}
        </div>

        {(briefTask || writerTask || editorTask) && (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {[
              { label: "Lập dàn ý (Stage 7)", task: briefTask },
              { label: "Viết bài (Stage 9)", task: writerTask },
              { label: "Biên tập (Stage 9)", task: editorTask },
            ].map(
              ({ label, task }) =>
                task && (
                  <div
                    key={label}
                    className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px]"
                  >
                    <p className="text-slate-500">{label}</p>
                    <p className="mt-0.5 truncate font-semibold text-slate-900">
                      {task.provider} · <code>{task.model}</code>
                    </p>
                  </div>
                )
            )}
          </div>
        )}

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
          <div className="py-10 text-center text-xs text-slate-500">Đang tải rule viết bài...</div>
        ) : rulesQuery.isError ? (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
            Không tải được rule viết bài: {rulesQuery.error.message}
          </div>
        ) : (
          <div className="space-y-4">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-800">
                Chỉ dẫn biên tập riêng (ưu tiên cao khi viết &amp; lập dàn ý)
              </label>
              <Textarea
                rows={7}
                maxLength={20000}
                value={writingInstructions}
                onChange={(e) => setWritingInstructions(e.target.value)}
                placeholder="VD: Trả lời trực diện ngay dưới H2 chính; mỗi đoạn không quá 3-4 dòng; ưu tiên bảng so sánh và danh sách có cấu trúc..."
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-800">
                  Giọng văn (Tone of Voice)
                </label>
                <Input
                  value={toneOfVoice}
                  onChange={(e) => setToneOfVoice(e.target.value)}
                  placeholder="VD: Chuyên gia thân thiện, thực chiến, minh bạch dữ liệu..."
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-800">
                  Quy tắc xưng hô
                </label>
                <Input
                  value={pronounRules}
                  onChange={(e) => setPronounRules(e.target.value)}
                  placeholder="VD: Xưng 'chúng tôi', gọi người đọc là 'bạn'"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <label className="text-xs font-medium text-slate-700">
                Số từ tối thiểu
                <Input
                  type="number"
                  min={100}
                  max={20000}
                  className="mt-1"
                  value={minWords}
                  onChange={(e) => setMinWords(e.target.value)}
                  placeholder="Để trống = theo đối thủ"
                />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Số từ tối đa
                <Input
                  type="number"
                  min={100}
                  max={20000}
                  className="mt-1"
                  value={maxWords}
                  onChange={(e) => setMaxWords(e.target.value)}
                  placeholder="Để trống = theo đối thủ"
                />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Số nguồn ngoài tối thiểu
                <Input
                  type="number"
                  min={0}
                  max={6}
                  className="mt-1"
                  value={minSources}
                  onChange={(e) => setMinSources(e.target.value)}
                />
              </label>
            </div>

            <div className="flex flex-wrap gap-4 rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs">
              <label className="flex cursor-pointer items-center gap-2 font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={requireKeyTakeaways}
                  onChange={(e) => setRequireKeyTakeaways(e.target.checked)}
                  className="h-4 w-4 accent-slate-900"
                />
                Bắt buộc hộp ý chính (Key Takeaways)
              </label>
              <label className="flex cursor-pointer items-center gap-2 font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={requireDefaultCta}
                  onChange={(e) => setRequireDefaultCta(e.target.checked)}
                  className="h-4 w-4 accent-slate-900"
                />
                Bắt buộc khối liên hệ cuối bài (CTA)
              </label>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-800">
                  Từ / cụm từ cấm (mỗi dòng 1 cụm)
                </label>
                <Textarea
                  rows={5}
                  value={forbiddenPhrases}
                  onChange={(e) => setForbiddenPhrases(e.target.value)}
                  placeholder={"trong thời đại 4.0\nkhông thể phủ nhận\ntổng kết lại"}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-800">
                  Quy tắc định dạng / trình bày (mỗi dòng 1 quy tắc)
                </label>
                <Textarea
                  rows={5}
                  value={formattingRules}
                  onChange={(e) => setFormattingRules(e.target.value)}
                  placeholder={"Đoạn văn tối đa 3-4 dòng\nIn đậm ý chính và thông số quan trọng"}
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-800">
                Khối liên hệ mặc định cuối bài (CTA)
              </label>
              <Textarea
                rows={3}
                value={defaultCta}
                onChange={(e) => setDefaultCta(e.target.value)}
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-800">
                  Nguồn tham khảo ưu tiên (mỗi dòng 1 URL)
                </label>
                <Textarea
                  rows={4}
                  value={referenceSources}
                  onChange={(e) => setReferenceSources(e.target.value)}
                  placeholder="https://example.gov.vn/..."
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-800">
                  Tên miền nguồn thẩm quyền (mỗi dòng 1 domain)
                </label>
                <Textarea
                  rows={4}
                  value={authorityDomains}
                  onChange={(e) => setAuthorityDomains(e.target.value)}
                  placeholder={"gov.vn\niso.org\nexample.org"}
                />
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
            {saveMutation.isPending ? "Đang lưu..." : "Lưu rule viết bài"}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
