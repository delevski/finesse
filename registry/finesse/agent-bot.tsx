"use client";

import * as React from "react";
import type * as Three from "three";
import { cn } from "@/lib/utils";

// Modelled and animated in Blender (blender/scenes.py). Copy both files into
// your own public/ folder and pass src + poster before shipping - do not
// hotlink the gallery. Needs: npm i three && npm i -D @types/three
const MODEL = "https://delevski.github.io/finesse/assets/blender/agent-bot.glb";
const POSTER = "https://delevski.github.io/finesse/assets/blender/agent-bot.webp";

type BotState = "idle" | "thinking" | "done";

const LABELS: Record<BotState, string> = {
  idle: "הסוכן מוכן",
  thinking: "הסוכן חושב",
  done: "הסוכן סיים",
};

/** Any CSS color (hsl, oklch, lab...) as sRGB 0-1: let the browser convert it. */
function readColor(el: Element) {
  const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
  ctx.fillStyle = getComputedStyle(el).color;
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
  return [r / 255, g / 255, b / 255] as const;
}

/**
 * AgentBot - a realtime 3D assistant with three clips baked in Blender. Changing
 * `state` crossfades between them, the head follows the pointer on top of any
 * clip, and the glowing parts take the theme's --primary, live.
 */
export function AgentBot({
  state,
  src = MODEL,
  poster = POSTER,
  labels = LABELS,
  className,
}: {
  state: BotState;
  src?: string;
  poster?: string;
  labels?: Record<BotState, string>;
  className?: string;
}) {
  const hostRef = React.useRef<HTMLDivElement>(null);
  const playRef = React.useRef<(s: BotState) => void>(() => {});
  const stateRef = React.useRef(state);
  const [status, setStatus] = React.useState<"loading" | "ready" | "error" | "static">("loading");
  const [attempt, setAttempt] = React.useState(0);

  React.useEffect(() => {
    stateRef.current = state;
    playRef.current(state);
  }, [state]);

  React.useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let dead = false;
    let cleanup = () => {};

    const init = async () => {
      const [THREE, { GLTFLoader }, { RoomEnvironment }] = await Promise.all([
        import("three"),
        import("three/addons/loaders/GLTFLoader.js"),
        import("three/addons/environments/RoomEnvironment.js"),
      ]);
      const gltf = await new GLTFLoader().loadAsync(src);
      if (dead) return;

      let renderer: Three.WebGLRenderer;
      try {
        renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "low-power" });
      } catch {
        setStatus("static"); // no WebGL: the poster is the component
        return;
      }
      renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
      renderer.toneMapping = THREE.NeutralToneMapping;
      renderer.domElement.className = "absolute inset-0";
      host.appendChild(renderer.domElement);

      const scene = new THREE.Scene();
      const pmrem = new THREE.PMREMGenerator(renderer);
      const room = new RoomEnvironment();
      const env = pmrem.fromScene(room, 0.04);
      scene.environment = env.texture;
      scene.environmentIntensity = 0.7;
      const key = new THREE.DirectionalLight(0xffffff, 1.6);
      key.position.set(-3, 4, 4);
      scene.add(key, gltf.scene);
      const cam = new THREE.PerspectiveCamera(26, 1, 0.1, 30);
      cam.position.set(0, 0.5, 6.8);
      cam.lookAt(0, 0.1, 0);

      // The clips own the Head node, so the pointer turns a parent wrapped around it.
      const look = new THREE.Group();
      const head = gltf.scene.getObjectByName("Head");
      if (head?.parent) {
        head.parent.add(look);
        look.add(head);
      }

      const meshes: Three.Mesh<Three.BufferGeometry, Three.MeshStandardMaterial>[] = [];
      gltf.scene.traverse((o) => {
        if ((o as Three.Mesh).isMesh) meshes.push(o as (typeof meshes)[number]);
      });
      const paint = () => {
        const [r, g, b] = readColor(host);
        for (const { material } of meshes) {
          if (material.name !== "accent") continue;
          material.color.setRGB(r, g, b, THREE.SRGBColorSpace);
          material.emissive.copy(material.color);
          material.emissiveIntensity = 0.7;
        }
      };
      paint();

      const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
      const mixer = new THREE.AnimationMixer(gltf.scene);
      const actions = Object.fromEntries(gltf.animations.map((c) => [c.name, mixer.clipAction(c)]));
      actions.done.setLoop(THREE.LoopOnce, 1);
      actions.done.clampWhenFinished = true;

      const render = () => renderer.render(scene, cam);
      let current: Three.AnimationAction | null = null;
      const play = (s: BotState) => {
        const next = actions[s];
        if (next === current) return;
        if (reduce) {
          // One still per state: the pose changes, nothing moves.
          mixer.stopAllAction();
          next.reset().play();
          mixer.update(s === "done" ? next.getClip().duration : 0);
          render();
        } else {
          next.reset().play();
          if (current) next.crossFadeFrom(current, 0.35, false);
        }
        current = next;
      };
      playRef.current = play;
      play(stateRef.current);

      const pointer = { x: 0, y: 0 };
      const onPointer = (e: PointerEvent) => {
        const r = host.getBoundingClientRect();
        pointer.x = Math.max(-1, Math.min(1, (e.clientX - r.left - r.width / 2) / 400));
        pointer.y = Math.max(-1, Math.min(1, (e.clientY - r.top - r.height / 2) / 400));
      };

      let raf = 0;
      let last = 0;
      const frame = (now: number) => {
        const dt = Math.min(Math.max(now - last, 0) / 1000, 0.05);
        last = now;
        mixer.update(dt);
        const ease = 1 - Math.exp(-dt * 7);
        look.rotation.y += (pointer.x * 0.6 - look.rotation.y) * ease;
        look.rotation.x += (pointer.y * 0.35 - look.rotation.x) * ease;
        render();
        raf = requestAnimationFrame(frame);
      };
      // Pause offscreen and on hidden tabs.
      let visible = false;
      const sync = () => {
        cancelAnimationFrame(raf);
        if (reduce || !visible || document.hidden) return;
        last = performance.now();
        raf = requestAnimationFrame(frame);
      };
      const io = new IntersectionObserver(([e]) => {
        visible = e.isIntersecting;
        sync();
      });
      const ro = new ResizeObserver(() => {
        renderer.setSize(host.clientWidth, host.clientHeight);
        cam.aspect = host.clientWidth / Math.max(host.clientHeight, 1);
        cam.updateProjectionMatrix();
        render();
      });
      // Theme switches repaint the accent without reloading the model.
      const theme = new MutationObserver(() => {
        paint();
        render();
      });

      io.observe(host);
      ro.observe(host);
      theme.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
      document.addEventListener("visibilitychange", sync);
      if (!reduce) addEventListener("pointermove", onPointer, { passive: true });
      setStatus("ready");

      cleanup = () => {
        cancelAnimationFrame(raf);
        io.disconnect();
        ro.disconnect();
        theme.disconnect();
        document.removeEventListener("visibilitychange", sync);
        removeEventListener("pointermove", onPointer);
        playRef.current = () => {};
        mixer.stopAllAction();
        for (const { geometry, material } of meshes) {
          geometry.dispose();
          material.dispose();
        }
        room.dispose();
        env.dispose();
        pmrem.dispose();
        renderer.dispose();
        renderer.domElement.remove();
      };
    };
    init().catch(() => {
      if (!dead) setStatus("error");
    });

    return () => {
      dead = true;
      cleanup();
    };
  }, [src, attempt]);

  return (
    <div className={cn("grid justify-items-center gap-3", className)} dir="rtl">
      <div ref={hostRef} aria-hidden className="relative aspect-square w-64 text-primary">
        {status !== "ready" && (
          <img
            src={poster}
            alt=""
            className={cn("absolute inset-0 h-full w-full", status === "loading" && "animate-pulse motion-reduce:animate-none")}
          />
        )}
      </div>
      <p role="status" className="text-center text-sm text-muted-foreground">
        {labels[state]}
      </p>
      {status === "error" && (
        <button
          type="button"
          onClick={() => {
            setStatus("loading");
            setAttempt((a) => a + 1);
          }}
          className="rounded-lg border bg-card px-3 py-1.5 text-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          התלת-ממד לא נטען - נסו שוב
        </button>
      )}
    </div>
  );
}
