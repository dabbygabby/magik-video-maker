import Link from "next/link";
import { useRouter } from "next/router";
import { BookMarked, CalendarDays, BookOpen, Clapperboard, Film, LayoutTemplate, Lightbulb, ListChecks, Plus, Scale, RefreshCw, Tv, Waves } from "lucide-react";
import { Trophy } from "lucide-react";
import { cn } from "cn";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar";
import { Spinner } from "@/components/ui/spinner";
import { useHarvestLibrary, useLibrarySummary } from "@/features/library/hooks";
import { KINDS } from "@/features/library/kinds";
import { useStudyOverview, useStudyQueue } from "@/features/reel-study/hooks";
import { useChannels } from "@/features/channels/hooks";
import { useRules } from "@/features/rules/hooks";
import { useStories } from "@/features/stories/hooks";
import { useActiveTaskCount } from "@/features/tasks/hooks";
import { relativeTime } from "@/lib/format";

export function AppSidebar() {
  const { query, pathname } = useRouter();
  const stories = useStories();
  const channels = useChannels();
  const rules = useRules();
  const unpublished = rules.data?.changed.length ?? 0;
  const proposed = rules.data?.open_proposals ?? 0;
  const { data } = useLibrarySummary();
  const harvest = useHarvestLibrary();
  const drawing = useActiveTaskCount();
  const overview = useStudyOverview();
  const queue = useStudyQueue();
  const studyBusy = !!queue.data && (!!queue.data.playing || queue.data.queued > 0 || queue.data.waiting > 0);
  const counts = new Map(data?.kinds.map((k) => [k.kind, k.count]));

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <div className="flex h-10 items-center gap-2 px-2 font-semibold">
          <Clapperboard className="size-5 shrink-0" />
          <span className="truncate group-data-[collapsible=icon]:hidden">ReelGen studio</span>
        </div>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Channels</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  isActive={pathname === "/channels" || pathname === "/channels/[id]"}
                  tooltip="All channels"
                  render={<Link href="/channels" />}
                >
                  <Tv />
                  <span>All channels</span>
                </SidebarMenuButton>
                {channels.data && <SidebarMenuBadge>{channels.data.length}</SidebarMenuBadge>}
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton isActive={pathname === "/channels/new"} tooltip="New channel" render={<Link href="/channels/new" />}>
                  <Plus />
                  <span>New channel</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton isActive={pathname.startsWith("/templates")} tooltip="Templates" render={<Link href="/templates" />}>
                  <LayoutTemplate />
                  <span>Templates</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton isActive={pathname === "/plan"} tooltip="Weekly plan" render={<Link href="/plan" />}>
                  <CalendarDays />
                  <span>Weekly plan</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton isActive={pathname === "/waves" || pathname.startsWith("/waves/")} tooltip="Waves" render={<Link href="/waves" />}>
                  <Waves />
                  <span>Waves</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem><SidebarMenuButton isActive={pathname.startsWith("/scoreboard")} tooltip="Scoreboard" render={<Link href="/scoreboard" />}><Trophy /><span>Scoreboard</span></SidebarMenuButton></SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
        <SidebarGroup>
          <SidebarGroupLabel>Stories</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  isActive={pathname === "/stories" || pathname === "/stories/[id]"}
                  tooltip="All stories"
                  render={<Link href="/stories" />}
                >
                  <BookOpen />
                  <span>All stories</span>
                </SidebarMenuButton>
                {stories.data && <SidebarMenuBadge>{stories.data.length}</SidebarMenuBadge>}
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton isActive={pathname === "/stories/new"} tooltip="New story" render={<Link href="/stories/new" />}>
                  <Plus />
                  <span>New story</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
        <SidebarGroup>
          <SidebarGroupLabel>Rules</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton isActive={pathname.startsWith("/rules")} tooltip="Rules" render={<Link href="/rules" />}>
                  <Scale />
                  <span>Rules</span>
                </SidebarMenuButton>
                {unpublished + proposed > 0 && (
                  <SidebarMenuBadge title="Unpublished changes and new proposals">{unpublished + proposed}</SidebarMenuBadge>
                )}
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
        <SidebarGroup>
          <SidebarGroupLabel>Reel study</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  isActive={pathname.startsWith("/reel-study/reels") || pathname.startsWith("/reel-study/jobs")}
                  tooltip="Reels"
                  render={<Link href="/reel-study/reels" />}
                >
                  <Film />
                  <span>Reels</span>
                </SidebarMenuButton>
                {studyBusy ? (
                  <SidebarMenuBadge>
                    <Spinner className="size-3" />
                  </SidebarMenuBadge>
                ) : (
                  overview.data && <SidebarMenuBadge>{overview.data.counts.reels_scored}</SidebarMenuBadge>
                )}
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton
                  isActive={pathname.startsWith("/reel-study/shortlist")}
                  tooltip="Shortlist"
                  render={<Link href="/reel-study/shortlist" />}
                >
                  <ListChecks />
                  <span>Shortlist</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton
                  isActive={pathname.startsWith("/reel-study/rulebook")}
                  tooltip="Beliefs"
                  render={<Link href="/reel-study/rulebook" />}
                >
                  <BookMarked />
                  <span>Beliefs</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton
                  isActive={pathname.startsWith("/reel-study/playbook")}
                  tooltip="Playbook"
                  render={<Link href="/reel-study/playbook" />}
                >
                  <Lightbulb />
                  <span>Playbook</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
        <SidebarGroup>
          <SidebarGroupLabel>Library</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {KINDS.map(({ kind, label, icon: Icon }) => (
                <SidebarMenuItem key={kind}>
                  <SidebarMenuButton
                    isActive={query.kind === kind}
                    tooltip={label}
                    render={<Link href={`/library/${kind}`} />}
                  >
                    <Icon />
                    <span>{label}</span>
                    {kind === "cast" && drawing > 0 && (
                      <Badge variant="secondary" className="mr-6 ml-auto group-data-[collapsible=icon]:hidden" title="Drawings in progress">
                        <Spinner className="size-3" />
                        {drawing}
                      </Badge>
                    )}
                  </SidebarMenuButton>
                  {counts.has(kind) && <SidebarMenuBadge>{counts.get(kind)}</SidebarMenuBadge>}
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <Button variant="outline" size="sm" disabled={harvest.isPending} onClick={() => harvest.mutate()}>
          <RefreshCw className={cn(harvest.isPending && "animate-spin")} />
          <span className="group-data-[collapsible=icon]:hidden">Refresh library</span>
        </Button>
        {data?.harvested_at && (
          <p className="px-1 text-xs text-muted-foreground group-data-[collapsible=icon]:hidden">
            Updated {relativeTime(data.harvested_at)}
          </p>
        )}
      </SidebarFooter>
    </Sidebar>
  );
}
