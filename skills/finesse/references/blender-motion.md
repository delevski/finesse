# Blender motion: real 3D in an app UI

For the one place on a screen that deserves a real object: an empty state, an unlock, a product, an assistant. It counts as the screen's signature animation (`advanced-motion.md`, rule 1), and every rule there still binds.

Working examples: `agent-bot`, `vault-lock`, `parcel-box`, `turntable` in `registry/finesse/`, all built by `blender/scenes.py` in the [finesse repo](https://github.com/delevski/finesse).

## 1. Rendered atlas or realtime GLB?

| | Rendered atlas | Realtime GLB |
| --- | --- | --- |
| Looks like | The Blender render: soft shadows, real reflections | Good PBR, no path tracing |
| Runtime | One `<img>` and a CSS transform | Three.js + loader + a WebGL context |
| Motion | One timeline: play, reverse, scrub | Many clips, blended, plus live input |
| Theme colors | Baked in; a new brand means a new render | Read from tokens at runtime |
| Pick it when | The motion is A to B, or a spin | It has moods, or reacts to the pointer |

If the motion is a straight line between two states, render it. Reach for WebGL only when the object has to respond.

## 2. Script the scene, do not click it

Keep the model as a Python file in the repo and run Blender headless. The result is reviewable, and changing a color or an angle is a one-line diff.

```bash
blender --background --python blender/scenes.py -- vault-lock --preview --out /tmp/look
```

- **A pose is a pure function of the frame.** `pose(i)` sets every transform from `i`; no hidden keyframe state, any frame renders alone.
- **Preview first.** 300 px, 24 samples, every sixth frame. Look at the images before spending minutes on the final.
- **Animate like UI, not like film.** About a second. Anticipation (a dip before the pop), overlap (each part starts before the last one lands), a spring that settles exactly on its end value.
- **Hold still at both ends.** The first and last frames are resting states users stare at; compose those two first.
- **Transparent film, no baked floor shadow.** It has to sit on light and dark cards alike.
- **Give metal something to reflect.** Large area lights plus a gradient world; flat grey makes chrome look like plastic.
- **Fix the noise seed and denoise.** Grain that changes per frame reads as flicker when scrubbed.
- **View transform `Khronos PBR Neutral`**, so brand colors survive the render.

## 3. Playing an atlas

Pack all frames into one WebP. One request, and scrubbing never waits for the network. The atlas sits behind a square window with `overflow: hidden`, and a frame is a `translate` - compositor only, unlike `background-position`:

```tsx
<div dir="ltr" className="relative aspect-square w-52 overflow-hidden">
  <img ref={img} src={src} alt="" style={{ width: `${COLS * 100}%` }} className="absolute left-0 top-0 max-w-none" />
</div>

img.style.transform = `translate(${(-(i % COLS) / COLS) * 100}%, ${(-Math.floor(i / COLS) / ROWS) * 100}%)`;
```

- `dir="ltr"` on the window: in RTL the oversized image would anchor to the wrong side. This is a coordinate system, not layout.
- Drive it by time, not by ticks, and always move from the current frame toward the target. A click mid-way then reverses instead of jumping.
- A spin is a `role="slider"` with arrow keys, and `touch-action: pan-y` so the page still scrolls.

## 4. Exporting a GLB with clips

- One NLA track per clip, with the same track name on every animated object, exported with `export_animation_mode="NLA_TRACKS"`. Each name arrives as one `AnimationClip`.
- Loops must end on the pose they start from. One-shots use `LoopOnce` and `clampWhenFinished`.
- Name the brand material (`accent`) and repaint it from the token at runtime. Let a 2D canvas convert the computed color: tokens may be `oklch()`, which `THREE.Color` does not parse.
- To add live input over a clip, wrap the node in a `Group` and turn the group. Writing to the node itself fights the mixer.
- Render a poster with the same camera. It holds the spot while loading, and it is the fallback without WebGL.

## 5. Budget and fallback checklist

- [ ] Atlas under 400 KB and under 4096 px on each side. Decoded memory is width x height x 4: 3360 x 2520 is about 34 MB, so one atlas per screen.
- [ ] GLB under 300 KB, no textures unless they are visible at the size shown.
- [ ] Loads near the viewport, not at page start; skeleton or poster until it is ready, retry on failure.
- [ ] `prefers-reduced-motion`: jump to the end state. The state change still shows, nothing plays.
- [ ] Realtime loop pauses offscreen and on hidden tabs; geometry, materials, environment and renderer disposed on unmount.
- [ ] State is also written as text (`role="status"`); the object is decoration to a screen reader.
- [ ] Assets served from the project's own `public/`, never hotlinked from the gallery.
