import React, { Suspense, lazy, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell, type NavSection } from "@/components/layout/AppShell";
import { CreateJobModal } from "@/components/layout/CreateJobModal";
import { ProjectFormDialog } from "@/components/projects/ProjectFormDialog";
import { api } from "@/lib/api";
import { useAppNavigation } from "@/lib/navigation";
import { getQueueItemStageMeta } from "@/lib/workflow";

const DashboardPage = lazy(() =>
  import("@/pages/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const ProjectsPage = lazy(() =>
  import("@/pages/ProjectsPage").then((m) => ({ default: m.ProjectsPage }))
);
const KnowledgeHubPage = lazy(() =>
  import("@/pages/KnowledgeHubPage").then((m) => ({ default: m.KnowledgeHubPage }))
);
const StrategyPage = lazy(() =>
  import("@/pages/StrategyPage").then((m) => ({ default: m.StrategyPage }))
);
const ApprovalsPage = lazy(() =>
  import("@/pages/ApprovalsPage").then((m) => ({ default: m.ApprovalsPage }))
);
const MediaStudioPage = lazy(() =>
  import("@/pages/MediaStudioPage").then((m) => ({ default: m.MediaStudioPage }))
);
const InternalLinksPage = lazy(() =>
  import("@/pages/InternalLinksPage").then((m) => ({ default: m.InternalLinksPage }))
);
const MonitoringPage = lazy(() =>
  import("@/pages/MonitoringPage").then((m) => ({ default: m.MonitoringPage }))
);
const AutomationsPage = lazy(() =>
  import("@/pages/AutomationsPage").then((m) => ({ default: m.AutomationsPage }))
);
const AIRouterJobsPage = lazy(() =>
  import("@/pages/AIRouterJobsPage").then((m) => ({ default: m.AIRouterJobsPage }))
);
const AuditPage = lazy(() =>
  import("@/pages/AuditPage").then((m) => ({ default: m.AuditPage }))
);

export default function App() {
  const { route, navigate } = useAppNavigation();
  const activeNav = route.nav;
  const setActiveNav = (nav: NavSection) => navigate({ nav, strategyView: "table" });
  const [createProjectOpen, setCreateProjectOpen] = useState(false);
  const [createJobOpen, setCreateJobOpen] = useState(false);
  const [focusedJobId, setFocusedJobId] = useState<string | null>(null);

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 30_000,
  });

  const projectsQuery = useQuery({
    queryKey: ["projects", false],
    queryFn: () => api.listProjects(false),
    refetchInterval: 15_000,
  });

  const projects = projectsQuery.data || [];
  const selectedProject = projects.find((p) => p.id === route.project || p.slug === route.project) || null;
  const selectedProjectId = selectedProject?.id || null;
  const setSelectedProjectId = (projectId: string | null) =>
    navigate({ project: projects.find((p) => p.id === projectId)?.slug || projectId });
  useEffect(() => {
    if (selectedProject && route.project !== selectedProject.slug) {
      navigate({ project: selectedProject.slug }, true);
    }
  }, [selectedProject, route.project, navigate]);

  const approvalsQuery = useQuery({
    queryKey: ["approvals", selectedProjectId],
    queryFn: () => api.listApprovals(selectedProjectId),
    refetchInterval: 10_000,
  });

  const globalDashQuery = useQuery({
    queryKey: ["dashboard", "global"],
    queryFn: api.getGlobalDashboard,
    refetchInterval: 15_000,
  });

  const allApprovalItems = approvalsQuery.data || [];
  const pendingApprovalsCount = allApprovalItems.filter((item) => {
    const stage = getQueueItemStageMeta(item).stageKey;
    return stage === "step1_content" || stage === "failed";
  }).length;
  const pendingLinksCount = allApprovalItems.filter(
    (item) => getQueueItemStageMeta(item).stageKey === "step2_links"
  ).length;
  const pendingMediaCount = allApprovalItems.filter((item) => {
    const stage = getQueueItemStageMeta(item).stageKey;
    return stage === "step3_media_missing" || stage === "step3_media_review";
  }).length;
  const readyPublishCount = allApprovalItems.filter(
    (item) => getQueueItemStageMeta(item).stageKey === "step5_ready_publish"
  ).length;

  const handleOpenMediaStudio = (jobId?: string) => {
    if (jobId) setFocusedJobId(jobId);
    setActiveNav("media");
  };

  const handleOpenInternalLinks = (jobId?: string) => {
    if (jobId) setFocusedJobId(jobId);
    setActiveNav("internal-links");
  };

  const handleOpenAudit = (jobId?: string) => {
    if (jobId) setFocusedJobId(jobId);
    setActiveNav("audit");
  };

  const handleOpenApprovals = (jobId?: string) => {
    if (jobId) setFocusedJobId(jobId);
    setActiveNav("approvals");
  };

  const handleOpenJobs = (jobId?: string) => {
    if (jobId) setFocusedJobId(jobId);
    setActiveNav("writing");
  };

  const handleOpenStrategy = () => {
    setActiveNav("strategy");
  };

  const todaySpendUsd = selectedProject
    ? selectedProject.daily_spend_usd
    : globalDashQuery.data?.kpis.today_spend_usd ?? 0;

  const todayAiTokens = selectedProject
    ? selectedProject.daily_ai_tokens ?? 0
    : globalDashQuery.data?.kpis.today_ai_tokens ?? 0;

  const todayBudgetLimitUsd = selectedProject
    ? selectedProject.daily_budget_limit_usd
    : globalDashQuery.data?.kpis.today_budget_limit_usd ?? 10;

  const handleOpenProject = (projectId: string) => {
    navigate({ nav: "dashboard", project: projects.find((p) => p.id === projectId)?.slug || projectId });
  };

  const handleProjectDeleted = (deletedId: string) => {
    if (selectedProjectId === deletedId) {
      setSelectedProjectId(null);
    }
  };

  return (
    <>
      <AppShell
        activeNav={activeNav}
        onNavigate={setActiveNav}
        projects={projects}
        selectedProjectId={selectedProjectId}
        onSelectProject={(pid) => setSelectedProjectId(pid)}
        onOpenCreateProject={() => setCreateProjectOpen(true)}
        onOpenCreateJob={() => setCreateJobOpen(true)}
        pendingApprovalsCount={pendingApprovalsCount}
        pendingLinksCount={pendingLinksCount}
        pendingMediaCount={pendingMediaCount}
        readyPublishCount={readyPublishCount}
        todaySpendUsd={todaySpendUsd}
        todayAiTokens={todayAiTokens}
        todayBudgetLimitUsd={todayBudgetLimitUsd}
        apiHealthy={healthQuery.isSuccess && healthQuery.data?.status === "ok"}
        aiMode={healthQuery.data?.ai_mode || "live"}
      >
        <Suspense
          fallback={
            <div className="space-y-4 py-4 animate-pulse">
              <div className="h-8 w-64 rounded-xl bg-slate-200/80" />
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <div className="h-28 rounded-2xl bg-white border border-slate-200/80" />
                <div className="h-28 rounded-2xl bg-white border border-slate-200/80" />
                <div className="h-28 rounded-2xl bg-white border border-slate-200/80" />
                <div className="h-28 rounded-2xl bg-white border border-slate-200/80" />
              </div>
              <div className="h-72 rounded-2xl bg-white border border-slate-200/80" />
            </div>
          }
        >
          {activeNav === "dashboard" && (
            <DashboardPage
              selectedProjectId={selectedProjectId}
              onSelectProject={handleOpenProject}
              onOpenCreateProject={() => setCreateProjectOpen(true)}
              onOpenAutomations={() => setActiveNav("automations")}
            />
          )}

          {activeNav === "projects" && (
            <ProjectsPage
              selectedProjectId={selectedProjectId}
              onOpenProject={handleOpenProject}
              onProjectDeleted={handleProjectDeleted}
            />
          )}

          {activeNav === "knowledge" && (
            <KnowledgeHubPage
              selectedProjectId={selectedProjectId}
              projects={projects}
              onSelectProject={(pid) => setSelectedProjectId(pid)}
              onNavigateToSettings={() => setActiveNav("ai-jobs")}
            />
          )}

          {activeNav === "strategy" && (
            <StrategyPage
              selectedProjectId={selectedProjectId}
              projects={projects}
              onSelectProject={(pid) => setSelectedProjectId(pid)}
              onNavigateToJobs={() => setActiveNav("writing")}
              onNavigateToSettings={() => setActiveNav("ai-jobs")}
              viewMode={route.strategyView}
              onViewModeChange={(strategyView) => navigate({ strategyView })}
            />
          )}

          {activeNav === "writing" && (
            <AIRouterJobsPage
              mode="writing"
              selectedProjectId={selectedProjectId}
              focusedJobId={focusedJobId}
              onClearFocusJob={() => setFocusedJobId(null)}
              onOpenApprovals={handleOpenApprovals}
              onNavigateToStrategy={handleOpenStrategy}
              onNavigateToSettings={() => setActiveNav("ai-jobs")}
            />
          )}

          {activeNav === "audit" && (
            <AuditPage
              selectedProjectId={selectedProjectId}
              focusedJobId={focusedJobId}
              onClearFocusJob={() => setFocusedJobId(null)}
              onOpenApprovals={handleOpenApprovals}
              onOpenInternalLinks={handleOpenInternalLinks}
              onOpenMediaStudio={handleOpenMediaStudio}
              onNavigateToWriting={handleOpenJobs}
              onNavigateToSettings={() => setActiveNav("ai-jobs")}
            />
          )}

          {activeNav === "approvals" && (
            <ApprovalsPage
              selectedProjectId={selectedProjectId}
              focusedJobId={focusedJobId}
              onClearFocusJob={() => setFocusedJobId(null)}
              onOpenInternalLinks={handleOpenInternalLinks}
              onOpenMediaStudio={handleOpenMediaStudio}
              onOpenAudit={handleOpenAudit}
              onNavigateToJobs={handleOpenJobs}
              onNavigateToStrategy={handleOpenStrategy}
            />
          )}

          {activeNav === "media" && (
            <MediaStudioPage
              selectedProjectId={selectedProjectId}
              focusedJobId={focusedJobId}
              onClearFocusJob={() => setFocusedJobId(null)}
              onOpenApprovals={handleOpenApprovals}
              onOpenInternalLinks={handleOpenInternalLinks}
              onOpenAudit={handleOpenAudit}
            />
          )}

          {activeNav === "internal-links" && (
            <InternalLinksPage
              selectedProjectId={selectedProjectId}
              focusedJobId={focusedJobId}
              onClearFocusJob={() => setFocusedJobId(null)}
              onOpenApprovals={handleOpenApprovals}
              onOpenMediaStudio={handleOpenMediaStudio}
              onOpenAudit={handleOpenAudit}
            />
          )}

          {activeNav === "monitoring" && (
            <MonitoringPage
              selectedProjectId={selectedProjectId}
              projects={projects}
              onSelectProject={(pid) => setSelectedProjectId(pid)}
              onNavigateToJobs={() => setActiveNav("writing")}
              onNavigateToProjects={() => setActiveNav("projects")}
            />
          )}

          {activeNav === "automations" && (
            <AutomationsPage
              selectedProjectId={selectedProjectId}
              projects={projects}
              onSelectProject={(pid) => setSelectedProjectId(pid)}
              onNavigate={setActiveNav}
            />
          )}

          {activeNav === "ai-jobs" && (
            <AIRouterJobsPage
              mode="settings"
              selectedProjectId={selectedProjectId}
              focusedJobId={focusedJobId}
              onClearFocusJob={() => setFocusedJobId(null)}
              onOpenApprovals={handleOpenApprovals}
              onNavigateToStrategy={handleOpenStrategy}
            />
          )}
        </Suspense>
      </AppShell>

      <ProjectFormDialog
        open={createProjectOpen}
        onClose={() => setCreateProjectOpen(false)}
        editingProjectId={null}
        onSaved={(newId) => {
          setSelectedProjectId(newId);
        }}
      />

      <CreateJobModal
        open={createJobOpen}
        onClose={() => setCreateJobOpen(false)}
        projects={projects}
        defaultProjectId={selectedProjectId}
        onCreated={() => {
          setActiveNav("writing");
        }}
      />
    </>
  );
}
