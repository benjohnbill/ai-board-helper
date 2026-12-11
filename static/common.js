// 모든 화면이 같이 쓰는 함수

// 사용자가 쓴 글을 HTML에 넣기 전에 < > 등을 바꿔 둔다 (글 속 <script>가 실행되는 XSS 방지)
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// 2026-12-11T09:30:00 → 2026-12-11 09:30
function fmt(iso) {
  return (iso || "").replace("T", " ").slice(0, 16);
}

function tagHtml(tags) {
  return (tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join(" ");
}

// fetch + JSON. 실패하면 서버가 보낸 error 문장으로 예외
async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}
