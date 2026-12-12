// Evaluated in each frame after the chart loads. Returns plain JSON:
//   text     visible text of the page (shadow roots included)
//   elements DOM elements with text, attributes, pseudo-element content and boxes
//   libs     data held by common chart libraries (Chart.js, ECharts, Plotly, Highcharts, ApexCharts, D3, React)
//   globals  non-standard window globals (page data left in global variables)
() => {
  const LIMIT_ELEMENTS = 25000;
  // JSON-safe copy with depth/size limits and cycle protection.
  const clone = (value, depth = 0, stack = new Set()) => {
    if (value === null) return null;
    const type = typeof value;
    if (type === "number") return Number.isFinite(value) ? value : String(value);
    if (type === "string") return value.length > 20000 ? value.slice(0, 20000) : value;
    if (type === "boolean") return value;
    if (type === "bigint") return String(value);
    if (type !== "object") return undefined;
    if (depth > 7 || stack.has(value)) return undefined;
    if (typeof Node !== "undefined" && value instanceof Node) return undefined;
    if (value === window) return undefined;
    if (value instanceof Date) return value.toISOString();
    stack.add(value);
    try {
      if (Array.isArray(value) || ArrayBuffer.isView(value)) {
        const out = [];
        const n = Math.min(value.length, 5000);
        for (let i = 0; i < n; i++) {
          const c = clone(value[i], depth + 1, stack);
          out.push(c === undefined ? null : c);
        }
        return out;
      }
      if (value instanceof Map) return clone(Object.fromEntries(value), depth + 1, stack);
      if (value instanceof Set) return clone([...value], depth + 1, stack);
      const out = {};
      let n = 0;
      for (const key of Object.keys(value)) {
        if (n++ > 400) break;
        let c;
        try {
          c = clone(value[key], depth + 1, stack);
        } catch (e) {
          c = undefined;
        }
        if (c !== undefined) out[key] = c;
      }
      return out;
    } finally {
      stack.delete(value);
    }
  };

  // Every element, including those inside (forced-open) shadow roots.
  const all = [];
  const walk = (root, depth) => {
    for (const el of root.querySelectorAll("*")) {
      all.push([el, depth]);
      if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
    }
  };
  walk(document, 0);

  const keepTags = new Set(["canvas", "svg", "rect", "circle", "path", "text", "tspan", "img", "iframe", "table", "td", "th", "title", "desc", "area", "line", "polyline", "polygon", "ellipse", "use", "g", "foreignobject"]);
  const elements = [];
  const boxes = [];
  for (const [el, depth] of all) {
    if (elements.length >= LIMIT_ELEMENTS) break;
    const tag = el.tagName.toLowerCase();
    if (tag === "script" || tag === "style" || tag === "noscript" || tag === "link" || tag === "meta") {
      if (tag === "script" && !el.src && el.textContent.length) elements.push({ tag, own: el.textContent.slice(0, 200000), attrs: { type: el.type || "" }, depth });
      continue;
    }
    let own = "";
    for (const n of el.childNodes) if (n.nodeType === 3) own += n.nodeValue;
    own = own.replace(/\s+/g, " ").trim();
    const attrs = {};
    for (const a of el.attributes) {
      if (a.name === "style" || a.name === "class" || a.name === "id" || a.name === "d" || a.name === "points") continue;
      if (a.value && a.value.length < 4000) attrs[a.name] = a.value;
    }
    let r = { x: 0, y: 0, width: 0, height: 0 };
    let vis = false;
    let before = "";
    let after = "";
    try {
      r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      vis = r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "none" && +cs.opacity > 0.05;
      const b = getComputedStyle(el, "::before").content;
      const a = getComputedStyle(el, "::after").content;
      if (b && b !== "none" && b !== "normal") before = b;
      if (a && a !== "none" && a !== "normal") after = a;
    } catch (e) {}
    const rec = {
      tag,
      id: el.id || "",
      cls: String(typeof el.className === "string" ? el.className : (el.className && el.className.baseVal) || "").slice(0, 160),
      own,
      attrs,
      x: Math.round((r.x + scrollX) * 10) / 10,
      y: Math.round((r.y + scrollY) * 10) / 10,
      w: Math.round(r.width * 10) / 10,
      h: Math.round(r.height * 10) / 10,
      vis,
      depth,
    };
    if (before) rec.before = before;
    if (after) rec.after = after;
    // D3 binds data to elements; React keeps props on them.
    try {
      if (el.__data__ !== undefined) rec.data = clone(el.__data__, 3);
    } catch (e) {}
    try {
      for (const key of Object.keys(el)) {
        if (key.startsWith("__reactProps")) {
          const p = el[key] || {};
          const picked = {};
          for (const k of ["payload", "data", "value", "datum", "label", "name", "x", "y", "dataKey", "index", "title"]) if (p[k] !== undefined) picked[k] = clone(p[k], 3);
          if (Object.keys(picked).length) rec.react = picked;
        }
      }
    } catch (e) {}
    if (own || Object.keys(attrs).length || before || after || keepTags.has(tag) || rec.data !== undefined || rec.react) elements.push(rec);
    if ((tag === "canvas" || tag === "svg" || tag === "img" || tag === "iframe") && r.width * r.height > 2000) boxes.push({ tag, id: el.id || "", x: rec.x, y: rec.y, w: rec.w, h: rec.h, vis });
  }

  // Visible text including shadow roots.
  const texts = [];
  try {
    texts.push(document.body ? document.body.innerText : "");
  } catch (e) {}
  for (const [el] of all) {
    if (el.shadowRoot) {
      try {
        const s = [...el.shadowRoot.children].map((c) => c.innerText || c.textContent || "").join("\n");
        if (s.trim()) texts.push(s);
      } catch (e) {}
    }
  }

  // Chart libraries.
  const libs = {};
  const tryLib = (name, fn) => {
    try {
      const v = fn();
      if (v !== undefined && v !== null) libs[name] = clone(v, 0);
    } catch (e) {
      libs[name + "_error"] = String(e).slice(0, 200);
    }
  };
  if (window.Chart) {
    tryLib("chartjs", () => {
      const inst = window.Chart.instances ? Object.values(window.Chart.instances) : [];
      return inst.map((c) => ({
        type: c.config && (c.config.type || (c.config._config && c.config._config.type)),
        labels: c.data && c.data.labels,
        datasets: ((c.data && c.data.datasets) || []).map((d, i) => {
          let points = [];
          try {
            points = c.getDatasetMeta(i).data.map((el) => ({ x: el.x, y: el.y }));
          } catch (e) {}
          return { label: d.label, data: d.data, hidden: !!d.hidden, points };
        }),
        canvas: c.canvas && c.canvas.getBoundingClientRect ? (({ x, y, width, height }) => ({ x: x + scrollX, y: y + scrollY, w: width, h: height }))(c.canvas.getBoundingClientRect()) : null,
      }));
    });
  }
  if (window.echarts) {
    tryLib("echarts", () =>
      all
        .map(([el]) => window.echarts.getInstanceByDom(el))
        .filter(Boolean)
        .map((inst) => inst.getOption()),
    );
  }
  tryLib("plotly", () => {
    const gds = all.map(([el]) => el).filter((el) => el.classList && el.classList.contains("js-plotly-plot"));
    if (!gds.length) return undefined;
    return gds.map((gd) => (gd.data || []).map((t) => ({ name: t.name, type: t.type, x: t.x, y: t.y, text: t.text, hovertext: t.hovertext, customdata: t.customdata, hovertemplate: t.hovertemplate })));
  });
  if (window.Highcharts) {
    tryLib("highcharts", () =>
      (window.Highcharts.charts || []).filter(Boolean).map((c) => ({
        categories: c.xAxis && c.xAxis[0] && c.xAxis[0].categories,
        series: c.series.map((s) => ({ name: s.name, data: s.options && s.options.data, points: (s.points || []).map((p) => ({ x: p.x, y: p.y, category: p.category, name: p.name })) })),
      })),
    );
  }
  if (window.Apex && window.Apex._chartInstances) {
    tryLib("apex", () => window.Apex._chartInstances.map((c) => ({ series: c.chart.w.config.series, labels: c.chart.w.globals.labels, categories: c.chart.w.globals.categoryLabels })));
  }
  if (window.VEGA_DEBUG) {
    tryLib("vega", () => {
      const view = window.VEGA_DEBUG.view;
      const out = { spec: window.VEGA_DEBUG.vegaLiteSpec || window.VEGA_DEBUG.spec };
      if (view && view.getState) out.data = view.getState({ data: () => true, signals: () => false }).data;
      return out;
    });
  }
  if (window.Bokeh && window.Bokeh.documents) {
    tryLib("bokeh", () =>
      window.Bokeh.documents.map((d) => [...(d._all_models ? d._all_models.values() : [])].filter((m) => m.data).map((m) => m.data)),
    );
  }

  // Globals the page added (compare with a clean frame's window).
  const globals = {};
  try {
    const iframe = document.createElement("iframe");
    iframe.style.display = "none";
    document.documentElement.appendChild(iframe);
    const clean = new Set(Object.getOwnPropertyNames(iframe.contentWindow));
    iframe.remove();
    const skip = new Set(["__nc", "Chart", "echarts", "Plotly", "Highcharts", "d3", "Apex", "ApexCharts", "vega", "vegaEmbed", "vl", "Bokeh", "google", "React", "ReactDOM", "Vue", "jQuery", "$", "_", "moment", "dayjs", "litHtml", "__REACT_DEVTOOLS_GLOBAL_HOOK__"]);
    let n = 0;
    for (const key of Object.getOwnPropertyNames(window)) {
      if (clean.has(key) || skip.has(key) || /^(webkit|on)/.test(key)) continue;
      let v;
      try {
        v = window[key];
      } catch (e) {
        continue;
      }
      if (typeof v === "function" || v === null || v === undefined) continue;
      if (typeof Node !== "undefined" && v instanceof Node) continue;
      const c = clone(v, 1);
      if (c !== undefined) globals[key] = c;
      if (++n > 200) break;
    }
  } catch (e) {
    globals.__error = String(e).slice(0, 200);
  }

  return {
    url: location.href,
    title: document.title,
    text: texts.join("\n"),
    elements,
    boxes,
    libs,
    globals,
    scroll: { w: document.documentElement.scrollWidth, h: document.documentElement.scrollHeight },
  };
}
