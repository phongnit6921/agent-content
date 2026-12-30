import { useState } from "react";
import { Eye, History, Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import type { MonitoringLatestResponse, WebsiteAuditArtifact } from "@/types/api";
import { AuditExplorerTab, type ExplorerSection } from "./AuditExplorerTab";

export type RawDataSection = ExplorerSection | "changelog_comp";

export function AuditDataExplorerTab({
  projectId,
  runId,
  result,
  monitoringData,
  creatingLog,
  onCreateChangeLog,
  onQuickAction,
  onOpenUrl,
}: {
  projectId: string;
  runId: string;
  result?: WebsiteAuditArtifact | null;
  monitoringData?: MonitoringLatestResponse;
  creatingLog: boolean;
  onCreateChangeLog: (body: { url: string; action_type: "NEW" | "REFRESH" | "MERGE"; notes?: string }) => void;
  onQuickAction: (payload: { url: string; action: "NEW_COMPETITOR_GAP"; keyword?: string }) => void;
  onOpenUrl: (url: string) => void;
}) {
  const [section, setSection] = useState<RawDataSection>("urls");
  const [newLogUrl, setNewLogUrl] = useState("");
  const [newLogAction, setNewLogAction] = useState<"NEW" | "REFRESH" | "MERGE">("REFRESH");
  const [newLogNotes, setNewLogNotes] = useState("");

  const changeEntries = monitoringData?.change_log?.entries || [];
  const compDiffs = monitoringData?.competitor_diffs || [];

  function handleLogSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!newLogUrl.trim()) return;
    onCreateChangeLog({ url: newLogUrl.trim(), action_type: newLogAction, notes: newLogNotes.trim() });
    setNewLogUrl("");
    setNewLogNotes("");
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-slate-500">
          Tra cứu dữ liệu kỹ thuật chi tiết từng URL, hình ảnh, Asset Waterfall, liên kết nội/ngoại bộ, hạ tầng máy chủ &amp; Change Log.
        </p>
        <Button
          size="sm"
          variant={section === "changelog_comp" ? "default" : "outline"}
          onClick={() => setSection(section === "changelog_comp" ? "urls" : "changelog_comp")}
        >
          <History className="h-3.5 w-3.5" />
          {section === "changelog_comp" ? "Quay lại bảng kỹ thuật" : `Change Log & Đối thủ (${changeEntries.length})`}
        </Button>
      </div>

      {section !== "changelog_comp" ? (
        <AuditExplorerTab
          projectId={projectId}
          runId={runId}
          result={result}
          section={section}
          onSectionChange={(s) => setSection(s)}
          onOpenUrl={onOpenUrl}
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* Change Log */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <History className="h-4 w-4 text-indigo-600" />
                Change Log theo dõi tác động 14 / 30 / 60 ngày ({changeEntries.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <form onSubmit={handleLogSubmit} className="grid gap-2 sm:grid-cols-12">
                <Input
                  className="sm:col-span-6"
                  placeholder="https://domain/bai-da-sua/"
                  value={newLogUrl}
                  onChange={(e) => setNewLogUrl(e.target.value)}
                />
                <Select className="sm:col-span-3" value={newLogAction} onChange={(e) => setNewLogAction(e.target.value as "NEW" | "REFRESH" | "MERGE")}>
                  <option value="REFRESH">Làm mới</option>
                  <option value="NEW">Đăng mới</option>
                  <option value="MERGE">Gộp 301</option>
                </Select>
                <Button type="submit" size="sm" className="sm:col-span-3" disabled={creatingLog}>
                  <Plus className="h-3.5 w-3.5" /> Ghi mốc
                </Button>
                <Input
                  className="sm:col-span-12"
                  placeholder="Ghi chú thay đổi (vd: Sửa 301 + bổ sung bảng giá 2026)..."
                  value={newLogNotes}
                  onChange={(e) => setNewLogNotes(e.target.value)}
                />
              </form>

              {changeEntries.length === 0 ? (
                <p className="py-6 text-center text-xs text-slate-500">Chưa có mốc Change Log nào được ghi nhận.</p>
              ) : (
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {changeEntries.map((entry) => (
                    <div key={entry.entry_id} className="rounded-xl border border-slate-200 p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <Badge variant="outline">{entry.action_type}</Badge>
                        <span className="text-[11px] text-slate-500">{entry.deployed_date}</span>
                      </div>
                      <button type="button" onClick={() => onOpenUrl(entry.url)} className="mt-1 block truncate font-medium text-indigo-700 hover:underline">
                        {entry.url}
                      </button>
                      {entry.notes && <p className="mt-1 text-[11px] text-slate-600">{entry.notes}</p>}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Competitor Radar */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Eye className="h-4 w-4 text-indigo-600" />
                Radar Đối thủ (Sitemap Diff)
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {compDiffs.length === 0 ? (
                <p className="py-8 text-center text-xs text-slate-500">
                  Chưa có dữ liệu Radar đối thủ. Thêm tên miền đối thủ trong Cài đặt dự án để theo dõi bài mới của họ.
                </p>
              ) : (
                compDiffs.map((d) => (
                  <div key={d.competitor_domain} className="rounded-xl border border-slate-200 p-3 text-xs space-y-2">
                    <div className="flex items-center justify-between">
                      <strong className="text-slate-900">{d.competitor_domain}</strong>
                      <Badge variant="info">+{d.new_urls_detected.length} bài mới</Badge>
                    </div>
                    {d.new_urls_detected.slice(0, 8).map((u) => (
                      <div key={u} className="flex items-center justify-between gap-2 text-[11px]">
                        <span className="truncate text-slate-700">{u}</span>
                        <Button size="sm" variant="ghost" className="h-6 text-[11px]" onClick={() => onQuickAction({ url: u, action: "NEW_COMPETITOR_GAP" })}>
                          Viết đối ứng
                        </Button>
                      </div>
                    ))}
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
