import { AudioLines, Mic, Mountain, Package, Palette, Users, type LucideIcon } from "lucide-react";
import type { LibraryKind } from "@/lib/api/types";

export interface KindConfig {
  kind: LibraryKind;
  label: string;
  icon: LucideIcon;
  description: string;
  layout: "grid" | "list";
  previewAspect: "aspect-[2/3]" | "aspect-[9/16]" | "aspect-square";
  hasLooks: boolean;
}

export const KINDS: KindConfig[] = [
  { kind: "cast", label: "Cast", icon: Users, description: "The characters who appear across your reels.", layout: "grid", previewAspect: "aspect-[2/3]", hasLooks: true },
  { kind: "sets", label: "Sets", icon: Mountain, description: "The backgrounds and locations your scenes play out in.", layout: "grid", previewAspect: "aspect-[9/16]", hasLooks: true },
  { kind: "props", label: "Props", icon: Package, description: "Objects characters hold, wear and interact with.", layout: "grid", previewAspect: "aspect-square", hasLooks: true },
  { kind: "looks", label: "Looks", icon: Palette, description: "Visual styles that give a series its colour and mood.", layout: "grid", previewAspect: "aspect-[9/16]", hasLooks: false },
  { kind: "voices", label: "Voices", icon: Mic, description: "Narration voices and their delivery settings.", layout: "list", previewAspect: "aspect-square", hasLooks: false },
  { kind: "sounds", label: "Sounds", icon: AudioLines, description: "Sound effects and music hits used in your reels.", layout: "list", previewAspect: "aspect-square", hasLooks: false },
];

const BY_KIND = Object.fromEntries(KINDS.map((k) => [k.kind, k])) as Record<LibraryKind, KindConfig>;

export function isLibraryKind(x: unknown): x is LibraryKind {
  return typeof x === "string" && x in BY_KIND;
}

export function kindConfig(kind: LibraryKind): KindConfig {
  return BY_KIND[kind];
}
