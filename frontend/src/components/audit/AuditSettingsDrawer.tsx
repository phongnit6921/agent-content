import { useEffect, useState } from "react";
import { ChevronDown, Plus, Save, Sparkles, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import type { SiteProfilePreset, WebsiteAuditOptions } from "@/types/api";

export function AuditSettingsDrawer({
  open,
  options,
  siteProfiles,
  saving,
  onClose,
  onSave,
}: {
  open: boolean;
  options: WebsiteAuditOptions;
  siteProfiles: SiteProfilePreset[];
  saving: boolean;
  onClose: () => void;
  onSave: (next: WebsiteAuditOptions) => void;
}) {
  const [draft, setDraft] = useState<WebsiteAuditOptions>(options);
  const [seedsText, setSeedsText] = useState(options.seed_urls.join("\n"));
  const [moneyText, setMoneyText] = useState((options.money_page_patterns || []).join("\n"));

  useEffect(() => {
    if (open) {
      setDraft(options);
      setSeedsText(options.seed_urls.join("\n"));
      setMoneyText((options.money_page_patterns || []).join("\n"));
    }
  }, [open, options]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  function applyProfile(profile: SiteProfilePreset) {
    setDraft((prev) => ({
      ...prev,
      ...profile.recommended_options,
      site_profile: profile.id,
      indexation_rules: profile.indexation_rules.map((r) => ({ ...r })),
    }));
  }

  function updateRule(idx: number, patch: Partial<{ pattern: string; expected: "index" | "exclude" | "unknown" }>) {
    setDraft((prev) => ({
      ...prev,
      indexation_rules: prev.indexation_rules.map((r, i) => (i === idx ? { ...r, ...patch } : r)),
    }));
  }

  function addRule() {
    setDraft((prev) => ({
      ...prev,
      indexation_rules: [...prev.indexation_rules, { pattern: "/tim-kiem/*", expected: "exclude" }],
    }));
  }

  function removeRule(idx: number) {
    setDraft((prev) => ({
      ...prev,
      indexation_rules: prev.indexation_rules.filter((_, i) => i !== idx),
    }));
  }

  function handleSave() {
    const cleanedRules = draft.indexation_rules
      .map((r) => ({ ...r, pattern: r.pattern.trim() }))
      .filter((r) => Boolean(r.pattern));
    const seed_urls = seedsText
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
    const money_page_patterns = moneyText
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
    onSave({ ...draft, indexation_rules: cleanedRules, seed_urls, money_page_patterns });
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="Cấu hình Audit"
      onClick={onClose}
    >
      <div
        className="flex h-full w-full max-w-xl flex-col bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h3 className="text-base font-semibold text-slate-900">Cấu hình Audit Website</h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Chọn hồ sơ CMS, danh sách trang tiền ưu tiên và các hạng mục cần kiểm tra.
            </p>
          </div>
          <Button aria-label="Đóng" variant="ghost" size="sm" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          {/* 1. Site Profile */}
          {siteProfiles.length > 0 && (
            <section className="space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                Loại Website (Tự động tối ưu quy tắc)
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {siteProfiles.map((p) => {
                  const active = (draft.site_profile || "custom") === p.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => applyProfile(p)}
                      className={`rounded-xl border p-3 text-left transition ${
                        active
                          ? "border-indigo-500 bg-indigo-50/70 ring-1 ring-indigo-500"
                          : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                      }`}
                    >
                      <p className="text-xs font-semibold text-slate-900">{p.label}</p>
                      <p className="mt-0.5 text-[11px] leading-4 text-slate-500">{p.description}</p>
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {/* 2. Money Pages */}
          <section className="space-y-1.5">
            <label className="block space-y-1 text-xs">
              <span className="font-semibold text-slate-900">Trang tiền ưu tiên (Money Pages · P0)</span>
              <span className="block text-[11px] text-slate-500">
                Mỗi dòng 1 mẫu đường dẫn (hỗ trợ <code>*</code>). Các lỗi trên nhóm này sẽ được ưu tiên cảnh báo cao nhất.
              </span>
              <Textarea
                rows={3}
                value={moneyText}
                onChange={(e) => setMoneyText(e.target.value)}
                placeholder={"/nganh-hoc/*\n/tuyen-sinh*\n/dich-vu/*"}
              />
            </label>
          </section>

          {/* 3. Basic Scope & Core Checks */}
          <section className="space-y-3">
            <h4 className="text-xs font-semibold text-slate-900">Phạm vi &amp; Hạng mục kiểm tra</h4>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block space-y-1 text-xs text-slate-700">
                <span>Số URL tối đa cần quét</span>
                <Input
                  type="number"
                  min={1}
                  max={20000}
                  value={Number(draft.max_urls ?? 5000)}
                  onChange={(e) => setDraft({ ...draft, max_urls: Number(e.target.value) })}
                />
              </label>
              <label className="block space-y-1 text-xs text-slate-700">
                <span>Kỳ dữ liệu GSC / GA4 (ngày)</span>
                <Input
                  type="number"
                  min={1}
                  max={480}
                  value={Number(draft.source_window_days ?? 90)}
                  onChange={(e) => setDraft({ ...draft, source_window_days: Number(e.target.value) })}
                />
              </label>
            </div>

            <div className="grid gap-2.5 rounded-xl border border-slate-200 bg-slate-50 p-3.5 sm:grid-cols-2">
              {(
                [
                  ["collect_connected_sources", "Đồng bộ GSC, GA4 & WordPress"],
                  ["with_media_audit", "Audit ảnh sâu (WebP, dung lượng, 404)"],
                  ["with_asset_waterfall", "Đo tốc độ & Asset Waterfall"],
                  ["with_external_links_audit", "Kiểm tra liên kết nội & ngoại bộ"],
                  ["with_wp_forensics", "Kiểm tra WordPress & Sitemap"],
                  ["with_security_hygiene", "Bảo mật (DNS, 404, ?s=, xmlrpc)"],
                  ["with_geo", "Phân tích GEO & AI Bot"],
                  ["with_cwv", "Đo thêm PageSpeed / CrUX"],
                ] as const
              ).map(([key, name]) => (
                <label key={key} className="flex cursor-pointer items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={Boolean(draft[key] ?? true)}
                    onChange={(e) => setDraft({ ...draft, [key]: e.target.checked })}
                  />
                  {name}
                </label>
              ))}
            </div>
          </section>

          {/* 4. Advanced Settings (Collapsed by default so UI stays clean) */}
          <details className="group rounded-xl border border-slate-200 bg-slate-50/50">
            <summary className="flex cursor-pointer items-center justify-between px-4 py-3 text-xs font-semibold text-slate-700">
              <span>Tùy chỉnh nâng cao (Tốc độ quét, mẫu đo, quy tắc loại trừ)</span>
              <ChevronDown className="h-4 w-4 text-slate-400 transition group-open:rotate-180" />
            </summary>
            <div className="space-y-4 border-t border-slate-200 p-4 text-xs">
              <label className="flex cursor-pointer items-start gap-2">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={draft.filter_noise_params ?? true}
                  onChange={(e) => setDraft({ ...draft, filter_noise_params: e.target.checked })}
                />
                <span className="text-slate-700">
                  <strong>Lọc tham số rác tự động</strong> (<code>utm_*</code>, <code>fbclid</code>, <code>zarsrc</code>, preview…)
                </span>
              </label>

              <div className="grid gap-3 sm:grid-cols-2">
                {(
                  [
                    ["request_delay_seconds", "Độ trễ mỗi request (giây)", 0, 10, 0.1],
                    ["max_media_sample", "Mẫu ảnh đo dung lượng", 0, 500, 10],
                    ["max_external_links_check", "Mẫu link ngoại bộ kiểm tra", 0, 2000, 10],
                    ["max_waterfall_templates", "Mẫu trang đo Waterfall", 0, 10, 1],
                    ["max_render_urls", "Mẫu Render DOM", 0, 50, 1],
                    ["max_inspection_urls", "Mẫu Google Inspection", 0, 100, 1],
                  ] as const
                ).map(([key, name, min, max, step]) => (
                  <label key={key} className="block space-y-1 text-slate-700">
                    <span>{name}</span>
                    <Input
                      type="number"
                      min={min}
                      max={max}
                      step={step}
                      value={Number(draft[key] ?? 0)}
                      onChange={(e) => setDraft({ ...draft, [key]: Number(e.target.value) })}
                    />
                  </label>
                ))}
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-800">Quy tắc loại trừ / ép index</span>
                  <Button size="sm" variant="outline" onClick={addRule}>
                    <Plus className="h-3.5 w-3.5" />
                    Thêm
                  </Button>
                </div>
                {draft.indexation_rules.map((r, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <Select
                      className="w-32 shrink-0"
                      value={r.expected}
                      onChange={(e) =>
                        updateRule(idx, { expected: e.target.value as "index" | "exclude" | "unknown" })
                      }
                    >
                      <option value="exclude">Loại trừ</option>
                      <option value="index">Cần index</option>
                    </Select>
                    <Input
                      placeholder="/tim-kiem/*"
                      value={r.pattern}
                      onChange={(e) => updateRule(idx, { pattern: e.target.value })}
                    />
                    <Button aria-label="Xóa" size="sm" variant="ghost" onClick={() => removeRule(idx)}>
                      <Trash2 className="h-3.5 w-3.5 text-slate-400 hover:text-rose-600" />
                    </Button>
                  </div>
                ))}
              </div>

              <label className="block space-y-1 text-slate-700">
                <span>URL bổ sung cần ưu tiên kiểm tra (mỗi dòng 1 URL)</span>
                <Textarea
                  rows={2}
                  value={seedsText}
                  onChange={(e) => setSeedsText(e.target.value)}
                  placeholder="https://example.com/trang-dich-vu/"
                />
              </label>
            </div>
          </details>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-6 py-3.5">
          <Button size="sm" variant="outline" onClick={onClose}>
            Hủy
          </Button>
          <Button size="sm" disabled={saving} onClick={handleSave}>
            <Save className="h-3.5 w-3.5" />
            {saving ? "Đang lưu…" : "Lưu cấu hình"}
          </Button>
        </div>
      </div>
    </div>
  );
}
