import React from "react";
import { api } from "@/lib/api";
import type { SourceImage } from "@/types/api";

export function ReferenceImagePicker({ projectId, images, selected, onChange, disabled }: {
  projectId: string;
  images: SourceImage[];
  selected: string[];
  onChange: (ids: string[]) => void;
  disabled: boolean;
}) {
  const availableIds = new Set(images.map((image) => image.file_id));
  const activeSelection = selected.filter((id) => availableIds.has(id));
  return <details className="mt-2 rounded-lg border border-blue-100 bg-blue-50/40 p-2">
    <summary className="cursor-pointer font-medium text-blue-900">Ảnh thô tham chiếu ({activeSelection.length}/3) · Chọn ít nhất 1 ảnh</summary>
    {!images.length ? <p className="mt-2 text-slate-600">Chọn nguồn Google Drive hoặc thư mục trên máy, rồi đồng bộ trong mục Kho ảnh phía trên hoặc Cài đặt dự án → Kho ảnh.</p> : <>
      <p className="mt-2 text-[11px] text-slate-500">Chọn ảnh đúng chủ đề. AI sẽ xem trực tiếp file ảnh này khi tạo.</p>
      {activeSelection.length !== selected.length && <p className="mt-1 text-[11px] text-amber-700">Một số ảnh tham chiếu cũ không còn trong kho này. Chọn lại ảnh từ nguồn hiện tại.</p>}
      <div className="mt-2 grid max-h-72 grid-cols-2 gap-2 overflow-y-auto">
        {images.map((image) => <label key={image.file_id} className={`cursor-pointer rounded-lg border bg-white p-1.5 ${activeSelection.includes(image.file_id) ? "border-blue-600" : "border-slate-200"}`}>
          <img loading="lazy" src={api.getSourceImageUrl(projectId, image.file_id)} alt={image.name} className="aspect-video w-full object-contain" />
          <span className="mt-1 flex items-start gap-1.5">
            <input type="checkbox" checked={activeSelection.includes(image.file_id)} disabled={disabled || (!activeSelection.includes(image.file_id) && activeSelection.length >= 3)} onChange={(event) => onChange(event.target.checked ? [...activeSelection, image.file_id] : activeSelection.filter((id) => id !== image.file_id))} />
            <span className="break-words text-[10px]">{image.name}</span>
          </span>
          <a className="mt-1 inline-block text-[10px] text-blue-700 underline" href={image.source_url || api.getSourceImageUrl(projectId, image.file_id, true)} target="_blank" rel="noreferrer">{image.source_url ? "Xem ảnh gốc trên Drive" : "Xem ảnh gốc trên máy"}</a>
        </label>)}
      </div>
    </>}
  </details>;
}
