"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

// Rendered in Blender (blender/scenes.py). Copy the file into your own public/
// folder and pass src before shipping - do not hotlink the gallery.
const ATLAS = "https://delevski.github.io/finesse/assets/blender/turntable.webp";
const FRAMES = 48;
const COLS = 8;
const ROWS = 6;
const FRICTION = 420; // ms for a throw to lose 63% of its speed

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Turntable - a path-traced product you spin with your finger: it tracks the
 * drag, keeps the throw velocity and coasts to a stop. Greets the viewer with a
 * single slowing turn the first time it scrolls into view.
 */
export function Turntable({
  src = ATLAS,
  label = "סיבוב המוצר",
  hint = "גררו כדי לסובב",
  className,
}: {
  src?: string;
  label?: string;
  hint?: string;
  className?: string;
}) {
  const hostRef = React.useRef<HTMLDivElement>(null);
  const imgRef = React.useRef<HTMLImageElement>(null);
  const spin = React.useRef({ angle: 0, velocity: 0, raf: 0, x: 0, at: 0, greeted: false });
  const [status, setStatus] = React.useState<"loading" | "ready" | "error">("loading");
  const [attempt, setAttempt] = React.useState(0);
  const [touched, setTouched] = React.useState(false);

  // The atlas is one big image behind a square window; a frame is a translate.
  const show = React.useCallback((angle: number) => {
    const s = spin.current;
    s.angle = ((angle % 360) + 360) % 360;
    const i = Math.round((s.angle / 360) * FRAMES) % FRAMES;
    if (imgRef.current)
      imgRef.current.style.transform = `translate(${(-(i % COLS) / COLS) * 100}%, ${(-Math.floor(i / COLS) / ROWS) * 100}%)`;
    imgRef.current?.parentElement?.setAttribute("aria-valuenow", String(Math.round(s.angle) % 360));
  }, []);

  // velocity is degrees per ms; friction eats it exponentially.
  const coast = React.useCallback(() => {
    const s = spin.current;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(Math.max(now - last, 0), 64);
      last = now;
      show(s.angle + s.velocity * dt);
      s.velocity *= Math.exp(-dt / FRICTION);
      if (Math.abs(s.velocity) > 0.004) s.raf = requestAnimationFrame(tick);
    };
    cancelAnimationFrame(s.raf);
    s.raf = requestAnimationFrame(tick);
  }, [show]);

  // A cached image can finish before React attaches onLoad.
  React.useEffect(() => {
    const img = imgRef.current;
    if (img?.complete && img.naturalWidth) setStatus("ready");
  }, [attempt]);

  React.useEffect(() => {
    const host = hostRef.current;
    const s = spin.current;
    if (status !== "ready" || !host) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (!e.isIntersecting || s.greeted || reducedMotion()) return;
        s.greeted = true;
        s.velocity = 360 / FRICTION; // coasts about one full turn
        coast();
      },
      { threshold: 0.6 }
    );
    io.observe(host);
    return () => {
      io.disconnect();
      cancelAnimationFrame(s.raf);
    };
  }, [status, coast]);

  return (
    <div className={cn("grid justify-items-center gap-3", className)} dir="rtl">
      <div ref={hostRef} dir="ltr" className="relative aspect-square w-60">
        {status === "loading" && <div className="absolute inset-6 animate-pulse rounded-full bg-muted motion-reduce:animate-none" />}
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
          <div
            role="slider"
            tabIndex={status === "ready" ? 0 : -1}
            aria-label={label}
            aria-valuemin={0}
            aria-valuemax={359}
            aria-valuenow={0}
            className="absolute inset-0 cursor-grab touch-pan-y select-none overflow-hidden rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring active:cursor-grabbing"
            onPointerDown={(e) => {
              if (status !== "ready") return;
              const s = spin.current;
              cancelAnimationFrame(s.raf);
              e.currentTarget.setPointerCapture(e.pointerId);
              Object.assign(s, { x: e.clientX, at: e.timeStamp, velocity: 0, greeted: true });
              setTouched(true);
            }}
            onPointerMove={(e) => {
              if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
              const s = spin.current;
              const moved = ((e.clientX - s.x) / e.currentTarget.clientWidth) * 270;
              const dt = Math.max(e.timeStamp - s.at, 1);
              s.velocity = s.velocity * 0.6 + (moved / dt) * 0.4;
              s.x = e.clientX;
              s.at = e.timeStamp;
              show(s.angle + moved);
            }}
            onLostPointerCapture={(e) => {
              // A finger that rested before lifting is a placement, not a throw.
              if (e.timeStamp - spin.current.at < 90 && !reducedMotion()) coast();
            }}
            onKeyDown={(e) => {
              const steps: Record<string, number> = { ArrowRight: 15, ArrowUp: 15, ArrowLeft: -15, ArrowDown: -15 };
              const step = steps[e.key];
              if (!step && e.key !== "Home") return;
              e.preventDefault();
              cancelAnimationFrame(spin.current.raf);
              show(step ? spin.current.angle + step : 0);
            }}
          >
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
          </div>
        )}
      </div>
      <p className={cn("text-center text-sm text-muted-foreground transition-opacity duration-300", touched && "opacity-0")}>{hint}</p>
    </div>
  );
}
