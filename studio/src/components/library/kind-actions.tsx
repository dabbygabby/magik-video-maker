import type { LibraryKind } from "@/lib/api/types";
import { AddVoiceDialog } from "./add-voice-dialog";
import { FindSoundsDialog } from "./find-sounds-dialog";
import { NewCharacterDialog } from "./new-character-dialog";
import { NewLookDialog } from "./new-look-dialog";

/** The primary toolbar action for a kind (if it has one). */
export function KindActions({ kind }: { kind: LibraryKind }) {
  if (kind === "cast") return <NewCharacterDialog />;
  if (kind === "looks") return <NewLookDialog />;
  if (kind === "voices") return <AddVoiceDialog />;
  if (kind === "sounds") return <FindSoundsDialog />;
  return null;
}
