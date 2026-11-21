import { useState } from "react";
import { ImageOff } from "lucide-react";
import { cn } from "cn";

interface Props {
  src: string | null;
  alt: string;
  aspect: string;
  className?: string;
  /** Shown instead of the image (e.g. a spinner for a drawing in progress). */
  children?: React.ReactNode;
}

export function MediaFrame({ src, alt, aspect, className, children }: Props) {
  const [failed, setFailed] = useState<string | null>(null);
  const broken = !src || failed === src;
  return (
    <div className={cn("flex w-full shrink-0 items-center justify-center overflow-hidden rounded-md bg-muted", aspect, className)}>
      {children ? (
        children
      ) : broken ? (
        <ImageOff className="size-6 text-muted-foreground/60" aria-label="No preview" />
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt={alt}
          loading="lazy"
          onError={() => setFailed(src)}
          className="size-full object-contain p-2"
        />
      )}
    </div>
  );
}
