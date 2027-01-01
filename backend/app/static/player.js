// Um renderizador por modalidade. Cada um devolve { el, read(), ready() }.
import { TYPE_NAMES, api, btn, busy, h, play, post, recorder, stopAudio, toast, uploadRecording } from './core.js';

const shuffle = a => {
  const r = [...a];
  for (let i = r.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [r[i], r[j]] = [r[j], r[i]]; }
  return r;
};
const draftKey = a => `lingue.draft.${a.id}`;

function textInput(label, { long = false, draft = null, hint } = {}) {
  const el = h(long ? 'textarea' : 'input', {
    autocomplete: 'off', autocapitalize: long ? 'sentences' : 'off', autocorrect: 'off', spellcheck: 'false',
    value: draft ? localStorage.getItem(draft) || '' : '',
  });
  if (draft) el.addEventListener('input', () => localStorage.setItem(draft, el.value));
  return { input: el, el: h('label', {}, label, hint && h('span', { class: 'muted' }, hint), el) };
}
function simpleText(label) {
  const t = textInput(label);
  return { el: t.el, read: () => ({ text: t.input.value }), ready: () => t.input.value.trim(), focus: t.input };
}
function choices(options, onpick) {
  let value = null;
  const buttons = options.map(o => btn(o, () => {
    value = o;
    buttons.forEach(b => b.setAttribute('aria-pressed', String(b.textContent === o)));
    onpick?.(o);
  }, 'option', { 'aria-pressed': 'false' }));
  return { el: h('div', { class: 'options' }, buttons), value: () => value };
}
const listen = (p, speeds = [1, 0.7]) => h('div', { class: 'row' }, speeds.map(s =>
  btn(s === 1 ? 'Ouvir' : `Ouvir a ${String(s).replace('.', ',')}x`, busy(() => play(p.text, s, p.audio_media_id)), s === 1 ? 'primary' : '')));

function gapText(text) {
  const [a, b] = text.split('___');
  return h('p', { class: 'big' }, a, h('span', { class: 'gapline', 'aria-label': 'lacuna' }), b);
}
function terms(p) {
  return p.required_terms?.length ? h('p', {}, h('b', {}, 'Use: '), p.required_terms.join(', ')) : null;
}
const scene = p => p.image && h('img', { class: 'scene', src: p.image, alt: p.image_alt });

function gapAnswer(p) {
  if (p.options?.length) {
    const c = choices(shuffle(p.options));
    return { el: c.el, read: () => ({ text: c.value() }), ready: c.value };
  }
  return simpleText('Complete a lacuna');
}

const renderers = {
  matching(a) {
    const { pairs } = a.payload, chosen = new Map();
    let left = null;
    const L = pairs.map(p => h('button', { type: 'button', class: 'chip' }, p.left));
    const R = shuffle(pairs.map(p => p.right)).map(t => h('button', { type: 'button', class: 'chip' }, t));
    const rt = b => b.dataset.text;
    [...L, ...R].forEach(b => { b.dataset.text = b.textContent; });
    const draw = () => {
      const order = [...chosen.keys()];
      const paint = (b, key) => {
        const n = order.indexOf(key) + 1;
        b.replaceChildren(...(n ? [h('b', {}, `par ${n}`)] : []), rt(b));
      };
      L.forEach(b => { paint(b, rt(b)); b.setAttribute('aria-pressed', String(left === rt(b))); });
      R.forEach(b => paint(b, order.find(k => chosen.get(k) === rt(b))));
    };
    L.forEach(b => b.addEventListener('click', () => { chosen.delete(rt(b)); left = rt(b); draw(); }));
    R.forEach(b => b.addEventListener('click', () => {
      const owner = [...chosen.keys()].find(k => chosen.get(k) === rt(b));
      if (owner) chosen.delete(owner);
      if (left) { chosen.set(left, rt(b)); left = null; }
      draw();
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }));
    const el = h('div', { class: 'pairs' }, L.flatMap((b, i) => [b, R[i]]));
    draw();
    return { el: h('div', { class: 'stack' }, h('p', { class: 'muted small' }, 'Toque num item da esquerda e depois no par da direita.'), el),
      read: () => ({ pairs: Object.fromEntries(chosen) }), ready: () => chosen.size === pairs.length };
  },
  cloze(a) {
    const g = gapAnswer(a.payload);
    return { ...g, el: h('div', { class: 'stack' }, gapText(a.prompt), a.payload.translation && h('p', { class: 'muted' }, a.payload.translation), g.el) };
  },
  word_order(a) {
    const answer = h('div', { class: 'chips answer', 'aria-label': 'Sua frase' });
    const bank = h('div', { class: 'chips' });
    const changed = () => answer.dispatchEvent(new Event('input', { bubbles: true }));
    a.payload.tokens.forEach(t => {
      const b = h('button', { type: 'button', class: 'chip', onclick: () => { (b.parentNode === bank ? answer : bank).append(b); changed(); } }, t);
      bank.append(b);
    });
    return { el: h('div', { class: 'stack' }, a.payload.translation && h('p', { class: 'big' }, a.payload.translation), answer, bank),
      read: () => ({ text: [...answer.children].map(b => b.textContent).join(' ') }), ready: () => !bank.children.length };
  },
  sentence(a) {
    const t = simpleText('Sua resposta');
    return { ...t, el: h('div', { class: 'stack' }, h('p', { class: 'big' }, a.payload.sentence), t.el) };
  },
  audio(a) {
    const t = simpleText(a.type === 'dictation' ? 'O que você ouviu' : 'O que significa');
    return { ...t, el: h('div', { class: 'stack' }, listen(a.payload, a.payload.speeds), t.el) };
  },
  audio_cloze(a) {
    const t = simpleText('Complete a lacuna');
    return { ...t, el: h('div', { class: 'stack' }, listen(a.payload), gapText(a.payload.transcript), t.el) };
  },
  phonetic_discrimination(a) {
    const c = choices(shuffle(a.payload.options));
    return { el: h('div', { class: 'stack' }, listen(a.payload), c.el), read: () => ({ text: c.value() }), ready: c.value };
  },
  listening_comprehension(a) {
    const qs = a.payload.questions.map(q => ({ q, c: choices(shuffle(q.options)) }));
    return { el: h('div', { class: 'stack' }, listen(a.payload), qs.map(({ q, c }) => h('div', { class: 'stack' }, h('h3', {}, q.question), c.el))),
      read: () => ({ answers: qs.map(x => x.c.value()) }), ready: () => qs.every(x => x.c.value()) };
  },
  writing(a) {
    const p = a.payload, t = textInput('Seu texto', { long: true, draft: draftKey(a) });
    const words = () => t.input.value.trim().split(/\s+/).filter(Boolean).length;
    const count = h('p', { class: 'muted small' });
    const draw = () => { count.textContent = `${words()} palavras. Sugestão: pelo menos ${p.min_words}.`; };
    t.input.addEventListener('input', draw);
    draw();
    return { el: h('div', { class: 'stack' }, scene(p), (p.story || p.text) && h('p', { class: 'prewrap' }, p.story || p.text),
      p.questions?.length && h('ol', {}, p.questions.map(q => h('li', {}, q))), terms(p), t.el, count),
      read: () => ({ text: t.input.value }), ready: () => t.input.value.trim(), open: true };
  },
  speaking(a) {
    const p = a.payload;
    let blob = null;
    const rec = recorder(b => { blob = b; el.dispatchEvent(new Event('input', { bubbles: true })); });
    const t = textInput('Transcrição, se quiser correção da IA', { long: true, draft: draftKey(a), hint: 'O áudio fica só no seu servidor; a IA lê apenas este texto.' });
    const el = h('div', { class: 'stack' }, scene(p), p.sentence && h('p', { class: 'big' }, p.sentence),
      p.text && [h('p', { class: 'big' }, p.text), listen(p)],
      p.phrases && h('ul', { class: 'list' }, p.phrases.map(f => h('li', {}, h('p', { class: 'big' }, f), listen({ text: f })))),
      p.counterarguments && h('div', { class: 'tight' }, h('h3', {}, 'Responda também a'), h('ul', {}, p.counterarguments.map(c => h('li', {}, c)))),
      terms(p), p.seconds && h('p', { class: 'muted' }, `Fale por cerca de ${p.seconds} segundos.`), rec.el, t.el);
    return { el, read: () => ({ text: t.input.value }), ready: () => true, open: true, speaking: true, recording: () => blob, stop: rec.stop };
  },
};
const pick = a => renderers[a.type]
  || (['error_correction', 'transformation', 'written_translation'].includes(a.type) && renderers.sentence)
  || (['dictation', 'audio_translation', 'progressive_listening'].includes(a.type) && renderers.audio)
  || (a.skill === 'writing' ? renderers.writing : renderers.speaking);

const RATINGS = ['Muito ruim', 'Ruim', 'Bom', 'Muito bom'];
const ratingButtons = on => h('div', { class: 'ratings' }, RATINGS.map((r, i) => btn(r, busy(() => on(i + 1)))));

function flashcard(a, submit, next, root) {
  const p = a.payload;
  const face = h('div', { class: 'panel card' });
  const controls = h('div', { class: 'stack' });
  const front = [h('p', { class: 'term' }, p.front), btn('Ouvir', busy(() => play(p.front)), 'quiet')];
  face.append(...front);
  const reveal = btn('Mostrar resposta', () => {
    face.replaceChildren(...[...front, p.pronunciation && h('p', { class: 'muted' }, p.pronunciation), h('p', { class: 'big' }, p.back),
      p.explanation && h('p', {}, p.explanation),
      p.examples.map(e => h('div', { class: 'tight' }, h('p', {}, e.text), h('p', { class: 'muted small' }, e.translation)))].flat().filter(Boolean));
    controls.replaceChildren(h('p', { class: 'muted small' }, 'Como foi lembrar?'), ratingButtons(async n => {
      const r = await submit({}, n);
      next(r);
    }));
  }, 'primary wide');
  controls.append(reveal);
  root.append(face, controls);
  reveal.focus();
}

// Mostra uma atividade e chama next(resultado) quando o usuário continua.
export function mount(root, a, { sessionId, next }) {
  stopAudio();
  const started = Date.now();
  let mediaId = null;
  const submit = (response, self_rating = null) => post('/attempts', {
    activity_id: a.id, response, self_rating, duration_ms: Date.now() - started, session_id: sessionId ?? null, media_id: mediaId,
  });
  root.replaceChildren(h('div', { class: 'tight' }, h('p', { class: 'muted small' }, TYPE_NAMES[a.type]),
    a.type !== 'cloze' && h('h2', {}, a.prompt)));
  if (a.type === 'flashcard') return flashcard(a, submit, next, root);
  if (a.type === 'external_conversation') {
    root.append(h('a', { class: 'btn primary', href: `#/conversa?tema=${encodeURIComponent(a.payload.topic)}&objetivos=${encodeURIComponent(a.payload.goals.join('; '))}` }, 'Preparar conversa'));
    return;
  }

  const r = pick(a)(a);
  const foot = h('div', { class: 'stack' });
  const check = btn(r.open ? (r.speaking ? 'Concluir' : 'Salvar texto') : 'Verificar', busy(() => send()), 'primary wide');
  const body = h('form', { class: 'stack', onsubmit: e => { e.preventDefault(); if (!check.disabled && check.isConnected) check.click(); } }, r.el);
  const sync = () => { check.disabled = !r.ready(); };
  body.addEventListener('input', sync);
  body.addEventListener('click', sync);
  if (a.payload.hint) body.append(h('details', {}, h('summary', {}, 'Dica'), h('p', {}, a.payload.hint)));
  foot.append(check);
  root.append(body, foot);
  sync();
  r.focus?.focus({ preventScroll: true });

  const lock = () => body.querySelectorAll('input, textarea, button').forEach(x => {
    if (!x.textContent.startsWith('Ouvir')) x.disabled = true;
  });
  const transcript = a.skill === 'listening' && a.payload.text;
  function result(res) {
    lock();
    const ok = res.correct;
    const kind = ok === null ? '' : ok ? (res.accent_only ? 'warn' : 'good') : 'bad';
    const title = ok === null || r.open ? 'Salvo' : ok ? (res.accent_only ? 'Certo, mas confira os acentos' : 'Certo') : 'Ainda não';
    const go = btn('Continuar', () => next(res), 'primary wide');
    foot.replaceChildren(h('div', { class: `note ${r.open ? '' : kind}`, role: 'status' }, h('h2', {}, title),
      !r.open && (!ok || res.accent_only) && h('p', {}, h('b', {}, 'Resposta: '), res.expected),
      transcript && transcript !== res.expected && h('p', {}, h('b', {}, 'Áudio: '), transcript),
      res.explanation && h('p', {}, res.explanation),
      r.open && res.submission_id && res.given && h('p', {}, 'O texto entra na próxima análise da IA.')), go);
    go.focus();
  }
  async function send() {
    r.stop?.();
    if (r.speaking) {
      const blob = r.recording();
      lock();
      const reference = a.payload.reference;
      foot.replaceChildren(reference && h('div', { class: 'note' }, h('p', {}, h('b', {}, 'Sugestão: '), reference), listen({ text: reference })),
        h('p', {}, blob ? 'Ouça sua gravação. Como você se saiu?' : 'Como você se saiu?'), ratingButtons(async n => {
          if (blob && !mediaId) mediaId = await uploadRecording(blob);
          const res = await submit(r.read(), n);
          localStorage.removeItem(draftKey(a));
          result(res);
        }));
      return;
    }
    const res = await submit(r.read());
    if (res.saved) { localStorage.removeItem(draftKey(a)); return result(res); }
    // Pode haver outra formulação correta: o usuário compara e decide.
    lock();
    foot.replaceChildren(h('div', { class: 'note warn' }, h('h2', {}, 'Compare com a referência'), h('p', { class: 'big' }, res.expected),
      transcript && h('p', {}, h('b', {}, 'Áudio: '), transcript), res.explanation && h('p', {}, res.explanation)),
      h('p', {}, 'Sua resposta diz o mesmo, sem erros?'),
      h('div', { class: 'row' }, btn('Sim, está certa', busy(async () => result(await submit(r.read(), 3)))),
        btn('Não, errei', busy(async () => result(await submit(r.read(), 2))))));
  }
}
