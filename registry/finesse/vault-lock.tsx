"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

// Rendered in Blender (blender/scenes.py). Copy the file into your own public/
// folder and pass src before shipping - do not hotlink the gallery.
const ATLAS = "https://delevski.github.io/finesse/assets/blender/vault-lock.webp";
const FRAMES = 40;
const COLS = 8;
const ROWS = 5;
const FPS = 34;

/**
 * VaultLock - a path-traced padlock that really opens: the dial turns, the ring
 * goes from rose to green, the shackle pops and swings. Flip `unlocked` mid-way
 * and it reverses from the exact frame it is on.
 */
export function VaultLock({
  unlocked,
  src = ATLAS,
  lockedText = "הכספת נעולה",
  unlockedText = "הכספת פתוחה",
  className,
}: {
  unlocked: boolean;
  src?: string;
  lockedText?: string;
  unlockedText?: string;
  className?: string;
}) {
  const imgRef = React.useRef<HTMLImageElement>(null);
  const frame = React.useRef(unlocked ? FRAMES - 1 : 0);
  const [status, setStatus] = React.useState<"loading" | "ready" | "error">("loading");
  const [attempt, setAttempt] = React.useState(0);

  // The atlas is one big image behind a square window; a frame is a translate.
  const show = React.useCallback((f: number) => {
    frame.current = f;
    const i = Math.round(f);
    if (imgRef.current)
      imgRef.current.style.transform = `translate(${(-(i % COLS) / COLS) * 100}%, ${(-Math.floor(i / COLS) / ROWS) * 100}%)`;
  }, []);

  // A cached image can finish before React attaches onLoad.
  React.useEffect(() => {
    const img = imgRef.current;
    if (img?.complete && img.naturalWidth) setStatus("ready");
  }, [attempt]);

  React.useEffect(() => {
    const target = unlocked ? FRAMES - 1 : 0;
    if (status !== "ready" || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      show(target);
      return;
    }
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const step = (Math.min(Math.max(now - last, 0), 64) / 1000) * FPS;
      last = now;
      const left = target - frame.current;
      show(Math.abs(left) <= step ? target : frame.current + Math.sign(left) * step);
      if (frame.current !== target) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [unlocked, status, show]);

  return (
    <div className={cn("grid justify-items-center gap-3", className)} dir="rtl">
      <div dir="ltr" className="relative aspect-square w-52 overflow-hidden">
        {status === "loading" && <div className="absolute inset-6 animate-pulse rounded-2xl bg-muted motion-reduce:animate-none" />}
        {status === "error" ? (
          <button
            type="button"
            onClick={() => {
              setStatus("loading");
              setAttempt((a) => a + 1);
            }}
            className="absolute inset-6 rounded-2xl border bg-card text-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            הטעינה נכשלה - נסו שוב
          </button>
        ) : (
          <img
            key={attempt}
            ref={imgRef}
            src={src}
            alt=""
            draggable={false}
            onLoad={() => setStatus("ready")}
            onError={() => setStatus("error")}
            style={{ width: `${COLS * 100}%` }}
            className={cn("absolute left-0 top-0 max-w-none transition-opacity duration-300 will-change-transform", status === "ready" ? "opacity-100" : "opacity-0")}
          />
        )}
      </div>
      <p role="status" className="text-center text-sm text-muted-foreground">
        {unlocked ? unlockedText : lockedText}
      </p>
    </div>
  );
}
