import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  BookOpenCheck,
  Bot,
  CalendarClock,
  Check,
  CheckCircle2,
  ChevronDown,
  FilePenLine,
  FolderKanban,
  Globe,
  Image as ImageIcon,
  LayoutDashboard,
  Link2,
  Map,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Rocket,
  Search,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn, formatCompactNumber, formatUsd } from "@/lib/utils";
import type { ProjectListItem } from "@/types/api";
import { routeHref, type NavSection } from "@/lib/navigation";
export type { NavSection } from "@/lib/navigation";

interface AppShellProps {
  activeNav: NavSection;
  onNavigate: (nav: NavSection) => void;
  projects: ProjectListItem[];
  selectedProjectId: string | null; // null = "Toàn hệ thống"
  onSelectProject: (projectId: string | null) => void;
  onOpenCreateProject: () => void;
  onOpenCreateJob: () => void;
  pendingApprovalsCount: number;
  pendingLinksCount?: number;
  pendingMediaCount: number;
  readyPublishCount?: number;
  todaySpendUsd: number;
  todayAiTokens: number;
  todayBudgetLimitUsd: number;
  apiHealthy: boolean;
  aiMode: string;
  children: React.ReactNode;
}

interface NavGroup {
  title: string;
  items: {
    id: NavSection;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    badge?: number;
  }[];
}

const NAV_META: Record<NavSection, { module: string; title: string }> = {
  dashboard: { module: "Nền tảng", title: "Tổng quan" },
  projects: { module: "Nền tảng", title: "Dự án & Cài đặt" },
  knowledge: { module: "Nền tảng", title: "Kho tri thức & Quy tắc" },
  strategy: { module: "Module 1", title: "Chiến lược & Bản đồ chủ đề" },
  writing: { module: "Module 2", title: "Viết bài" },
  approvals: { module: "Module 2", title: "1. Duyệt nội dung" },
  "internal-links": { module: "Module 2", title: "2. Liên kết nội bộ" },
  media: { module: "Module 2", title: "3. Tạo & Duyệt ảnh" },
  audit: { module: "Module 2", title: "4. Hoàn thiện & Xuất bản" },
  monitoring: { module: "Module 3", title: "Audit Kỹ thuật & Giám sát" },
  automations: { module: "Hệ thống", title: "Tự động hóa hàng ngày" },
  "ai-jobs": { module: "Hệ thống", title: "Cài đặt AI & Định tuyến" },
};

export function AppShell({
  activeNav,
  onNavigate,
  projects,
  selectedProjectId,
  onSelectProject,
  onOpenCreateProject,
  onOpenCreateJob,
  pendingApprovalsCount,
  pendingLinksCount = 0,
  pendingMediaCount,
  readyPublishCount = 0,
  todaySpendUsd,
  todayAiTokens,
  todayBudgetLimitUsd,
  apiHealthy,
  aiMode,
  children,
}: AppShellProps) {
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [switcherQuery, setSwitcherQuery] = useState("");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const switcherRef = useRef<HTMLDivElement>(null);

  const selectedProject = projects.find((p) => p.id === selectedProjectId) || null;
  const currentMeta = NAV_META[activeNav];

  // Close project switcher on click outside or Escape
  useEffect(() => {
    if (!switcherOpen) return;
    const handleMouseDown = (e: MouseEvent) => {
      if (switcherRef.current && !switcherRef.current.contains(e.target as Node)) {
        setSwitcherOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSwitcherOpen(false);
    };
    document.addEventListener("mousedown", handleMouseDown);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleMouseDown);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [switcherOpen]);

  // Close mobile drawer on route change or Escape
  useEffect(() => {
    setMobileMenuOpen(false);
  }, [activeNav, selectedProjectId]);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileMenuOpen(false);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileMenuOpen]);

  const navGroups: NavGroup[] = [
    {
      title: "Quản trị & Nền tảng",
      items: [
        { id: "dashboard", label: "Tổng quan", icon: LayoutDashboard },
        { id: "projects", label: "Dự án & Cài đặt", icon: FolderKanban },
        { id: "knowledge", label: "Kho tri thức & Quy tắc", icon: BookOpenCheck },
      ],
    },
    {
      title: "Module 1 · Chiến lược",
      items: [{ id: "strategy", label: "Chiến lược & Topical Map", icon: Map }],
    },
    {
      title: "Module 2 · Sản xuất nội dung",
      items: [
        { id: "writing", label: "Viết bài", icon: FilePenLine },
        {
          id: "approvals",
          label: "1. Duyệt nội dung",
          icon: CheckCircle2,
          badge: pendingApprovalsCount,
        },
        {
          id: "internal-links",
          label: "2. Liên kết nội bộ",
          icon: Link2,
          badge: pendingLinksCount,
        },
        {
          id: "media",
          label: "3. Tạo & Duyệt ảnh",
          icon: ImageIcon,
          badge: pendingMediaCount,
        },
        {
          id: "audit",
          label: "4. Hoàn thiện & Xuất bản",
          icon: Rocket,
          badge: readyPublishCount,
        },
      ],
    },
    {
      title: "Module 3 · Giám sát & Hệ thống",
      items: [
        { id: "monitoring", label: "Audit Kỹ thuật & Giám sát", icon: ShieldAlert },
        { id: "automations", label: "Tự động hóa hàng ngày", icon: CalendarClock },
        { id: "ai-jobs", label: "Cài đặt AI", icon: Bot },
      ],
    },
  ];

  const budgetRatio =
    todayBudgetLimitUsd > 0 ? Math.min(100, (todaySpendUsd / todayBudgetLimitUsd) * 100) : 0;

  const filteredProjects = switcherQuery.trim()
    ? projects.filter((p) => {
        const q = switcherQuery.trim().toLowerCase();
        return (
          p.name.toLowerCase().includes(q) ||
          p.domain.toLowerCase().includes(q) ||
          p.slug.toLowerCase().includes(q)
        );
      })
    : projects;

  const renderSidebarContent = (collapsed: boolean) => (
    <>
      {/* Brand Header */}
      <div
        className={cn(
          "flex h-14 shrink-0 items-center border-b border-slate-100",
          collapsed ? "justify-center px-2" : "justify-between px-4"
        )}
      >
        <div className={cn("flex min-w-0 items-center gap-2.5", collapsed && "justify-center")}>
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-sm shadow-indigo-600/25">
            <Sparkles className="h-4 w-4" />
          </div>
          {!collapsed && (
            <div className="min-w-0">
              <p className="truncate text-[13.5px] font-bold tracking-tight text-slate-900">
                SEO Agent Studio
              </p>
              <p className="truncate text-[10.5px] text-slate-500">
                Dual-AI · Gemini &amp; Codex
              </p>
            </div>
          )}
        </div>
        {mobileMenuOpen && (
          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 lg:hidden"
            aria-label="Đóng menu"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Project Switcher Dropdown */}
      <div
        ref={!mobileMenuOpen ? switcherRef : undefined}
        className={cn("relative border-b border-slate-100", collapsed ? "p-2" : "p-3")}
      >
        <button
          type="button"
          onClick={() => {
            setSwitcherOpen((v) => !v);
            setSwitcherQuery("");
          }}
          title={
            selectedProject
              ? `Dự án: ${selectedProject.name} (${selectedProject.domain})`
              : "Toàn hệ thống — Bấm để chọn dự án"
          }
          className={cn(
            "flex w-full items-center rounded-xl border border-slate-200/90 bg-slate-50/75 text-left text-sm transition hover:border-indigo-300 hover:bg-indigo-50/40",
            collapsed ? "justify-center p-2" : "justify-between px-2.5 py-2"
          )}
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <div
              className={cn(
                "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg",
                selectedProject
                  ? "bg-indigo-600 text-white shadow-2xs"
                  : "bg-indigo-100/80 text-indigo-600"
              )}
            >
              <Globe className="h-3.5 w-3.5" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <p className="truncate text-xs font-semibold text-slate-900">
                  {selectedProject ? selectedProject.name : "Toàn hệ thống"}
                </p>
                <p className="truncate text-[10.5px] text-slate-500">
                  {selectedProject
                    ? selectedProject.domain.replace(/^https?:\/\//, "")
                    : `${projects.length} dự án hoạt động`}
                </p>
              </div>
            )}
          </div>
          {!collapsed && (
            <ChevronDown
              className={cn(
                "h-4 w-4 shrink-0 text-slate-400 transition-transform duration-150",
                switcherOpen && "rotate-180 text-indigo-600"
              )}
            />
          )}
        </button>

        {switcherOpen && (
          <div
            className={cn(
              "absolute z-50 rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xl shadow-slate-900/12 animate-scale-in",
              collapsed ? "left-full top-2 ml-2 w-64" : "left-3 right-3 top-[64px]"
            )}
          >
            {projects.length >= 5 && (
              <div className="relative mb-1.5 px-1 pt-0.5">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
                <input
                  type="text"
                  value={switcherQuery}
                  onChange={(e) => setSwitcherQuery(e.target.value)}
                  placeholder="Tìm dự án..."
                  className="h-7 w-full rounded-lg border border-slate-200 bg-slate-50 pl-7 pr-2 text-xs text-slate-800 placeholder:text-slate-400 focus:border-indigo-400 focus:bg-white focus:outline-none"
                />
              </div>
            )}

            <button
              type="button"
              onClick={() => {
                onSelectProject(null);
                setSwitcherOpen(false);
              }}
              className={cn(
                "flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-left text-xs font-medium transition",
                selectedProjectId === null
                  ? "bg-indigo-50 text-indigo-700 font-semibold"
                  : "text-slate-700 hover:bg-slate-50"
              )}
            >
              <span className="flex items-center gap-2">
                {selectedProjectId === null && <Check className="h-3.5 w-3.5 text-indigo-600" />}
                Toàn hệ thống
              </span>
              <Badge variant="secondary">{projects.length}</Badge>
            </button>

            {filteredProjects.length > 0 && (
              <div className="my-1.5 border-t border-slate-100 pt-1">
                <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Dự án website
                </p>
                <div className="max-h-56 space-y-0.5 overflow-y-auto">
                  {filteredProjects.map((p) => {
                    const isCurrent = selectedProjectId === p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => {
                          onSelectProject(p.id);
                          setSwitcherOpen(false);
                        }}
                        className={cn(
                          "flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-left text-xs transition",
                          isCurrent
                            ? "bg-indigo-50 font-semibold text-indigo-700"
                            : "text-slate-700 hover:bg-slate-50"
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-1.5">
                          {isCurrent && (
                            <Check className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                          )}
                          <span className="truncate">{p.name}</span>
                        </span>
                        {p.pending_approvals_count > 0 && (
                          <Badge variant="warning" className="px-1.5 py-0 text-[10px]">
                            {p.pending_approvals_count}
                          </Badge>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="mt-1 border-t border-slate-100 pt-1.5">
              <button
                type="button"
                onClick={() => {
                  setSwitcherOpen(false);
                  onOpenCreateProject();
                }}
                className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-xs font-semibold text-indigo-600 transition hover:bg-indigo-50"
              >
                <Plus className="h-3.5 w-3.5" />
                Thêm dự án mới
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Grouped Navigation */}
      <nav
        aria-label="Điều hướng chính"
        className={cn("flex-1 space-y-4 overflow-y-auto py-3.5", collapsed ? "px-2" : "px-3")}
      >
        {navGroups.map((group) => (
          <div key={group.title} className="space-y-1">
            {!collapsed ? (
              <p className="px-2.5 pb-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                {group.title}
              </p>
            ) : (
              <div className="mx-2 my-1.5 border-t border-slate-100 first:hidden" />
            )}
            {group.items.map((item) => {
              const Icon = item.icon;
              const active = activeNav === item.id;
              return (
                <a
                  key={item.id}
                  href={routeHref(
                    {
                      nav: item.id,
                      project: selectedProject?.slug || null,
                      strategyView: "table",
                    },
                    window.location.search
                  )}
                  aria-current={active ? "page" : undefined}
                  title={collapsed ? item.label : undefined}
                  onClick={(event) => {
                    if (
                      event.button !== 0 ||
                      event.metaKey ||
                      event.ctrlKey ||
                      event.shiftKey ||
                      event.altKey
                    )
                      return;
                    event.preventDefault();
                    onNavigate(item.id);
                  }}
                  className={cn(
                    "relative flex w-full items-center rounded-xl text-[13px] font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/40",
                    collapsed ? "justify-center p-2.5" : "justify-between px-2.5 py-2",
                    active
                      ? "bg-indigo-600 text-white shadow-sm shadow-indigo-600/20"
                      : "text-slate-600 hover:bg-slate-100/85 hover:text-slate-900"
                  )}
                >
                  <span className={cn("flex items-center gap-2.5", !collapsed && "min-w-0")}>
                    <Icon
                      className={cn(
                        "h-4 w-4 shrink-0",
                        active ? "text-indigo-100" : "text-slate-400"
                      )}
                    />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </span>
                  {typeof item.badge === "number" && item.badge > 0 && (
                    collapsed ? (
                      <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-amber-400 ring-2 ring-white" />
                    ) : (
                      <span
                        className={cn(
                          "ml-1.5 shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-bold leading-none",
                          active
                            ? "bg-white/20 text-white"
                            : "bg-amber-100 text-amber-800"
                        )}
                      >
                        {item.badge}
                      </span>
                    )
                  )}
                </a>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Sidebar Footer */}
      <div
        className={cn(
          "border-t border-slate-100 bg-slate-50/70 text-xs text-slate-500",
          collapsed ? "p-2 text-center" : "p-3"
        )}
      >
        {collapsed ? (
          <div className="flex flex-col items-center gap-1" title={`Chế độ AI: ${aiMode === "live" ? "Trực tuyến" : "Thử nghiệm"}`}>
            <span
              className={cn(
                "h-2.5 w-2.5 rounded-full",
                aiMode === "live" ? "bg-emerald-500" : "bg-indigo-500"
              )}
            />
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium text-slate-600">Chế độ AI</span>
              <Badge variant={aiMode === "live" ? "success" : "info"}>
                {aiMode === "live" ? "Trực tuyến" : "Thử nghiệm"}
              </Badge>
            </div>
            <p className="mt-1 text-[10.5px] text-slate-400">
              An toàn: chỉ đẩy bản nháp WordPress
            </p>
          </>
        )}
      </div>
    </>
  );

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#f6f8fc]">
      {/* Desktop Sidebar (collapsible) */}
      <aside
        className={cn(
          "hidden shrink-0 flex-col border-r border-slate-200/85 bg-white transition-[width] duration-200 lg:flex",
          sidebarCollapsed ? "w-[68px]" : "w-64"
        )}
      >
        {renderSidebarContent(sidebarCollapsed)}
      </aside>

      {/* Mobile & Tablet Slide-over Sidebar Drawer */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden animate-fade-in"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setMobileMenuOpen(false);
          }}
        >
          <div className="fixed inset-0 bg-slate-950/45 backdrop-blur-xs" onClick={() => setMobileMenuOpen(false)} />
          <aside className="relative z-10 flex w-72 max-w-[85vw] flex-col border-r border-slate-200 bg-white shadow-2xl">
            {renderSidebarContent(false)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Clean Utility Topbar */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200/85 bg-white/95 px-4 backdrop-blur-sm sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            {/* Mobile Drawer Trigger */}
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 lg:hidden"
              aria-label="Mở menu điều hướng"
            >
              <Menu className="h-4 w-4" />
            </button>

            {/* Desktop Collapse Toggle */}
            <button
              type="button"
              onClick={() => setSidebarCollapsed((v) => !v)}
              className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 lg:inline-flex"
              title={sidebarCollapsed ? "Mở rộng thanh điều hướng" : "Thu gọn thanh điều hướng"}
              aria-label={sidebarCollapsed ? "Mở rộng thanh điều hướng" : "Thu gọn thanh điều hướng"}
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>

            {/* Breadcrumb / Context Title (non-competing with page h1/h2) */}
            <div className="flex min-w-0 items-center gap-1.5 text-xs">
              <span className="hidden shrink-0 rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-500 sm:inline-block">
                {currentMeta.module}
              </span>
              <span className="hidden text-slate-300 sm:inline">/</span>
              <span className="truncate text-[13.5px] font-bold tracking-tight text-slate-900">
                {currentMeta.title}
              </span>
            </div>

            {selectedProject && (
              <span className="hidden items-center gap-1.5 truncate rounded-full border border-indigo-200/75 bg-indigo-50/70 px-2.5 py-0.5 text-xs font-medium text-indigo-700 xl:inline-flex">
                <Globe className="h-3 w-3 shrink-0" />
                <span className="max-w-[160px] truncate">{selectedProject.name}</span>
              </span>
            )}

            <span
              className={cn(
                "hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium md:inline-flex",
                apiHealthy
                  ? "border-emerald-200/80 bg-emerald-50 text-emerald-700"
                  : "border-rose-200/80 bg-rose-50 text-rose-700"
              )}
              title={apiHealthy ? "Máy chủ API hoạt động bình thường" : "Không thể kết nối máy chủ API"}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 shrink-0 rounded-full",
                  apiHealthy ? "bg-emerald-500" : "bg-rose-500"
                )}
              />
              {apiHealthy ? "Ổn định" : "Mất kết nối"}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-2 sm:gap-3">
            {/* Compact AI Usage Pill */}
            <div
              className="hidden items-center gap-2 whitespace-nowrap rounded-xl border border-slate-200/85 bg-slate-50/80 px-3 py-1.5 text-xs md:flex"
              title={`Đã dùng ${todayAiTokens.toLocaleString("vi-VN")} đơn vị AI xử lý hôm nay (${formatUsd(todaySpendUsd)} / ${formatUsd(todayBudgetLimitUsd)})`}
            >
              <Activity className="h-3.5 w-3.5 shrink-0 text-indigo-500" />
              <span className="text-slate-600">
                AI:{" "}
                <strong className="font-semibold text-slate-900">
                  {formatCompactNumber(todayAiTokens)}
                </strong>
              </span>
              <span className="text-slate-300">|</span>
              <div className="flex items-center gap-1.5">
                <span
                  className={cn(
                    "font-semibold",
                    budgetRatio >= 85 ? "text-rose-600" : "text-slate-800"
                  )}
                >
                  {formatUsd(todaySpendUsd)}
                </span>
                <span className="text-slate-400">/ {formatUsd(todayBudgetLimitUsd)}</span>
              </div>
            </div>

            {/* Subtle Quick-Action CTA so page-level primary CTA stands out clearly */}
            <Button
              size="sm"
              variant="outline"
              onClick={onOpenCreateJob}
              className="border-indigo-200 bg-indigo-50/70 text-indigo-700 hover:border-indigo-300 hover:bg-indigo-100/70 hover:text-indigo-800"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Viết bài mới</span>
            </Button>
          </div>
        </header>

        {/* Scrollable Screen Viewport */}
        <main className="flex-1 overflow-x-hidden overflow-y-auto px-4 py-5 sm:px-6">
          <div className="mx-auto max-w-[1600px]">{children}</div>
        </main>
      </div>
    </div>
  );
}
