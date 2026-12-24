// Drawn on top of the page while recording: cursor with halo and trail, click ripple, self-drawing
// circle and arrow, spotlight, and pop-in icons. It runs inside the browser (Playwright serialises
// this function), so it must not use anything from this module. Nothing here touches app code.
export function overlay() {
  if (window.__fx) return;
  const NS = "http://www.w3.org/2000/svg";
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const fx = (window.__fx = { pos: { x: 640, y: 360 } });
  try {
    const saved = JSON.parse(sessionStorage.getItem("__fxpos") || "null");
    if (saved) fx.pos = saved;
  } catch {
    // no saved position: start in the middle
  }

  const root = document.createElement("div");
  root.id = "__fx";
  root.style.cssText =
    "position:fixed;inset:0;z-index:2147483647;pointer-events:none;overflow:hidden;font-family:'Segoe UI',Inter,Arial,sans-serif";
  const style = document.createElement("style");
  style.textContent = `
    @keyframes __ripple{from{transform:translate(-50%,-50%) scale(.25);opacity:.95}to{transform:translate(-50%,-50%) scale(1);opacity:0}}
    @keyframes __dot{from{transform:translate(-50%,-50%) scale(1);opacity:.9}to{transform:translate(-50%,-50%) scale(.2);opacity:0}}
    @keyframes __pop{0%{transform:scale(0) rotate(-16deg);opacity:0}45%{transform:scale(1.28) rotate(5deg);opacity:1}68%{transform:scale(.92) rotate(-2deg)}86%{transform:scale(1.05)}100%{transform:scale(1) rotate(0)}}
    @keyframes __fly{0%{transform:translate(-420px,-160px) rotate(-30deg) scale(.5);opacity:0}60%{transform:translate(8px,4px) rotate(6deg) scale(1.1);opacity:1}100%{transform:none}}
    @keyframes __out{to{transform:translateY(-14px) scale(.9);opacity:0}}
    @keyframes __lab{from{transform:translateX(-10px);opacity:0}to{transform:none;opacity:1}}`;
  root.appendChild(style);

  const canvas = document.createElement("canvas");
  canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%";
  root.appendChild(canvas);
  const halo = document.createElement("div");
  halo.style.cssText =
    "position:absolute;left:0;top:0;width:56px;height:56px;margin:-28px 0 0 -28px;border-radius:50%;background:rgba(243,224,122,.5);will-change:transform";
  root.appendChild(halo);
  const cursor = document.createElement("div");
  cursor.style.cssText = "position:absolute;left:0;top:0;width:36px;height:36px;will-change:transform;filter:drop-shadow(0 2px 4px rgba(20,33,28,.35))";
  cursor.innerHTML =
    '<svg xmlns="' + NS + '" width="36" height="36" viewBox="0 0 24 24"><path d="M3 2l7.5 19 2.6-7.6L21 10.8z" fill="#14211C" stroke="#fff" stroke-width="1.7" stroke-linejoin="round"/></svg>';
  root.appendChild(cursor);
  const mount = () => document.documentElement?.appendChild(root);
  mount();

  const trail = [];
  let glide = null;
  let last = { x: -1, y: -1 };
  const draw = (now) => {
    if (glide) {
      const k = ease(Math.min(1, (now - glide.t0) / glide.ms));
      const bend = Math.sin(Math.PI * k) * glide.bend;
      fx.pos = {
        x: glide.from.x + (glide.to.x - glide.from.x) * k + glide.nx * bend,
        y: glide.from.y + (glide.to.y - glide.from.y) * k + glide.ny * bend,
      };
      if (k >= 1) {
        const done = glide.resolve;
        glide = null;
        try {
          sessionStorage.setItem("__fxpos", JSON.stringify(fx.pos));
        } catch {
          // pages without storage (the cards) keep the position in memory only
        }
        done();
      }
    }
    if (!root.isConnected) mount();
    cursor.style.transform = `translate(${fx.pos.x - 4.5}px,${fx.pos.y - 3}px)`;
    halo.style.transform = `translate(${fx.pos.x}px,${fx.pos.y}px)`;
    if (fx.pos.x !== last.x || fx.pos.y !== last.y) {
      trail.push({ x: fx.pos.x, y: fx.pos.y, t: now });
      last = { ...fx.pos };
    }
    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(window.innerWidth * dpr);
    const h = Math.round(window.innerHeight * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const g = canvas.getContext("2d");
    g.clearRect(0, 0, w, h);
    while (trail.length && now - trail[0].t > 300) trail.shift();
    g.lineCap = "round";
    for (let i = 1; i < trail.length; i++) {
      const age = (now - trail[i].t) / 300;
      g.strokeStyle = `rgba(15,74,88,${0.28 * (1 - age)})`;
      g.lineWidth = (3 + 9 * (1 - age)) * dpr;
      g.beginPath();
      g.moveTo(trail[i - 1].x * dpr, trail[i - 1].y * dpr);
      g.lineTo(trail[i].x * dpr, trail[i].y * dpr);
      g.stroke();
    }
    requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);

  fx.glide = (x, y, ms) =>
    new Promise((resolve) => {
      const from = { ...fx.pos };
      const dx = x - from.x;
      const dy = y - from.y;
      const dist = Math.hypot(dx, dy) || 1;
      const side = dx >= 0 ? 1 : -1;
      glide = {
        from,
        to: { x, y },
        ms,
        t0: performance.now(),
        resolve,
        bend: Math.min(46, dist * 0.07) * side,
        nx: -dy / dist,
        ny: dx / dist,
      };
    });

  const add = (el) => {
    root.appendChild(el);
    return el;
  };
  const fade = (el, after, ms = 320) =>
    setTimeout(() => {
      el.animate([{ opacity: 1 }, { opacity: 0 }], { duration: ms, fill: "forwards" }).onfinish = () => el.remove();
    }, after);

  fx.ripple = (x, y) => {
    const ring = add(document.createElement("div"));
    ring.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:76px;height:76px;border-radius:50%;border:3px solid #0F4A58;background:rgba(243,224,122,.45);animation:__ripple .55s ease-out forwards`;
    const dot = add(document.createElement("div"));
    dot.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:22px;height:22px;border-radius:50%;background:#0F4A58;animation:__dot .3s ease-out forwards`;
    setTimeout(() => {
      ring.remove();
      dot.remove();
    }, 700);
  };

  const svgRoot = () => {
    const svg = document.createElementNS(NS, "svg");
    svg.style.cssText = "position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible";
    return add(svg);
  };
  const stroke = (path, color, width) => {
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", color);
    path.setAttribute("stroke-width", width);
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
  };
  const drawIn = (path, ms) => {
    const len = path.getTotalLength();
    path.style.strokeDasharray = `${len}`;
    path.animate([{ strokeDashoffset: len }, { strokeDashoffset: 0 }], {
      duration: ms,
      easing: "cubic-bezier(.3,.7,.2,1)",
      fill: "forwards",
    });
  };

  /** A hand-drawn loop that draws itself around a rectangle, then fades. `snug` stays within 7 px of it, for crowded text. */
  fx.circle = (r, { color = "#F3E07A", hold = 1800, pad = 16, draw = 650, width = 5, snug = false } = {}) => {
    if (snug) [pad, width] = [2.8, 2.5];
    const svg = svgRoot();
    const cx = r.x + r.width / 2;
    const cy = r.y + r.height / 2;
    const rx = r.width / 2 + pad * 1.6;
    const ry = Math.max(r.height / 2 + pad, snug ? 0 : 17);
    const turns = 1.08;
    const round = snug ? 0.3 : 0.62; // smaller is closer to a rectangle, which clears the first and last letter
    const n = 110;
    let d = "";
    for (let i = 0; i <= n; i++) {
      const a = -2.2 + (i / n) * Math.PI * 2 * turns;
      const grow = snug ? 1 : 1 + 0.06 * (i / n);
      const c = Math.cos(a);
      const s = Math.sin(a);
      const px = cx + rx * grow * Math.sign(c) * Math.pow(Math.abs(c), round);
      const py = cy + ry * grow * Math.sign(s) * Math.pow(Math.abs(s), round);
      d += `${i ? "L" : "M"}${px.toFixed(1)} ${py.toFixed(1)}`;
    }
    // A slightly wider petrol line underneath keeps the yellow readable on white paper.
    const lines = color === "#F3E07A" ? [["#0F4A58", width + (snug ? 1.5 : 3)], [color, width]] : [[color, width]];
    for (const [c, w] of lines) {
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", d);
      stroke(path, c, w);
      svg.appendChild(path);
      drawIn(path, draw);
    }
    fade(svg, draw + hold);
  };

  /** A yellow highlighter stroke across a rectangle. It multiplies with the page, so the text stays on top. */
  fx.highlight = (r, { hold = 1800, draw = 500 } = {}) => {
    const el = document.createElement("div");
    el.style.cssText = `position:fixed;z-index:2147483646;pointer-events:none;left:${r.x - 3}px;top:${r.y - 1}px;width:${r.width + 6}px;height:${r.height + 2}px;border-radius:3px;background:#F3E07A;mix-blend-mode:multiply;transform-origin:left`;
    // Outside the overlay's own layer: the blend only reaches the page from there.
    document.documentElement.appendChild(el);
    el.animate([{ transform: "scaleX(0)" }, { transform: "none" }], { duration: draw, easing: "ease-out" });
    fade(el, draw + hold);
  };

  /** A curved arrow that draws itself from one point to another. */
  fx.arrow = (from, to, { color = "#C27A12", hold = 1800, draw = 550 } = {}) => {
    const svg = svgRoot();
    const mx = (from.x + to.x) / 2 + (to.y - from.y) * 0.18;
    const my = (from.y + to.y) / 2 - (to.x - from.x) * 0.18;
    const ang = Math.atan2(to.y - my, to.x - mx);
    const head = (da) => `M${to.x} ${to.y}L${to.x - 22 * Math.cos(ang + da)} ${to.y - 22 * Math.sin(ang + da)}`;
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", `M${from.x} ${from.y}Q${mx} ${my} ${to.x} ${to.y}${head(0.5)}${head(-0.5)}`);
    stroke(path, color, 6);
    svg.appendChild(path);
    drawIn(path, draw);
    fade(svg, draw + hold);
  };

  /** Dims everything except the rectangle. */
  fx.spot = (r, { hold = 2200, pad = 14 } = {}) => {
    const el = add(document.createElement("div"));
    el.style.cssText = `position:absolute;left:${r.x - pad}px;top:${r.y - pad}px;width:${r.width + pad * 2}px;height:${r.height + pad * 2}px;border-radius:18px;box-shadow:0 0 0 4000px rgba(20,33,28,.38),0 0 0 2px rgba(255,255,255,.6);opacity:0;transition:opacity .4s ease`;
    requestAnimationFrame(() => requestAnimationFrame(() => (el.style.opacity = "1")));
    setTimeout(() => (el.style.opacity = "0"), hold);
    setTimeout(() => el.remove(), hold + 500);
  };

  /** A flat icon that pops in with a bounce, then floats away. */
  fx.icon = ({ svg, x, y, accent = "#F3E07A", label = "", fly = false, hold = 1500 }) => {
    const wrap = add(document.createElement("div"));
    wrap.style.cssText = `position:absolute;left:${x}px;top:${y}px;transform:translate(-50%,-50%);display:flex;align-items:center;gap:12px`;
    const badge = document.createElement("div");
    badge.style.cssText = `position:relative;width:104px;height:104px;border-radius:50%;background:#0F4A58;border:4px solid ${accent};box-shadow:0 8px 24px rgba(20,33,28,.25);display:flex;align-items:center;justify-content:center;animation:${fly ? "__fly .7s cubic-bezier(.2,.8,.2,1)" : "__pop .55s cubic-bezier(.3,1.4,.5,1)"} both`;
    badge.innerHTML = `<svg xmlns="${NS}" width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${svg}</svg>`;
    wrap.appendChild(badge);
    if (label) {
      const pill = document.createElement("div");
      pill.textContent = label;
      pill.style.cssText = `font:700 34px 'Segoe UI',Arial,sans-serif;color:#fff;background:#0F4A58;border:3px solid ${accent};border-radius:999px;padding:6px 20px;animation:__lab .4s .25s ease both`;
      wrap.appendChild(pill);
    }
    setTimeout(() => {
      wrap.style.animation = "__out .35s ease forwards";
    }, hold);
    setTimeout(() => wrap.remove(), hold + 450);
  };

  fx.scroll = (target, dy, ms) =>
    new Promise((resolve) => {
      const el = target === "window" ? null : document.querySelector(target);
      const start = el ? el.scrollTop : window.scrollY;
      const t0 = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - t0) / ms);
        const y = start + dy * ease(t);
        if (el) el.scrollTop = y;
        else window.scrollTo(0, y);
        if (t < 1) requestAnimationFrame(step);
        else resolve();
      };
      requestAnimationFrame(step);
    });

  fx.nudge = () => {
    halo.style.opacity = halo.style.opacity === "0.99" ? "1" : "0.99";
  };
}
