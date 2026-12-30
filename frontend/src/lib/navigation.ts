import { useCallback, useEffect, useRef, useState } from "react";

export const NAV_SECTIONS = ["dashboard", "projects", "knowledge", "strategy", "writing", "approvals", "media", "internal-links", "audit", "monitoring", "automations", "ai-jobs"] as const;
export type NavSection = typeof NAV_SECTIONS[number];
export const STRATEGY_VIEWS = ["draft", "table", "merges", "tree", "keywords", "groups", "coverage"] as const;
export type StrategyViewMode = typeof STRATEGY_VIEWS[number];

export interface AppRoute {
  nav: NavSection;
  project: string | null;
  strategyView: StrategyViewMode;
}

export function readRoute(location: Pick<Location, "pathname" | "search">): AppRoute {
  const params = new URLSearchParams(location.search);
  const parts = location.pathname.split("/").filter(Boolean);
  const rawNav = parts[0] || params.get("nav");
  const nav = NAV_SECTIONS.includes(rawNav as NavSection) ? rawNav as NavSection : "dashboard";
  const rawView = parts[1] || params.get("view");
  return {
    nav,
    project: params.get("project") || null,
    strategyView: STRATEGY_VIEWS.includes(rawView as StrategyViewMode) ? rawView as StrategyViewMode : "table",
  };
}

export function routeHref(route: AppRoute, search = ""): string {
  const params = new URLSearchParams(search);
  params.delete("nav");
  params.delete("view");
  if (route.project) params.set("project", route.project);
  else params.delete("project");
  const view = route.nav === "strategy" && route.strategyView !== "table" ? `/${route.strategyView}` : "";
  const query = params.toString();
  return `/${route.nav}${view}${query ? `?${query}` : ""}`;
}

export function useAppNavigation() {
  const [route, setRoute] = useState(() => readRoute(window.location));
  const current = useRef(route);
  useEffect(() => {
    const sync = () => {
      const next = readRoute(window.location);
      current.current = next;
      setRoute(next);
      window.history.replaceState(null, "", routeHref(next, window.location.search));
    };
    sync(); // Also migrate existing ?nav=...&view=... bookmarks.
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  const navigate = useCallback((patch: Partial<AppRoute>, replace = false) => {
    const next = { ...current.current, ...patch };
    const href = routeHref(next, window.location.search);
    if (href !== window.location.pathname + window.location.search) {
      window.history[replace ? "replaceState" : "pushState"](null, "", href);
    }
    current.current = next;
    setRoute(next);
  }, []);
  return { route, navigate };
}
