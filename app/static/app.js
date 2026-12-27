"use strict";
const $ = (id) => document.getElementById(id);
for (const target of document.querySelectorAll("header"))
  target.append($("brand").content.cloneNode(true));
let signup = true,
  profile,
  thread = null,
  busy = false,
  timer,
  notice;
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function show(msg) {
  $("toast").textContent = msg;
  $("toast").hidden = false;
  clearTimeout(notice);
  notice = setTimeout(() => ($("toast").hidden = true), 4500);
}
window.addEventListener("unhandledrejection", (e) => show(e.reason.message));
async function api(url, method = "GET", body, raw = false) {
  const headers = { "X-Quill": "1" };
  if (profile) headers["X-CSRF"] = profile.csrf;
  if (method !== "GET")
    headers["Content-Type"] = raw ? raw : "application/json";
  const res = await fetch(url, {
    method,
    headers,
    body: raw ? body : JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && profile && !url.includes("/mfa/"))
      location.reload();
    throw Error(data.detail || "Request failed");
  }
  return url === "/api/stream" ? res : res.json();
}
$("toggle").onclick = () => {
  signup = !signup;
  $("formTitle").textContent = signup ? "Create an account" : "Welcome back";
  $("enterBtn").textContent = signup ? "Create workspace →" : "Sign in →";
  $("toggle").textContent = signup
    ? "Already registered? Sign in"
    : "New here? Create an account";
  $("otpLabel").hidden = signup;
  $("pass").autocomplete = signup ? "new-password" : "current-password";
  $("otp").value = "";
};
$("login").onsubmit = async (e) => {
  e.preventDefault();
  $("enterBtn").disabled = true;
  try {
    const data = await api(signup ? "/api/register" : "/api/login", "POST", {
      handle: $("handle").value,
      password: $("pass").value,
      code: $("otp").value,
    });
    $("login").reset();
    await openDesk(data);
  } finally {
    $("enterBtn").disabled = false;
  }
};
async function openDesk(data) {
  profile = data;
  $("gate").hidden = true;
  $("workspace").hidden = false;
  $("who").textContent = data.handle;
  $("mfa").textContent = data.mfa ? "✓ MFA enabled" : "Set up MFA";
  $("mfa").disabled = data.mfa;
  await Promise.all([library(), recent()]);
}
$("logout").onclick = async () => {
  await api("/api/logout", "POST", {});
  location.reload();
};
$("mfa").onclick = () => $("setup").showModal();
$("cancel").onclick = () => $("setup").close();
$("setup").onclose = () => {
  $("second").hidden = true;
  $("enroll").reset();
  $("code").required = false;
  $("qr").removeAttribute("src");
  $("seed").textContent = $("mfaError").textContent = "";
  $("activate").textContent = "Get setup key";
};
$("enroll").onsubmit = async (e) => {
  e.preventDefault();
  const start = $("second").hidden;
  try {
    const data = await api(
      "/api/mfa/" + (start ? "start" : "confirm"),
      "POST",
      { password: $("confirm").value, code: $("code").value },
    );
    $("mfaError").textContent = "";
    if (start) {
      $("second").hidden = false;
      $("code").required = true;
      $("qr").src = data.qr;
      $("seed").textContent = data.seed;
      $("activate").textContent = "Enable MFA";
    } else {
      $("setup").close();
      await openDesk(data);
    }
  } catch (err) {
    $("mfaError").textContent = err.message;
  }
};
$("menu").onclick = () => $("rail").classList.toggle("open");
$("sources").onclick = () => $("library").classList.add("open");
$("closeLib").onclick = () => $("library").classList.remove("open");
document.addEventListener("click", (e) => {
  if (!e.target.closest("#rail,#menu")) $("rail").classList.remove("open");
  if (!e.target.closest("#library,#sources"))
    $("library").classList.remove("open");
});
$("demo").onclick = $("addDemo").onclick = async () => {
  await api("/api/sample", "POST", {});
  await library();
};
$("add").onclick = () => $("file").click();
$("file").onchange = async () => {
  const files = Array.from($("file").files);
  $("file").value = "";
  if (!files.length) return;
  const types = {
    pdf: "application/pdf",
    docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    md: "text/markdown",
    txt: "text/plain",
  };
  const status = $("importStatus");
  status.replaceChildren();
  $("add").disabled = true;
  try {
    for (const [i, file] of files.entries()) {
      $("add").textContent = "Reading " + (i + 1) + " of " + files.length + "…";
      const ext = file.name.split(".").pop().toLowerCase();
      const binary = ext === "pdf" || ext === "docx";
      try {
        if (!Object.hasOwn(types, ext)) throw Error("Unsupported format");
        if (file.size > (binary ? 5242880 : 65536))
          throw Error("File too large");
        const data = await api(
          "/api/upload?name=" + encodeURIComponent(file.name),
          "POST",
          file,
          types[ext],
        );
        if (data.duplicate)
          status.append(node("p", file.name + " is already in this library."));
      } catch (err) {
        status.append(node("p", file.name + " · " + err.message));
      }
    }
  } finally {
    $("add").disabled = false;
    $("add").textContent = "＋　Add files";
    await library();
  }
};
async function library() {
  clearTimeout(timer);
  const docs = await api("/api/docs");
  $("docs").replaceChildren();
  const ready = docs.filter((d) => d.status === "ready").length;
  $("total").textContent = docs.length;
  $("hint").textContent = ready
    ? "Search across " +
      ready +
      " indexed " +
      (ready === 1 ? "source." : "sources.")
    : docs.length
      ? "Check the library for indexing status."
      : "Add your first source or explore the sample handbook.";
  $("ideas").hidden = !ready;
  const sampleNames = [
    "Backup policy.md",
    "Release checklist.md",
    "Incident handbook.md",
    null,
    "Backup policy.md",
  ];
  Array.from($("ideas").children).forEach((button, i) => {
    button.hidden =
      !!sampleNames[i] &&
      !docs.some((d) => d.status === "ready" && d.name === sampleNames[i]);
  });
  $("samples").hidden = !!docs.length;
  $("addDemo").hidden =
    !docs.length || docs.some((d) => d.name === "Incident handbook.md");
  for (const doc of docs) {
    const row = node("div", undefined, "doc"),
      name = node("div", doc.name),
      del = node("button", "×");
    del.title = "Delete " + doc.name;
    del.onclick = async () => {
      if (
        busy ||
        !confirm("Delete this source and saved answers that cite it?")
      )
        return;
      await api("/api/docs/" + doc.id, "DELETE");
      reset();
      await library();
      await recent();
    };
    name.append(
      node(
        "span",
        doc.status === "ready"
          ? "Indexed · " + doc.parts + " passages"
          : doc.status,
      ),
    );
    row.append(name, del);
    $("docs").append(row);
  }
  if (docs.some((d) => ["queued", "indexing"].includes(d.status)))
    timer = setTimeout(library, 1100);
}
function reset() {
  if (busy) return;
  thread = null;
  $("messages").replaceChildren();
  $("welcome").hidden = false;
  $("clear").hidden = true;
  $("rail").classList.remove("open");
  $("question").value = "";
  for (const el of $("threads").children) el.classList.remove("active");
}
$("new").onclick = reset;
$("clear").onclick = async () => {
  if (thread && !busy && confirm("Delete this conversation?")) {
    await api("/api/threads/" + thread, "DELETE");
    reset();
    await recent();
  }
};
async function recent() {
  const rows = await api("/api/threads");
  $("threads").replaceChildren();
  for (const item of rows) {
    const btn = node(
      "button",
      item.title,
      item.thread === thread ? "active" : "",
    );
    btn.onclick = async () => {
      if (busy) return;
      const entries = await api("/api/threads/" + item.thread);
      reset();
      thread = item.thread;
      for (const entry of entries) finish(begin(entry.question), entry.result);
      btn.classList.add("active");
    };
    $("threads").append(btn);
  }
}
function bottom() {
  $("scroll").scrollTop = $("scroll").scrollHeight;
}
function begin(q) {
  $("welcome").hidden = true;
  const a = node("div", "Looking up sources…", "answer");
  $("messages").append(
    node("div", q, "question"),
    node("div", "✳  Quill", "eyebrow"),
    a,
  );
  bottom();
  return a;
}
function appendSection(el, part, index) {
  const card = node("section", undefined, "responsePart");
  const missing = part.status === "insufficient_evidence";
  card.append(
    node(
      "div",
      "QUESTION " +
        index +
        "  /  " +
        (missing ? "NO EVIDENCE" : part.mode.toUpperCase()),
      missing ? "partLabel muted" : "partLabel",
    ),
    node("strong", part.question),
    node("div", part.answer),
  );
  el.append(card);
}
function finish(el, data) {
  if (data.sections?.length) {
    el.replaceChildren();
    data.sections.forEach((s, i) => appendSection(el, s, i + 1));
  } else el.textContent = data.answer;
  thread = data.thread;
  $("clear").hidden = false;
  const parent = $("messages");
  for (const [i, h] of data.citations.entries()) {
    const d = node("details");
    d.append(
      node(
        "summary",
        "[" +
          (i + 1) +
          "]  " +
          h.file +
          " · " +
          (h.location || "Passage " + h.part),
      ),
      node("blockquote", h.quote),
      node(
        "div",
        "BM25 " +
          h.bm25 +
          "   ·   Cosine " +
          h.cosine +
          "   ·   Rerank " +
          h.rerank +
          "   ·   Fusion rank " +
          h.fused_rank,
        "meta",
      ),
    );
    parent.append(d);
  }
  const details = node("details");
  details.append(
    node("summary", "Inspect JSON"),
    node("pre", JSON.stringify(data, null, 2)),
  );
  parent.append(
    node(
      "div",
      data.mode +
        " · " +
        data.latency_ms +
        " ms · " +
        (data.mode === "ollama" ? "" : "≈ ") +
        (data.usage.input + data.usage.output) +
        " tokens" +
        (data.memory_used ? " · Used prior context" : ""),
      "meta",
    ),
    details,
  );
  bottom();
}
for (const btn of $("ideas").children)
  btn.onclick = () => {
    $("question").value = btn.textContent.trim().replace(/\s+/g, " ");
    $("chat").requestSubmit();
  };
$("question").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("chat").requestSubmit();
  }
};
$("chat").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("question").value.trim();
  if (!q || busy) return;
  busy = true;
  $("send").disabled = true;
  $("question").value = "";
  const el = begin(q);
  try {
    const response = await api("/api/stream", "POST", { question: q, thread });
    const reader = response.body
      .pipeThrough(new TextDecoderStream())
      .getReader();
    let pending = "",
      text = "",
      result;
    let received = 0;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += value;
      const frames = pending.split("\n\n");
      pending = frames.pop();
      for (const frame of frames) {
        const [event, line] = frame.split("\n");
        const data = JSON.parse(line.slice(6));
        if (event === "event: error") throw Error(data.detail);
        if (event === "event: stage" && data.step === "question") {
          if (!received)
            el.textContent =
              "Checking question " + data.index + " of " + data.total + "…";
          $("send").textContent = data.index + "/" + data.total;
          $("send").classList.add("progress");
        }
        if (event === "event: section") {
          if (!received) el.replaceChildren();
          appendSection(el, data, ++received);
          bottom();
        }
        if (event === "event: delta" && !received) {
          text += data.text;
          el.textContent = text;
          bottom();
        }
        if (event === "event: result") result = data;
      }
    }
    if (!result) throw Error("Incomplete stream. Retry.");
    finish(el, result);
    recent().catch((err) => show(err.message));
  } catch (err) {
    el.textContent = err.message;
    $("question").value = q;
  } finally {
    busy = false;
    $("send").textContent = "↑";
    $("send").classList.remove("progress");
    $("send").disabled = false;
    $("question").focus();
  }
};
api("/api/me")
  .then(openDesk)
  .catch(() => {
    $("gate").hidden = false;
  });
