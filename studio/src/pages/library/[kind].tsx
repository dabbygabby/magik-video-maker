import { useMemo, useState } from "react";
import type { GetServerSideProps } from "next";
import Head from "next/head";
import { RefreshCw, TriangleAlert, Inbox, SearchX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { PageHeader } from "@/components/page-header";
import { ItemCard } from "@/components/library/item-card";
import { ItemSheet } from "@/components/library/item-sheet";
import { ItemTable } from "@/components/library/item-table";
import { KindActions } from "@/components/library/kind-actions";
import { LibraryToolbar } from "@/components/library/library-toolbar";
import { TaskCards, useVisibleTasks } from "@/components/library/task-cards";
import { filterItems, type ItemFilter } from "@/features/library/filter";
import { useHarvestLibrary, useLibraryItems, useLibrarySummary } from "@/features/library/hooks";
import { isLibraryKind, kindConfig } from "@/features/library/kinds";
import { useItemRouter } from "@/features/library/navigation";
import type { LibraryKind } from "@/lib/api/types";

const GRID = "grid gap-4 grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-6";

// Server-side so the page (and its skeletons) render on the first paint instead of waiting for the router.
export const getServerSideProps: GetServerSideProps<{ kind: LibraryKind }> = async ({ params }) =>
  isLibraryKind(params?.kind) ? { props: { kind: params.kind } } : { notFound: true };

export default function LibraryKindPage({ kind }: { kind: LibraryKind }) {
  return <KindView key={kind} kind={kind} />;
}

function KindView({ kind }: { kind: LibraryKind }) {
  const config = kindConfig(kind);
  const summary = useLibrarySummary();
  const [includeRetired, setIncludeRetired] = useState(false);
  // Always fetch retired items too, so an item you just retired stays open in its sheet (with Restore).
  const items = useLibraryItems(kind, true);
  const visibleTasks = useVisibleTasks();
  const tasks = kind === "cast" ? visibleTasks : [];
  const harvest = useHarvestLibrary();
  const [filter, setFilter] = useState<ItemFilter>({ query: "", look: "all", sort: "recent" });

  const all = items.data;
  const visible = useMemo(
    () => (all ? (includeRetired ? all : all.filter((i) => !i.retired)) : []),
    [all, includeRetired],
  );
  const shown = useMemo(() => filterItems(visible, filter), [visible, filter]);
  const { selectedId, open, close } = useItemRouter(kind);
  const selected = all?.find((i) => i.id === selectedId) ?? null;

  let body: React.ReactNode;
  if (items.isPending) {
    body =
      config.layout === "grid" ? (
        <div className={GRID}>
          {Array.from({ length: 12 }, (_, i) => (
            <Skeleton key={i} className={`${config.previewAspect} w-full rounded-xl`} />
          ))}
        </div>
      ) : (
        <div className="space-y-2">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full rounded-lg" />
          ))}
        </div>
      );
  } else if (items.isError) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><TriangleAlert /></EmptyMedia>
          <EmptyTitle>Couldn’t load the library</EmptyTitle>
          <EmptyDescription>{items.error.message}. Is the API running?</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" onClick={() => items.refetch()}>
            <RefreshCw className={items.isFetching ? "animate-spin" : undefined} /> Retry
          </Button>
        </EmptyContent>
      </Empty>
    );
  } else if (visible.length === 0 && tasks.length === 0) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><Inbox /></EmptyMedia>
          <EmptyTitle>Nothing here yet</EmptyTitle>
          <EmptyDescription>Nothing here yet. Refresh the library to pull assets from your stories.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button onClick={() => harvest.mutate()} disabled={harvest.isPending}>
            <RefreshCw className={harvest.isPending ? "animate-spin" : undefined} /> Refresh library
          </Button>
        </EmptyContent>
      </Empty>
    );
  } else if (shown.length === 0 && tasks.length === 0) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><SearchX /></EmptyMedia>
          <EmptyTitle>No matches</EmptyTitle>
          <EmptyDescription>Nothing matches your search or filter.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" onClick={() => setFilter({ query: "", look: "all", sort: filter.sort })}>
            Clear filters
          </Button>
        </EmptyContent>
      </Empty>
    );
  } else if (config.layout === "grid") {
    body = (
      <div className={GRID}>
        <TaskCards tasks={tasks} />
        {shown.map((item) => (
          <ItemCard key={item.id} item={item} config={config} onOpen={(item) => open(item.id)} />
        ))}
      </div>
    );
  } else {
    body = <ItemTable items={shown} onOpen={(item) => open(item.id)} />;
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>{`${config.label} · ReelGen studio`}</title>
      </Head>
      <PageHeader icon={config.icon} title={config.label} description={config.description} />
      <LibraryToolbar
        filter={filter}
        onChange={setFilter}
        looks={summary.data?.looks ?? []}
        showLooks={config.hasLooks}
        shown={shown.length}
        total={visible.length}
        includeRetired={includeRetired}
        onIncludeRetiredChange={setIncludeRetired}
        actions={<KindActions kind={kind} />}
      />
      {body}
      <ItemSheet item={selected} config={config} onClose={close} />
    </div>
  );
}
