// Utilitários: DOM, API, voz e gravação.
export const state = { languages: [], settings: null, lang: 'es' };

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'width%') el.style.width = `${v}%`;
    else if (k === 'height%') el.style.height = `${v}%`;
    else if (k === 'value') el.value = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  // Sempre como texto: conteúdo importado nunca vira HTML.
  for (const c of children.flat(Infinity)) if (c != null && c !== false) el.append(c);
  return el;
}
export const btn = (label, onclick, cls = '', props = {}) =>
  h('button', { type: 'button', class: `btn ${cls}`, onclick, ...props }, label);

export function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.remove('show'), 4500);
}

const KEY = 'lingue.token';
export const token = {
  get: () => localStorage.getItem(KEY) || '',
  set: v => localStorage.setItem(KEY, v),
  clear: () => localStorage.removeItem(KEY),
};

export async function api(method, path, body) {
  const headers = { Authorization: `Bearer ${token.get()}` };
  const opts = { method, headers };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let r;
  try { r = await fetch(`/api/v1${path}`, opts); }
  catch { throw new Error('Sem conexão com o servidor. Confira a VPN e tente de novo.'); }
  if (r.status === 401) { token.clear(); dispatchEvent(new Event('logout')); throw new Error('Token inválido.'); }
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    const more = (data?.issues || []).slice(0, 5).map(i => `${i.path}: ${i.message}`).join('\n');
    throw new Error([data?.detail || `Erro ${r.status}`, more].filter(Boolean).join('\n'));
  }
  return data;
}
export const get = path => api('GET', path);
export const post = (path, body) => api('POST', path, body);

// Desabilita o botão enquanto a ação roda e mostra o erro, se houver.
export const busy = fn => async e => {
  const b = e?.currentTarget;
  if (b) b.disabled = true;
  try { await fn(e); } catch (err) { toast(err.message); } finally { if (b) b.disabled = false; }
};

export async function copy(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const t = h('textarea', { value: text });
    document.body.append(t); t.select();
    const ok = document.execCommand('copy');
    t.remove();
    if (!ok) throw new Error('Não foi possível copiar. Selecione o texto e copie manualmente.');
  }
}

// ---------- Voz ----------
const native = window.LingueAndroid;
let player = null;
export function stopAudio() {
  if (native) native.stop(); else window.speechSynthesis?.cancel();
  player?.pause();
  player = null;
}
export async function mediaUrl(id) {
  const r = await fetch(`/api/v1/media/${id}`, { headers: { Authorization: `Bearer ${token.get()}` } });
  if (!r.ok) throw new Error('Não foi possível carregar o áudio.');
  return URL.createObjectURL(await r.blob());
}
export async function play(text, rate = 1, mediaId = null) {
  stopAudio();
  if (mediaId) {
    player = new Audio(await mediaUrl(mediaId));
    player.playbackRate = rate;
    return player.play();
  }
  const locale = state.languages.find(l => l.code === state.lang)?.speech_locale || state.lang;
  if (native) {
    if (!native.speak(text, locale, rate)) throw new Error('Instale a voz deste idioma nas configurações de texto para fala do Android.');
    return;
  }
  const synth = window.speechSynthesis;
  if (!synth) throw new Error('Este navegador não tem leitura em voz alta.');
  let voices = synth.getVoices();
  if (!voices.length) {
    await new Promise(r => { synth.addEventListener('voiceschanged', r, { once: true }); setTimeout(r, 1200); });
    voices = synth.getVoices();
  }
  const norm = v => v.lang.replace('_', '-').toLowerCase();
  const voice = voices.find(v => norm(v) === locale.toLowerCase()) || voices.find(v => norm(v).startsWith(state.lang));
  if (!voice) throw new Error('Este aparelho não tem uma voz instalada para este idioma.');
  const u = new SpeechSynthesisUtterance(text);
  Object.assign(u, { voice, lang: voice.lang, rate });
  synth.speak(u);
}

export function recorder(onready) {
  let rec = null, chunks = [], stream = null, timer, started;
  const audio = h('audio', { controls: true, hidden: true });
  const b = btn('Gravar', busy(async () => {
    if (rec?.state === 'recording') return rec.stop();
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw new Error('A gravação exige HTTPS e um navegador com suporte a microfone.');
    stopAudio();
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { throw new Error('O microfone não está liberado para o Lingue.'); }
    chunks = [];
    rec = new MediaRecorder(stream);
    rec.ondataavailable = e => chunks.push(e.data);
    rec.onstop = () => {
      stream.getTracks().forEach(t => t.stop());
      clearInterval(timer);
      b.textContent = 'Gravar de novo';
      const blob = new Blob(chunks, { type: rec.mimeType });
      audio.src = URL.createObjectURL(blob);
      audio.hidden = false;
      onready(blob);
    };
    rec.start();
    started = Date.now();
    const tick = () => { b.textContent = `Parar (${Math.floor((Date.now() - started) / 1000)} s)`; };
    tick();
    timer = setInterval(tick, 500);
  }));
  return { el: h('div', { class: 'stack' }, b, audio), stop: () => { if (rec?.state === 'recording') rec.stop(); } };
}
export async function uploadRecording(blob) {
  const form = new FormData();
  form.append('file', blob, 'gravacao');
  return (await api('POST', '/media', form)).id;
}

export const TYPE_NAMES = {
  flashcard: 'Cartões', matching: 'Associação de pares', cloze: 'Lacunas', word_order: 'Ordenar palavras',
  error_correction: 'Correção de erros', transformation: 'Transformar frases', written_translation: 'Tradução escrita',
  guided_writing: 'Escrita dirigida', diary: 'Diário', story_continuation: 'Continuar história',
  image_writing: 'Descrever imagem', reading_summary: 'Ler e resumir', dictation: 'Ditado',
  audio_translation: 'Tradução auditiva', listening_comprehension: 'Interpretar áudio',
  phonetic_discrimination: 'Sons parecidos', audio_cloze: 'Áudio com lacunas', progressive_listening: 'Escuta progressiva',
  read_aloud: 'Leitura em voz alta', oral_translation: 'Tradução oral', monologue: 'Monólogo', image_speaking: 'Descrever em voz alta',
  debate: 'Debate', corrective_repetition: 'Repetição corretiva', external_conversation: 'Conversa no ChatGPT',
};
export const SKILLS = { vocabulary: 'Vocabulário', writing: 'Escrita', listening: 'Escuta', speaking: 'Fala' };
export const date = v => new Date(v).toLocaleDateString('pt-BR', { day: '2-digit', month: 'short' });
