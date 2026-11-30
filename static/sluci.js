// Shared browser helpers: HMAC request signing, local tokenisation, small DOM utilities.
const enc = new TextEncoder();
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");

async function sha256hex(bytes) {
  return hex(await crypto.subtle.digest("SHA-256", bytes));
}
async function hmacHex(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, enc.encode(msg)));
}
function randHex(n) {
  const a = new Uint8Array(n);
  crypto.getRandomValues(a);
  return hex(a);
}

async function signedFetch(cred, method, path, payload, extraHeaders) {
  const body = payload === undefined ? "" : JSON.stringify(payload);
  const ts = String(Math.floor(Date.now() / 1000));
  const nonce = randHex(12);
  const bodyHash = await sha256hex(enc.encode(body));
  const sig = await hmacHex(cred.secret, [method, path, ts, nonce, bodyHash].join("\n"));
  const headers = Object.assign(
    { "X-Key-Id": cred.kid, "X-Timestamp": ts, "X-Nonce": nonce, "X-Signature": sig, "Content-Type": "application/json" },
    extraHeaders || {}
  );
  const res = await fetch(path, { method, headers, body: body || undefined });
  let data = null;
  try { data = await res.json(); } catch (e) { /* empty body */ }
  return { status: res.status, ok: res.ok, data };
}

// Local tokenisation: the raw local reference stays in the browser; only TK-... is sent.
// The tokenising key is derived per purpose (ADR-04), so one record gives unrelated tokens under different purposes.
async function tokenise(tokenKey, localRef, purpose) {
  const pk = await crypto.subtle.importKey("raw", enc.encode(tokenKey), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sub = await crypto.subtle.sign("HMAC", pk, enc.encode("purpose:" + purpose));
  const key = await crypto.subtle.importKey("raw", sub, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const d = hex(await crypto.subtle.sign("HMAC", key, enc.encode(localRef)));
  return "TK-" + d.slice(0, 32).toUpperCase();
}

async function loadDemoCreds() {
  const r = await fetch("/api/v1/demo/credentials");
  if (!r.ok) return null;
  return r.json();
}

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined) continue;
    e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return e;
}
function pill(text, cls) { return el("span", { class: "pill " + (cls || "") }, text); }
function resultPill(r) {
  const m = { match: ["Match", "ok"], no_match: ["No Match", "grey"], issued: ["UCI Issued", "blue"], existing: ["Existing", "blue"],
              valid: ["Valid", "ok"], invalid: ["Invalid", "warn"], denied: ["Denied", "bad"], linked: ["Linked", "blue"],
              rate_limited: ["Rate limited", "warn"], correction: ["Case opened", "warn"], dispute: ["Case opened", "warn"], duplicate: ["Case opened", "warn"], error: ["Error", "bad"] };
  const [t, c] = m[r] || [r, "grey"];
  return pill(t, c);
}
function clock(ts) { return ts ? ts.slice(11, 16) : ""; }
