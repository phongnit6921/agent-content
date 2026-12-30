import React, { useState } from "react";
import { Download, FileDown, FileText, Images, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface ArticleExportButtonsProps {
  jobId: string | null | undefined;
  hasContent?: boolean;
  imageCount?: number;
  compact?: boolean;
  className?: string;
  onError?: (message: string) => void;
  onSuccess?: (message: string) => void;
}

type BusyKind = "docx" | "pdf" | "images" | null;

export function ArticleExportButtons({
  jobId,
  hasContent = true,
  imageCount = 0,
  compact = false,
  className,
  onError,
  onSuccess,
}: ArticleExportButtonsProps) {
  const [busy, setBusy] = useState<BusyKind>(null);
  const [localError, setLocalError] = useState<string | null>(null);

  if (!jobId) return null;

  const handleExport = async (kind: "docx" | "pdf" | "images") => {
    setBusy(kind);
    setLocalError(null);
    try {
      let filename = "";
      if (kind === "images") {
        filename = await api.downloadAllArticleMedia(jobId, "original");
      } else {
        filename = await api.downloadArticleExport(jobId, kind, true);
      }
      onSuccess?.(`Đã tải xuống ${filename}`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Không thể tải tệp xuống.";
      if (onError) {
        onError(msg);
      } else {
        setLocalError(msg);
      }
    } finally {
      setBusy(null);
    }
  };

  const btnSizeClass = compact ? "h-7 px-2 text-[11px]" : "h-8 px-2.5 text-xs";

  return (
    <div className={cn("inline-flex flex-wrap items-center gap-1.5", className)}>
      {hasContent && (
        <>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className={cn(btnSizeClass, "bg-white")}
            disabled={busy !== null}
            title="Tải bài viết định dạng Word (.docx) ở trạng thái hiện tại"
            onClick={() => handleExport("docx")}
          >
            {busy === "docx" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <FileText className="h-3.5 w-3.5 text-blue-600" />
            )}
            {compact ? "DOCX" : "Tải DOCX"}
          </Button>

          <Button
            type="button"
            size="sm"
            variant="outline"
            className={cn(btnSizeClass, "bg-white")}
            disabled={busy !== null}
            title="Tải bài viết định dạng PDF (.pdf) ở trạng thái hiện tại"
            onClick={() => handleExport("pdf")}
          >
            {busy === "pdf" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <FileDown className="h-3.5 w-3.5 text-rose-600" />
            )}
            {compact ? "PDF" : "Tải PDF"}
          </Button>
        </>
      )}

      {imageCount > 0 && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          className={cn(btnSizeClass, "bg-white")}
          disabled={busy !== null}
          title={`Tải toàn bộ ${imageCount} ảnh của bài viết dưới dạng file .zip`}
          onClick={() => handleExport("images")}
        >
          {busy === "images" ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : compact ? (
            <Download className="h-3.5 w-3.5 text-violet-600" />
          ) : (
            <Images className="h-3.5 w-3.5 text-violet-600" />
          )}
          {compact ? `Ảnh (${imageCount})` : `Tải tất cả ảnh (${imageCount})`}
        </Button>
      )}

      {localError && (
        <span className="text-[11px] font-medium text-rose-600" role="alert">
          {localError}
        </span>
      )}
    </div>
  );
}
