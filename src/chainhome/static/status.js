// The page of the sources: hours of the reader, a text to copy, and a refresh that never
// closes what is being read.
for (const node of document.querySelectorAll("time[data-ts]")) {
  const at = new Date(node.dataset.ts * 1000);
  node.title = node.textContent;
  node.textContent = at.toLocaleString(document.documentElement.lang, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}
if (location.hash) document.getElementById(location.hash.slice(1))?.setAttribute("open", "");

async function copy(box) {
  // The clipboard of modern browsers works only over HTTPS: at home this page is often plain HTTP.
  try { await navigator.clipboard.writeText(box.value); return true; } catch { /* the old way below */ }
  box.focus(); box.select();
  return document.execCommand("copy");
}
for (const button of document.querySelectorAll("button[data-source]")) {
  const more = button.closest(".more"), box = more.querySelector("textarea"), code = more.querySelector("input"), words = button.textContent;
  button.onclick = async () => {
    button.disabled = true;
    try {
      const response = await fetch(`/api/status/${button.dataset.source}/help?code=${Number(code.checked)}`);
      if (!response.ok) throw new Error(response.status);
      box.value = await response.text();
      box.hidden = false; // to read before it is sent anywhere, and to copy by hand if needed
      button.textContent = await copy(box) ? document.body.dataset.copied : words;
    } catch (error) { box.hidden = false; box.value = String(error); }
    button.disabled = false;
    setTimeout(() => { button.textContent = words; }, 2500);
  };
}
if (location.hash) document.querySelector(location.hash)?.scrollIntoView();
setInterval(() => { if (!document.hidden && !document.querySelector("details[open]")) location.reload(); }, 60_000);
