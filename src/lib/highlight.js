// Helpers for locating and highlighting verbatim excerpts inside source previews.

export function norm(text) {
  return String(text || "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/**
 * Split `text` into [{text, hit}] segments, marking the first occurrence of
 * `excerpt` (whitespace/case-insensitive). Returns null when not found.
 */
export function splitHighlight(text, excerpt) {
  const source = String(text || "");
  const needle = norm(excerpt);
  if (!source || !needle) return null;

  let normStr = "";
  const map = [];
  for (let i = 0; i < source.length; i += 1) {
    const ch = source[i];
    if (/\s/.test(ch)) {
      if (normStr.length && normStr[normStr.length - 1] !== " ") {
        normStr += " ";
        map.push(i);
      }
    } else {
      normStr += ch.toLowerCase();
      map.push(i);
    }
  }
  const idx = normStr.indexOf(needle);
  if (idx === -1) return null;
  const startOrig = map[idx];
  const endOrig = map[idx + needle.length - 1] + 1;
  const segments = [
    { text: source.slice(0, startOrig), hit: false },
    { text: source.slice(startOrig, endOrig), hit: true },
    { text: source.slice(endOrig), hit: false },
  ].filter((s) => s.text.length > 0);
  return segments;
}

/** Try several candidate excerpts and return the first one that matches. */
export function splitHighlightAny(text, candidates) {
  for (const cand of candidates || []) {
    if (!cand) continue;
    const res = splitHighlight(text, cand);
    if (res) return { segments: res, matched: cand };
  }
  return null;
}

/** Highlight segments inside a single line of text (null when no match). */
export function highlightLine(line, excerpt) {
  return splitHighlight(line, excerpt);
}

/** Find the CSV row number matching a chunk (by record_id, else by cell overlap). */
export function findCsvRow(preview, chunk, excerptCandidates) {
  const rows = preview?.rows || [];
  if (!rows.length) return null;
  const rid = chunk?.record_id || "";
  const m = /^row-(\d+)$/.exec(rid);
  if (m) {
    const target = Number(m[1]);
    if (rows.some((r) => r.row === target)) return target;
    // record ids are 1-based data rows; preview rows carry the same numbering
    return Math.min(Math.max(target, 1), rows.length);
  }
  const chunkText = norm([chunk?.text || "", ...(excerptCandidates || [])].join(" "));
  if (!chunkText) return null;
  let best = null;
  let bestScore = 0;
  let tie = false;
  for (const r of rows) {
    const cells = (r.cells || []).map((c) => norm(c)).filter((c) => c.length >= 2);
    if (!cells.length) continue;
    const hits = cells.filter((c) => chunkText.includes(c)).length;
    const score = hits / cells.length;
    if (score > bestScore) {
      bestScore = score;
      best = r.row;
      tie = false;
    } else if (score === bestScore && score > 0) {
      tie = true;
    }
  }
  if (best !== null && bestScore >= 0.6 && !tie) return best;
  return null;
}

/** Find JSON pretty-print lines that correspond to a structured chunk record. */
export function findCodeLines(lines, chunk, excerptCandidates) {
  const hits = new Set();
  if (!Array.isArray(lines) || !lines.length) return hits;
  const sourceText = String(chunk?.text || "");
  const values = sourceText
    .split(" | ")
    .map((part) => {
      const i = part.indexOf(": ");
      return norm(i >= 0 ? part.slice(i + 2) : part);
    })
    .filter((v) => v.length >= 4);
  if (!values.length) {
    const ex = norm((excerptCandidates || [])[0] || "");
    if (!ex) return hits;
    lines.forEach((ln, i) => {
      if (norm(ln).includes(ex)) hits.add(i);
    });
    return hits;
  }
  lines.forEach((ln, i) => {
    const nl = norm(ln);
    if (values.some((v) => v.length >= 4 && nl.includes(v))) hits.add(i);
  });
  return hits;
}
