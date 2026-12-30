import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { diagnosticText } from "@/lib/labels";
import { Button } from "@/components/ui/button";
import type { OrchestratorJobRecord } from "@/types/api";

export function JobDiagnostics({ job, onOpenArticle }: {
  job: OrchestratorJobRecord;
  onOpenArticle: (jobId: string) => void;
}) {
  const detail = useQuery({
    queryKey: ["job-diagnostics", job.project_id, job.job_id, job.updated_at],
    queryFn: () => api.getJobDetail(job.job_id),
    staleTime: 60_000,
  });
  const report = detail.data?.qa_report;
  const blockers = [...new Set([
    ...(report?.hard_errors || []),
    ...(report?.unverified_claims || []).map((claim) => claim.reason),
  ])];
  return <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-slate-700">
    <p className="font-semibold text-slate-900">Bài đang dừng ở đâu?</p>
    {detail.isPending && <p className="mt-1">Đang đọc báo cáo kiểm tra...</p>}
    {detail.isError && <p role="alert" className="mt-1 text-rose-700">Không tải được báo cáo: {detail.error.message}</p>}
    {blockers.length > 0 && <ul className="mt-2 list-disc space-y-1 break-words pl-4">
      {blockers.slice(0, 3).map((error, i) => <li key={i}>{diagnosticText(error.replace("[EXTERNAL_SOURCES]", "Nguồn tham khảo:").replace("[CITATION_STYLE]", "Trình bày nguồn:"))}</li>)}
    </ul>}
    <p className="mt-2">Cách xử lý: bổ sung tài liệu hoặc nguồn còn thiếu trong cài đặt dự án, rồi chọn <strong>Tìm nguồn và sửa bài</strong>. Nếu đã tự sửa nội dung, chọn <strong>Kiểm tra lại bản đã lưu</strong>. Để bỏ bản lỗi chạy mới hoàn toàn từ dàn ý, chọn <strong>Viết lại từ đầu</strong>; hoặc chọn <strong>Trả về Chiến lược</strong> để đưa bài về lại Bản đồ chủ đề.</p>
    <p className="mt-1 text-slate-500">Tìm nguồn và sửa bài có thể sử dụng hạn mức AI. Hệ thống lưu lại bản trước khi sửa và kiểm tra nguồn trước khi gọi AI.</p>
    {report && <details className="mt-2">
      <summary className="cursor-pointer font-medium text-blue-700">Xem đầy đủ lỗi và yêu cầu sửa ({report.actionable_revision_notes.length})</summary>
      <p className="mt-2 whitespace-pre-line">{diagnosticText(report.summary_for_human)}</p>
      <ol className="mt-2 list-decimal space-y-2 break-words pl-4">
        {report.actionable_revision_notes.map((note, i) => <li key={i}>{diagnosticText(note)}</li>)}
      </ol>
      {report.soft_warnings.length > 0 && <ul className="mt-2 list-disc space-y-1 break-words pl-4">
        {report.soft_warnings.map((warning, i) => <li key={i}>{diagnosticText(warning)}</li>)}
      </ul>}
    </details>}
    <Button className="mt-2" size="sm" variant="outline" onClick={() => onOpenArticle(job.job_id)}>Mở bài viết và hồ sơ kiểm tra</Button>
  </div>;
}
