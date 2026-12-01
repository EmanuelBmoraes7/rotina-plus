"use strict";
const $ = id => document.getElementById(id);
const h = new Date().getHours();
$("hello").textContent = h < 12 ? "☀️ Bom dia" : h < 18 ? "🌤️ Boa tarde" : "🌙 Boa noite";

$("eye").onclick = () => {
  const show = $("pw").type === "password";
  $("pw").type = show ? "text" : "password";
  $("eye").setAttribute("aria-label", show ? "Esconder senha" : "Mostrar senha");
  $("eye").querySelector("use").setAttribute("href", show ? "#i-eyeoff" : "#i-eye");
  $("pw").focus();
};
const caps = e => { if (e.getModifierState) $("caps").classList.toggle("on", e.getModifierState("CapsLock")); };
$("pw").addEventListener("keydown", caps); $("pw").addEventListener("keyup", caps);
$("pw").addEventListener("input", () => $("err").classList.remove("on"));

function fail(msg) {
  $("errMsg").textContent = msg; $("err").classList.add("on");
  const f = $("f"); f.classList.remove("shake"); void f.offsetWidth; f.classList.add("shake");
  $("pw").select();
}

$("f").onsubmit = async e => {
  e.preventDefault();
  const pw = $("pw").value;
  if (!pw) return fail("Digite sua senha 🙂");
  const btn = $("btn"); btn.disabled = true; btn.classList.add("loading"); $("err").classList.remove("on");
  try {
    const r = await fetch("/api/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({password: pw})});
    if (r.ok) {
      $("formBody").style.display = "none"; $("ok").style.display = "block";
      setTimeout(() => location.href = "/", 650); return;
    }
    const d = (await r.json().catch(() => ({}))).detail;
    fail(r.status === 429 ? "Muitas tentativas. Espere alguns minutos e tente de novo." : d === "Senha incorreta" ? "Senha incorreta. Tente de novo." : (d || "Não foi possível entrar."));
  } catch { fail("Sem conexão. Verifique a internet e tente de novo."); }
  btn.disabled = false; btn.classList.remove("loading");
};

// O botão nasce desativado no HTML: assim um toque antes deste script carregar
// (internet lenta) não envia o formulário "na mão" e não recarrega a página.
$("btn").disabled = false;
