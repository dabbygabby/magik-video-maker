import type { KeyboardEvent } from "react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { humanize, relativeDate } from "@/lib/format";
import type { LibraryItem } from "@/lib/api/types";
import type { KindConfig } from "@/features/library/kinds";
import { MediaFrame } from "./media-frame";
import { PaletteSwatches } from "./palette-swatches";

interface Props {
  item: LibraryItem;
  config: KindConfig;
  onOpen: (item: LibraryItem) => void;
}

export function ItemCard({ item, config, onOpen }: Props) {
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onOpen(item);
    }
  };
  return (
    <Card
      role="button"
      tabIndex={0}
      onClick={() => onOpen(item)}
      onKeyDown={onKey}
      className="cursor-pointer gap-3 p-3 transition-shadow outline-none hover:ring-2 hover:ring-foreground/25 focus-visible:ring-2 focus-visible:ring-ring"
    >
      <MediaFrame src={item.preview} alt={item.name} aspect={config.previewAspect} />
      <div className="min-w-0 space-y-0.5">
        <div className="truncate font-medium">{item.name}</div>
        <p className="line-clamp-1 text-xs text-muted-foreground">{item.summary}</p>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {item.status === "draft" && <Badge>Draft</Badge>}
        {item.retired && <Badge variant="outline">Retired</Badge>}
        {item.look && <Badge variant="outline">{humanize(item.look)}</Badge>}
        {item.tags.includes("jointed") && (
          <Tooltip>
            <TooltipTrigger render={<Badge variant="outline" />}>Jointed</TooltipTrigger>
            <TooltipContent>Arms bend: this character can gesture and reach</TooltipContent>
          </Tooltip>
        )}
        <Tooltip>
          <TooltipTrigger render={<Badge variant="secondary" />}>Used in {item.uses}</TooltipTrigger>
          <TooltipContent>{item.last_used ? `Last used ${relativeDate(item.last_used)}` : "Not used yet"}</TooltipContent>
        </Tooltip>
        <div className="ml-auto">
          <PaletteSwatches colors={item.palette} size="sm" max={5} />
        </div>
      </div>
    </Card>
  );
}
