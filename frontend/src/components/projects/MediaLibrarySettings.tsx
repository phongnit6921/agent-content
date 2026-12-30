import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { ModuleResetDialog } from "@/components/projects/ModuleResetDialog";

export function MediaLibrarySettings({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const query = useQuery({ queryKey: ["media-library", projectId], queryFn: () => api.getMediaLibrary(projectId) });
  const [folder, setFolder] = useState("");
  const [sourceType, setSourceType] = useState<"google_drive" | "local">("google_drive");
  const [localFolder, setLocalFolder] = useState("");
  const [count, setCount] = useState(2);
  const [message, setMessage] = useState("");
  const [resetOpen, setResetOpen] = useState(false);
  useEffect(() => {
    setFolder(query.data?.drive_folder_url || "");
    setSourceType(query.data?.source_type || "google_drive");
    setLocalFolder(query.data?.local_folder_path || "");
    setCount(query.data?.illustration_count || 2);
  }, [projectId, query.data?.source_type, query.data?.drive_folder_url, query.data?.local_folder_path, query.data?.illustration_count]);
  useEffect(() => setMessage(""), [projectId]);
  const save = useMutation({
    mutationFn: async (sync: boolean) => {
      await api.saveMediaLibrary(projectId, { source_type: sourceType, drive_folder_url: folder.trim(), local_folder_path: localFolder.trim(), illustration_count: count });
      return sync ? api.syncMediaLibrary(projectId) : api.getMediaLibrary(projectId);
    },
    onSuccess: (data) => {
      qc.setQueryData(["media-library", projectId], data);
      setMessage(data.synced_at ? `Đã lưu. Kho ảnh có ${data.images.length} ảnh; chọn ảnh tham chiếu tại từng ảnh bài viết.` : "Đã lưu cài đặt. Bấm Đồng bộ để đọc danh sách ảnh từ nguồn đã chọn.");
    },
    onError: (error: Error) => { setMessage(error.message); qc.invalidateQueries({ queryKey: ["media-library", projectId] }); },
  });
  const logo = useMutation({
    mutationFn: (file: File) => api.uploadMediaLogo(projectId, file),
    onSuccess: (data) => { qc.setQueryData(["media-library", projectId], data); setMessage("Đã lưu logo gốc để ghép vào ảnh đại diện."); },
    onError: (error: Error) => setMessage(error.message),
  });
  if (query.isLoading) return <p className="text-xs text-slate-500">Đang tải cài đặt kho ảnh...</p>;
  if (query.isError) return <p role="alert" className="text-xs text-red-700">Không tải được kho ảnh: {query.error.message}</p>;
  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 text-xs">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">Kho ảnh thô</h3>
        <p className="mt-1 text-slate-500">Mỗi dự án dùng kho ảnh riêng. AI xem ảnh thô được chọn và dùng làm tham chiếu khi tạo ảnh.</p>
      </div>
      <fieldset disabled={save.isPending || logo.isPending} className="space-y-3">
        <legend className="mb-2 font-medium">Nguồn ảnh</legend>
        <div className="grid grid-cols-2 gap-2">
          {([{ value: "google_drive", label: "Google Drive" }, { value: "local", label: "Thư mục trên máy" }] as const).map((source) => <label key={source.value} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2.5 ${sourceType === source.value ? "border-blue-500 bg-blue-50 text-blue-900" : "border-slate-200"}`}>
            <input type="radio" name={`image-source-${projectId}`} value={source.value} checked={sourceType === source.value} onChange={() => setSourceType(source.value)} />
            {source.label}
          </label>)}
        </div>
      {sourceType === "google_drive" ? <div>
        <label className="mb-1 block font-medium" htmlFor={`drive-folder-${projectId}`}>Liên kết thư mục ảnh thô</label>
        <Input id={`drive-folder-${projectId}`} value={folder} onChange={(event) => setFolder(event.target.value)} placeholder="https://drive.google.com/drive/folders/..." />
        <p className="mt-1 text-[11px] text-slate-500">Đặt quyền “Bất kỳ ai có đường liên kết – Người xem” cho thư mục và ảnh. Hiện hỗ trợ thư mục chia sẻ công khai; mỗi thư mục con dưới 50 mục. Đặt tên ảnh rõ chủ đề để dễ chọn.</p>
      </div> : <div>
        <label className="mb-1 block font-medium" htmlFor={`local-folder-${projectId}`}>Đường dẫn thư mục ảnh trên máy</label>
        <Input id={`local-folder-${projectId}`} value={localFolder} onChange={(event) => setLocalFolder(event.target.value)} placeholder="D:\KhoAnh\DuAn" />
        <p className="mt-1 text-[11px] text-slate-500">Nhập đường dẫn tuyệt đối trên máy đang chạy Trợ lý tối ưu tìm kiếm. Đọc cả thư mục con, hỗ trợ JPG, PNG, WebP và giữ nguyên file gốc.</p>
      </div>}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="mb-1 block font-medium" htmlFor={`illustrations-${projectId}`}>Số ảnh minh họa trong mỗi bài</label>
          <Select id={`illustrations-${projectId}`} value={count} onChange={(event) => setCount(Number(event.target.value))}>
            {[1, 2, 3].map((n) => <option key={n} value={n}>{n} ảnh minh họa + 1 ảnh đại diện</option>)}
          </Select>
          <p className="mt-1 text-[11px] text-slate-500">Áp dụng khi lên kế hoạch ảnh mới. Với bài hiện có, bấm “Lên lại vị trí ảnh”.</p>
        </div>
        <div>
          <p className="mb-1 font-medium">Logo gốc cho ảnh đại diện 1200 × 630</p>
          {query.data?.logo_filename && <img className="mb-2 h-14 max-w-48 object-contain" src={api.getMediaLogoUrl(projectId, query.data.logo_sha256)} alt="Logo gốc của dự án" />}
          <label className="inline-flex cursor-pointer rounded-lg border border-slate-200 px-3 py-2 font-medium">
            {logo.isPending ? "Đang tải logo..." : query.data?.logo_filename ? "Thay logo gốc" : "Tải logo gốc (ưu tiên PNG trong suốt)"}
            <input type="file" className="hidden" accept="image/png,image/jpeg,image/webp" disabled={logo.isPending || save.isPending} onChange={(event) => { const file = event.target.files?.[0]; if (file) logo.mutate(file); event.currentTarget.value = ""; }} />
          </label>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={save.isPending || logo.isPending} onClick={() => save.mutate(false)}>Lưu cài đặt ảnh</Button>
        <Button size="sm" disabled={!(sourceType === "local" ? localFolder.trim() : folder.trim()) || save.isPending || logo.isPending} onClick={() => save.mutate(true)}>{save.isPending ? "Đang đọc kho ảnh..." : "Lưu & Đồng bộ kho ảnh"}</Button>
        <Button
          size="sm"
          variant="outline"
          className="border-rose-200 text-rose-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-800"
          disabled={save.isPending || logo.isPending}
          onClick={() => setResetOpen(true)}
        >
          <Trash2 className="h-3.5 w-3.5" />
          Xóa sạch kho ảnh
        </Button>
        {query.data?.source_type === "google_drive" && query.data.drive_folder_url && <a className="self-center text-blue-700 underline" href={query.data.drive_folder_url} target="_blank" rel="noreferrer">Mở thư mục Drive</a>}
      </div>
      {message && <p role="status" className={save.isError || logo.isError ? "text-red-700" : "text-emerald-700"}>{message}</p>}
      {!!query.data?.images.length && <details>
        <summary className="cursor-pointer font-medium">Xem kho ảnh ({query.data.images.length} ảnh)</summary>
        <div className="mt-3 grid max-h-80 grid-cols-2 gap-3 overflow-y-auto sm:grid-cols-4">
          {query.data.images.map((image) => <div key={image.file_id} className="overflow-hidden rounded-lg border p-1.5">
            <a href={image.source_url || api.getSourceImageUrl(projectId, image.file_id, true)} target="_blank" rel="noreferrer">
              <img loading="lazy" className="aspect-video w-full object-contain" src={api.getSourceImageUrl(projectId, image.file_id)} alt={image.name} />
            </a>
            <div className="mt-1 flex items-center justify-between gap-1">
              <p className="min-w-0 truncate text-[11px]" title={image.name}>{image.name}</p>
              <a
                href={api.getSourceImageUrl(projectId, image.file_id, true, true)}
                download={image.name}
                className="inline-flex shrink-0 items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-medium text-indigo-700 hover:bg-indigo-50"
                title="Tải ảnh nguồn này"
              >
                <Download className="h-3 w-3" />
                Tải
              </a>
            </div>
          </div>)}
        </div>
      </details>}
      <ModuleResetDialog
        open={resetOpen}
        onClose={() => setResetOpen(false)}
        projectId={projectId}
        moduleId="media_library"
        onResetSuccess={(res) => setMessage(res.message)}
      />
    </div>
  );
}
