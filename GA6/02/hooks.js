// Injected into every frame before the page's own scripts (Playwright add_init_script).
// It records what a person would see in tooltips without changing what the page does:
//   ct   text drawn on a <canvas> (fillText / strokeText), in CSS px relative to the canvas
//   mut  DOM text that appeared or changed (tooltips, labels), with the element's box
//   json/atob/decode/decrypt/resp/worker  data the page decoded at runtime
// Every entry carries m = the pointer/keyboard event count when it was logged, so the
// text that appears after one mouse position can be grouped together.
(() => {
  if (window.__nc) return;
  const MAX_ENTRIES = 200000;
  const MAX_TEXT = 400000;
  const log = [];
  const state = { log, frame: 0, m: 0, mx: -1, my: -1, phase: "load", shadows: [], canvasEls: new Map(), dropped: 0 };
  try {
    Object.defineProperty(window, "__nc", { value: state, enumerable: false });
  } catch (e) {
    return;
  }
  let seq = 0;
  const now = () => Math.round(performance.now() * 10) / 10;
  const cut = (s) => (typeof s === "string" && s.length > MAX_TEXT ? s.slice(0, MAX_TEXT) : s);
  const push = (k, data) => {
    if (log.length >= MAX_ENTRIES) {
      state.dropped++;
      return;
    }
    log.push(Object.assign({ i: seq++, t: now(), k, m: state.m, f: state.frame, p: state.phase }, data));
  };

  // Replace a method with a Proxy so toString() still looks native.
  const owner = (obj, name) => {
    let o = obj;
    while (o && !Object.prototype.hasOwnProperty.call(o, name)) o = Object.getPrototypeOf(o);
    return o;
  };
  const wrap = (obj, name, handler) => {
    try {
      const o = owner(obj, name);
      if (!o) return;
      const d = Object.getOwnPropertyDescriptor(o, name);
      if (!d || typeof d.value !== "function") return;
      const orig = d.value;
      d.value = new Proxy(orig, { apply: (target, self, args) => handler(target, self, args) });
      Object.defineProperty(o, name, d);
    } catch (e) {}
  };

  // Count input events (capture phase on window runs before the page's listeners).
  const bump = (e) => {
    state.m++;
    if (e && typeof e.clientX === "number") {
      state.mx = e.clientX;
      state.my = e.clientY;
    }
  };
  for (const type of ["pointermove", "pointerdown", "keydown", "focusin", "wheel", "touchstart"]) {
    try {
      window.addEventListener(type, bump, { capture: true, passive: true });
    } catch (e) {}
  }

  wrap(window, "requestAnimationFrame", (target, self, args) => {
    const cb = args[0];
    if (typeof cb !== "function") return Reflect.apply(target, self, args);
    return Reflect.apply(target, self, [
      function (ts) {
        state.frame++;
        return cb.call(this, ts);
      },
    ]);
  });

  // ---- canvas text ----
  const canvasIds = new WeakMap();
  let nextCanvas = 0;
  const canvasId = (c) => {
    if (!c) return "";
    if (!canvasIds.has(c)) {
      const id = `${c.id || "canvas"}#${nextCanvas++}`;
      canvasIds.set(c, id);
      state.canvasEls.set(id, c);
    }
    return canvasIds.get(c);
  };
  const hookCanvas = (proto) => {
    if (!proto) return;
    for (const fn of ["fillText", "strokeText"]) {
      wrap(proto, fn, (target, ctx, args) => {
        try {
          const text = String(args[0]);
          const x = +args[1] || 0;
          const y = +args[2] || 0;
          let tx = x;
          let ty = y;
          if (ctx.getTransform) {
            const t = ctx.getTransform();
            tx = t.a * x + t.c * y + t.e;
            ty = t.b * x + t.d * y + t.f;
          }
          const c = ctx.canvas;
          let cx = tx;
          let cy = ty;
          if (c && c.getBoundingClientRect && c.width && c.height) {
            const r = c.getBoundingClientRect();
            if (r.width && r.height) {
              cx = (tx * r.width) / c.width;
              cy = (ty * r.height) / c.height;
            }
          }
          push("ct", {
            s: text,
            x: Math.round(cx * 10) / 10,
            y: Math.round(cy * 10) / 10,
            cid: canvasId(c),
            font: String(ctx.font || ""),
            align: String(ctx.textAlign || ""),
            fill: typeof ctx.fillStyle === "string" ? ctx.fillStyle : "pattern",
          });
        } catch (e) {}
        return Reflect.apply(target, ctx, args);
      });
    }
  };
  hookCanvas(window.CanvasRenderingContext2D && CanvasRenderingContext2D.prototype);
  hookCanvas(window.OffscreenCanvasRenderingContext2D && OffscreenCanvasRenderingContext2D.prototype);

  // ---- DOM text changes (tooltips) ----
  const lastText = new WeakMap();
  const textOf = (el) => {
    if (!el) return "";
    try {
      const s = typeof el.innerText === "string" ? el.innerText : el.textContent;
      return (s || "").trim();
    } catch (e) {
      return (el.textContent || "").trim();
    }
  };
  const boxOf = (el) => {
    try {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      const vis = r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "none" && +cs.opacity > 0.05;
      return { tag: el.tagName, cls: String(typeof el.className === "string" ? el.className : (el.className && el.className.baseVal) || "").slice(0, 120), vis, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
    } catch (e) {
      return { tag: el && el.tagName };
    }
  };
  // The tooltip's root: the highest of the next 3 ancestors whose text is still short.
  const containerText = (el) => {
    let best = "";
    let node = el;
    for (let i = 0; i < 4 && node && node.nodeType === 1; i++) {
      if (/^(BODY|HTML)$/.test(node.tagName)) break;
      const s = textOf(node);
      if (s.length > 400) break;
      if (s) best = s;
      node = node.parentElement || (node.getRootNode && node.getRootNode().host) || null;
    }
    return best;
  };
  const observer = new MutationObserver((records) => {
    for (const rec of records) {
      const el = rec.target && (rec.target.nodeType === 1 ? rec.target : rec.target.parentElement);
      if (!el || /^(HTML|BODY|HEAD)$/.test(el.tagName)) continue; // page-level changes are not tooltips
      const s = textOf(el);
      if (!s || s.length > 1500) continue;
      if (rec.type === "attributes" && lastText.get(el) === s && rec.attributeName !== "aria-label" && rec.attributeName !== "title") continue;
      lastText.set(el, s);
      push("mut", Object.assign({ type: rec.type, attr: rec.attributeName || "", s, ps: containerText(el) }, boxOf(el)));
    }
  });
  const observe = (root) => {
    try {
      observer.observe(root, {
        subtree: true,
        childList: true,
        characterData: true,
        attributes: true,
        attributeFilter: ["style", "class", "hidden", "open", "aria-hidden", "aria-label", "title", "data-value", "data-tooltip", "data-tip", "opacity", "visibility", "display"],
      });
    } catch (e) {}
  };
  observe(document);

  wrap(Element.prototype, "attachShadow", (target, el, args) => {
    const init = Object.assign({}, args[0] || {}, { mode: "open" });
    const root = Reflect.apply(target, el, [init]);
    state.shadows.push(root);
    observe(root);
    return root;
  });

  // ---- data the page decodes at runtime ----
  wrap(JSON, "parse", (target, self, args) => {
    const out = Reflect.apply(target, self, args);
    try {
      if (typeof args[0] === "string" && args[0].length > 15) push("json", { s: cut(args[0]) });
    } catch (e) {}
    return out;
  });
  wrap(window, "atob", (target, self, args) => {
    const out = Reflect.apply(target, self, args);
    try {
      if (typeof out === "string" && out.length > 15) push("atob", { s: cut(out) });
    } catch (e) {}
    return out;
  });
  if (window.TextDecoder) {
    wrap(TextDecoder.prototype, "decode", (target, self, args) => {
      const out = Reflect.apply(target, self, args);
      try {
        if (typeof out === "string" && out.length > 15) push("decode", { s: cut(out) });
      } catch (e) {}
      return out;
    });
  }
  if (window.SubtleCrypto) {
    wrap(SubtleCrypto.prototype, "decrypt", (target, self, args) => {
      const p = Reflect.apply(target, self, args);
      try {
        return p.then((buf) => {
          try {
            push("decrypt", { s: cut(new TextDecoder().decode(buf)) });
          } catch (e) {}
          return buf;
        });
      } catch (e) {
        return p;
      }
    });
  }
  if (window.Response) {
    wrap(Response.prototype, "text", (target, self, args) =>
      Reflect.apply(target, self, args).then((s) => {
        try {
          push("resp", { u: self.url, s: cut(s) });
        } catch (e) {}
        return s;
      }),
    );
    wrap(Response.prototype, "json", (target, self, args) =>
      Reflect.apply(target, self, args).then((j) => {
        try {
          push("resp", { u: self.url, s: cut(JSON.stringify(j)) });
        } catch (e) {}
        return j;
      }),
    );
  }
  if (window.Worker) {
    const OrigWorker = window.Worker;
    try {
      window.Worker = new Proxy(OrigWorker, {
        construct(target, args, newTarget) {
          const w = Reflect.construct(target, args, newTarget);
          try {
            w.addEventListener("message", (e) => {
              try {
                push("worker", { s: cut(typeof e.data === "string" ? e.data : JSON.stringify(e.data)) });
              } catch (x) {}
            });
          } catch (x) {}
          return w;
        },
      });
    } catch (e) {}
  }
})();
