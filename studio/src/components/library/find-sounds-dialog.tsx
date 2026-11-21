import { useState } from "react";
import { Check, Plus, Search, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { useAddSound, useFreesoundSearch } from "@/features/library/mutations";
import { formatDuration } from "@/lib/format";
import type { FreesoundHit } from "@/lib/api/types";
import { LibraryDialog } from "./library-dialog";
import { OptionSelect } from "./option-select";
import { PlayButton } from "./play-button";

const ROLES = [
  { value: "sfx", label: "Sound effect" },
  { value: "ambience", label: "Ambience" },
  { value: "turn_hit", label: "Turn hit" },
];
const PAGE_SIZE = 20; // page_size in reelgen/studio/freesound.py

function SoundResultRow({ hit, query, role }: { hit: FreesoundHit; query: string; role: string }) {
  const add = useAddSound();
  const inLibrary = hit.in_library || add.isSuccess;
  return (
    <li className="flex items-center gap-3 px-3 py-2">
      <PlayButton src={hit.preview} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{hit.name}</div>
        <div className="truncate text-xs text-muted-foreground">
          by {hit.username} · {hit.license} · {formatDuration(hit.duration)}
        </div>
      </div>
      <div className="hidden max-w-48 flex-wrap justify-end gap-1 md:flex">
        {hit.tags.slice(0, 3).map((t) => (
          <Badge key={t} variant="outline">{t}</Badge>
        ))}
      </div>
      {inLibrary ? (
        <Badge variant="secondary"><Check /> In library</Badge>
      ) : (
        <Button size="sm" variant="outline" disabled={add.isPending} onClick={() => add.mutate({ freesound_id: hit.id, query, role })}>
          {add.isPending ? <Spinner /> : <Plus />} Add
        </Button>
      )}
    </li>
  );
}

function ResultsPage({ query, page, role, isLast, onMore }: { query: string; page: number; role: string; isLast: boolean; onMore: () => void }) {
  const search = useFreesoundSearch(query, page);
  if (search.isPending) {
    return (
      <div className="space-y-2 p-3">
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    );
  }
  if (search.isError) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyMedia variant="icon"><TriangleAlert /></EmptyMedia>
          <EmptyTitle>Search failed</EmptyTitle>
          <EmptyDescription>{search.error.message}</EmptyDescription>
        </EmptyHeader>
        <Button variant="outline" onClick={() => search.refetch()}>Retry</Button>
      </Empty>
    );
  }
  const { results, count } = search.data;
  if (page === 1 && results.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyMedia variant="icon"><Search /></EmptyMedia>
          <EmptyTitle>No sounds found</EmptyTitle>
          <EmptyDescription>Try a different word.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  return (
    <>
      <ul className="divide-y">
        {results.map((hit) => (
          <SoundResultRow key={hit.id} hit={hit} query={query} role={role} />
        ))}
      </ul>
      {isLast && results.length > 0 && page * PAGE_SIZE < count && (
        <div className="flex justify-center p-3">
          <Button variant="outline" size="sm" onClick={onMore}>Load more</Button>
        </div>
      )}
    </>
  );
}

function FindSoundsBody() {
  const [text, setText] = useState("");
  const [pages, setPages] = useState(1);
  const [role, setRole] = useState("sfx");
  const query = useDebouncedValue(text.trim(), 400);
  const ready = query.length >= 2;

  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-48 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            autoFocus
            type="search"
            placeholder="Search Freesound, e.g. coin drop, whoosh, rain"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setPages(1);
            }}
            className="pl-8"
          />
        </div>
        <div className="flex items-center gap-2">
          <Label htmlFor="sound-role" className="text-muted-foreground">Add as</Label>
          <OptionSelect id="sound-role" items={ROLES} value={role} onValueChange={setRole} className="w-36" />
        </div>
      </div>
      <ScrollArea className="h-[50vh] rounded-lg border">
        {ready ? (
          Array.from({ length: pages }, (_, i) => (
            <ResultsPage key={`${query}-${i + 1}`} query={query} page={i + 1} role={role} isLast={i + 1 === pages} onMore={() => setPages((p) => p + 1)} />
          ))
        ) : (
          <Empty>
            <EmptyHeader>
              <EmptyMedia variant="icon"><Search /></EmptyMedia>
              <EmptyTitle>Find a sound</EmptyTitle>
              <EmptyDescription>Type at least 2 characters to search Freesound.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
      </ScrollArea>
    </div>
  );
}

export function FindSoundsDialog() {
  const [open, setOpen] = useState(false);
  return (
    <LibraryDialog
      open={open}
      onOpenChange={setOpen}
      title="Find sounds"
      description="Search Freesound, preview a result, and add it to your library."
      trigger={<Button><Search /> Find sounds</Button>}
      className="sm:max-w-2xl"
    >
      <FindSoundsBody />
    </LibraryDialog>
  );
}
