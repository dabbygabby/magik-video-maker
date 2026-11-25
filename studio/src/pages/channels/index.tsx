import Head from "next/head";
import Link from "next/link";
import { useRouter } from "next/router";
import { Plus, RefreshCw, TriangleAlert, Tv } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";
import { useChannels } from "@/features/channels/hooks";
import { useLibraryItems } from "@/features/library/hooks";
import { languageLabel } from "@/features/stories/languages";
import { genreLabel } from "@/lib/kinds";
import { humanize } from "@/lib/format";

const NewChannelButton = () => (
  <Button nativeButton={false} render={<Link href="/channels/new" />}>
    <Plus /> New channel
  </Button>
);

export default function ChannelsPage() {
  const router = useRouter();
  const channels = useChannels();
  const voices = useLibraryItems("voices");
  const voiceName = (id: string | null) => (id ? (voices.data?.find((v) => v.id === id)?.name ?? id) : "—");

  let body: React.ReactNode;
  if (channels.isPending) {
    body = (
      <div className="space-y-2">
        {Array.from({ length: 3 }, (_, i) => (
          <Skeleton key={i} className="h-14 w-full rounded-lg" />
        ))}
      </div>
    );
  } else if (channels.isError) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><TriangleAlert /></EmptyMedia>
          <EmptyTitle>Couldn’t load your channels</EmptyTitle>
          <EmptyDescription>{channels.error.message}. Is the API running?</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" onClick={() => channels.refetch()}>
            <RefreshCw className={channels.isFetching ? "animate-spin" : undefined} /> Retry
          </Button>
        </EmptyContent>
      </Empty>
    );
  } else if (channels.data.length === 0) {
    body = (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon"><Tv /></EmptyMedia>
          <EmptyTitle>No channels yet</EmptyTitle>
          <EmptyDescription>A channel keeps a language, look, narrator and endings for every story you make on it.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <NewChannelButton />
        </EmptyContent>
      </Empty>
    );
  } else {
    body = (
      <div className="rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Channel</TableHead>
              <TableHead className="hidden sm:table-cell">Language</TableHead>
              <TableHead>Genre</TableHead>
              <TableHead className="hidden md:table-cell">Instagram</TableHead>
              <TableHead className="hidden md:table-cell">YouTube</TableHead>
              <TableHead className="hidden lg:table-cell">Look</TableHead>
              <TableHead className="hidden lg:table-cell">Narrator</TableHead>
              <TableHead className="text-right">Stories</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {channels.data.map((c) => (
              <TableRow
                key={c.id}
                tabIndex={0}
                className="cursor-pointer"
                onClick={() => router.push(`/channels/${c.id}`)}
                onKeyDown={(e) => e.key === "Enter" && router.push(`/channels/${c.id}`)}
              >
                <TableCell className="max-w-0 min-w-40">
                  <div className="truncate font-medium">{c.name}</div>
                  <div className="truncate text-xs text-muted-foreground">{c.id}</div>
                </TableCell>
                <TableCell className="hidden sm:table-cell">{languageLabel(c.language)}</TableCell>
                <TableCell><Badge variant="secondary">{genreLabel(c.genre)}</Badge></TableCell>
                <TableCell className="hidden md:table-cell">{c.accounts.instagram || "—"}</TableCell>
                <TableCell className="hidden md:table-cell">{c.accounts.youtube || "—"}</TableCell>
                <TableCell className="hidden lg:table-cell">{c.defaults.look ? humanize(c.defaults.look) : "—"}</TableCell>
                <TableCell className="hidden lg:table-cell">{voiceName(c.defaults.narrator)}</TableCell>
                <TableCell className="text-right tabular-nums">{c.stories.length}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1800px] space-y-6">
      <Head>
        <title>Channels · ReelGen studio</title>
      </Head>
      <PageHeader icon={Tv} title="Channels" description="Each channel carries the defaults its stories start from." actions={<NewChannelButton />} />
      {body}
    </div>
  );
}
