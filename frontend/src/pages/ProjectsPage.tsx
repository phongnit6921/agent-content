import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  BookOpen,
  CheckCircle2,
  ExternalLink,
  Globe,
  Plus,
  RotateCcw,
  Settings2,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ProjectFormDialog } from "@/components/projects/ProjectFormDialog";
import { api } from "@/lib/api";
import { cn, formatUsd } from "@/lib/utils";

interface ProjectsPageProps {
  selectedProjectId?: string | null;
  onOpenProject: (projectId: string) => void;
  onProjectDeleted: (projectId: string) => void;
}

export function ProjectsPage({
  selectedProjectId,
  onOpenProject,
  onProjectDeleted,
}: ProjectsPageProps) {
  const qc = useQueryClient();
  const [includeArchived, setIncludeArchived] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects", includeArchived],
    queryFn: () => api.listProjects(includeArchived),
  });

  const archiveMutation = useMutation({
    mutationFn: (projectId: string) => api.deleteProject(projectId, { hard: false }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const restoreMutation = useMutation({
    mutationFn: (projectId: string) => api.updateProject(projectId, { status: "active" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const projects = projectsQuery.data || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-slate-900">
            Quản lý các dự án website
          </h1>
          <p className="text-xs text-slate-500">
            Mỗi dự án quản lý một website độc lập với dữ liệu, thông tin kết nối, giọng văn và kho tài liệu riêng.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 shadow-2xs transition hover:border-slate-300">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
              className="rounded border-slate-300 accent-indigo-600"
            />
            Hiện dự án đã lưu trữ
          </label>
          <Button
            size="sm"
            onClick={() => {
              setEditingId(null);
              setDialogOpen(true);
            }}
          >
            <Plus className="h-4 w-4" />
            Thêm dự án mới
          </Button>
        </div>
      </div>

      {projectsQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3 animate-pulse">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-52 rounded-2xl border border-slate-200/80 bg-white" />
          ))}
        </div>
      ) : projects.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-500">
              <Globe className="h-6 w-6" />
            </div>
            <p className="text-sm font-semibold text-slate-800">Chưa có dự án nào</p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Tạo dự án mới để khởi tạo không gian cô lập cùng kết nối Google Search Console, GA4 và WordPress riêng biệt.
            </p>
            <Button
              size="sm"
              className="mt-4"
              onClick={() => {
                setEditingId(null);
                setDialogOpen(true);
              }}
            >
              <Plus className="h-4 w-4" />
              Tạo dự án ngay
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {projects.map((p) => {
            const isSelected = selectedProjectId === p.id;
            return (
              <Card
                key={p.id}
                className={cn(
                  "flex flex-col justify-between transition-all hover:shadow-card-hover",
                  isSelected && "border-indigo-400 bg-indigo-50/15 ring-1 ring-indigo-200"
                )}
              >
                <CardHeader className="pb-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <CardTitle className="truncate text-base">{p.name}</CardTitle>
                        {isSelected && (
                          <Badge variant="info" className="text-[10px]">
                            <CheckCircle2 className="h-3 w-3" />
                            Đang chọn
                          </Badge>
                        )}
                      </div>
                      <CardDescription className="mt-0.5 truncate">{p.domain}</CardDescription>
                    </div>
                    <Badge variant={p.status === "active" ? "success" : "secondary"}>
                      {p.status === "active" ? "Hoạt động" : "Lưu trữ"}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-100 bg-slate-50/80 p-3 text-xs">
                    <div>
                      <p className="text-[11px] text-slate-500">Mã dự án / Thị trường</p>
                      <p className="mt-0.5 truncate font-semibold text-slate-800">
                        {p.slug} · {p.language.toUpperCase()}/{p.country_code}
                      </p>
                    </div>
                    <div>
                      <p className="text-[11px] text-slate-500">Ngân sách hôm nay</p>
                      <p className="mt-0.5 font-semibold text-slate-800">
                        {formatUsd(p.daily_spend_usd)} / {formatUsd(p.daily_budget_limit_usd)}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5 text-slate-600">
                      <BookOpen className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                      <span>{p.knowledge_base_count} tài liệu nội bộ</span>
                    </div>
                    <div className="flex items-center justify-end gap-1.5">
                      <span
                        className={cn(
                          "h-2 w-2 shrink-0 rounded-full",
                          p.connectors_ok ? "bg-emerald-500" : "bg-amber-400"
                        )}
                      />
                      <span className="truncate text-slate-600">
                        {p.connectors_ok ? "Đã kết nối dịch vụ" : "Chưa kết nối"}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant={isSelected ? "secondary" : "default"}
                      className="flex-1"
                      onClick={() => onOpenProject(p.id)}
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      {isSelected ? "Xem tổng quan" : "Mở dự án"}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        setEditingId(p.id);
                        setDialogOpen(true);
                      }}
                    >
                      <Settings2 className="h-3.5 w-3.5" />
                      Cài đặt
                    </Button>
                    {p.status === "active" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        title="Lưu trữ tạm thời dự án này"
                        disabled={archiveMutation.isPending}
                        onClick={() => {
                          if (window.confirm(`Lưu trữ tạm thời dự án "${p.name}"? Bạn có thể khôi phục lại bất cứ lúc nào.`)) {
                            archiveMutation.mutate(p.id);
                          }
                        }}
                      >
                        <Archive className="h-3.5 w-3.5 text-slate-500" />
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        title="Khôi phục dự án"
                        disabled={restoreMutation.isPending}
                        onClick={() => restoreMutation.mutate(p.id)}
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      <ProjectFormDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        editingProjectId={editingId}
        onDeleted={onProjectDeleted}
      />
    </div>
  );
}
