import Link from "next/link";
import { useRouter } from "next/router";
import { useTheme } from "next-themes";
import { Moon, Sun } from "lucide-react";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { AppSidebar } from "@/components/app-sidebar";
import { isLibraryKind, kindConfig } from "@/features/library/kinds";
import { useTaskNotifications } from "@/features/tasks/hooks";

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label="Toggle theme"
      onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
    >
      <Sun className="dark:hidden" />
      <Moon className="hidden dark:block" />
    </Button>
  );
}

/** The Reel study group's pages, by route, for the breadcrumb. */
const STUDY_CRUMBS: Record<string, string> = {
  "/reel-study/reels": "Reels",
  "/reel-study/reels/[id]": "Reel",
  "/reel-study/shortlist": "Shortlist",
  "/reel-study/jobs/[id]": "Run",
  "/reel-study/rulebook": "Beliefs",
  "/reel-study/rulebook/[id]": "Belief",
  "/reel-study/playbook": "Playbook",
};

function topCrumb(pathname: string): { label: string; href: string } {
  if (pathname.startsWith("/stories")) return { label: "Stories", href: "/stories" };
  if (pathname === "/rules") return { label: "Rules", href: "/rules" };
  if (pathname.startsWith("/channels") || pathname === "/plan" || pathname.startsWith("/waves")) return { label: "Channels", href: "/channels" };
  if (pathname.startsWith("/scoreboard")) return { label: "Scoreboard", href: "/scoreboard" };
  if (pathname in STUDY_CRUMBS) return { label: "Reel study", href: "/reel-study/reels" };
  return { label: "Library", href: "/library/cast" };
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { query, pathname } = useRouter();
  const top = topCrumb(pathname);
  const storyCrumb = pathname === "/stories/new" ? "New story" : pathname === "/stories/[id]" ? "Story"
    : pathname === "/channels/new" ? "New channel" : pathname === "/channels/[id]" ? "Channel"
    : pathname === "/waves" ? "Waves" : pathname === "/waves/[id]" ? "Wave" : null;
  const kind = isLibraryKind(query.kind) ? kindConfig(query.kind) : null;
  const crumb = storyCrumb ?? STUDY_CRUMBS[pathname] ?? kind?.label ?? null;
  useTaskNotifications();

  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset>
        <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b bg-background/95 px-4 backdrop-blur">
          <SidebarTrigger />
          <Separator orientation="vertical" className="mr-1 h-5" />
          <Breadcrumb>
            <BreadcrumbList>
              <BreadcrumbItem>
                <BreadcrumbLink render={<Link href={top.href} />}>{top.label}</BreadcrumbLink>
              </BreadcrumbItem>
              {crumb && (
                <>
                  <BreadcrumbSeparator />
                  <BreadcrumbItem>
                    <BreadcrumbPage>{crumb}</BreadcrumbPage>
                  </BreadcrumbItem>
                </>
              )}
            </BreadcrumbList>
          </Breadcrumb>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </header>
        <main className="flex-1 p-4 md:p-6">{children}</main>
      </SidebarInset>
    </SidebarProvider>
  );
}
