import { SKILLS, TYPE_NAMES, api, btn, busy, copy, date, get, h, mediaUrl, post, state, stopAudio, toast, token } from './core.js';
import { mount } from './player.js';

const view = document.getElementById('view');
const q = (params = {}) => '?' + new URLSearchParams({ language: state.lang, ...params });
const show = (...els) => view.replaceChildren(...els.flat().filter(Boolean));
const go = hash => { if (location.hash === hash) route(); else location.hash = hash; };
const minutes = ms => Math.round(Number(ms) / 60000);
const percent = r => (r.graded ? `${Math.round(100 * r.correct / r.graded)}%` : 'sem nota');
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// ---------- Acesso ----------
function login() {
  document.getElementById('top').hidden = document.getElementById('nav').hidden = true;
  const input = h('input', { type: 'password', autocomplete: 'current-password', required: true });
  show(h('form', { class: 'stack', onsubmit: async e => {
    e.preventDefault();
    token.set(input.value.trim());
    try { await start(); } catch (err) { toast(err.message); }
  } }, h('h1', {}, 'Lingue'), h('p', { class: 'muted' }, 'Cole o token deste servidor. Para vê-lo, rode no computador: .venv/bin/python cli.py token'),
    h('label', {}, 'Token de acesso', input), h('button', { class: 'btn primary wide' }, 'Entrar')));
}
addEventListener('logout', login);

function drawLanguages() {
  document.documentElement.dataset.lang = state.lang;
  document.getElementById('langs').replaceChildren(...state.languages.map(l => h('button', {
    type: 'button', 'aria-pressed': String(l.code === state.lang),
    onclick: busy(async () => {
      if (l.code === state.lang) return;
      state.settings = await api('PATCH', '/settings', { language: l.code });
      state.lang = l.code;
      drawLanguages();
      const base = location.hash.split(/[/?]/)[1];
      go(base === 'sessao' || base === 'cartoes' ? '#/hoje' : `#/${base || 'hoje'}`);
    }),
  }, l.name)));
}

// ---------- Hoje ----------
async function home() {
  const [s, concepts, d] = await Promise.all([get('/stats' + q({ days: 30 })), get('/concepts' + q({ limit: 200 })), get('/ai/diagnosis' + q())]);
  const c = s.counts, goal = state.settings.daily_goal_minutes, done = minutes(c.today_ms);
  const rate = k => k.prior_attempts ? k.prior_correct / k.prior_attempts : 1;
  const weak = concepts.filter(k => k.status !== 'mastered' && (k.errors > 0 || (k.prior_attempts >= 5 && rate(k) < 0.7)))
    .sort((a, b) => b.errors - a.errors || rate(a) - rate(b)).slice(0, 5);
  const fresh = concepts.filter(k => k.status === 'new' && k.translation).length;
  const waiting = c.pending_submissions + c.pending_reports;
  show(
    h('section', { class: 'panel lead' }, h('h1', {}, done >= goal ? 'Meta de hoje cumprida' : 'Sua sessão de hoje'),
      h('p', {}, `${state.settings.session_size} atividades variadas. ${done} de ${goal} minutos estudados hoje.`),
      h('div', {}, h('a', { class: 'btn', href: '#/sessao' }, done ? 'Fazer outra sessão' : 'Começar'))),
    h('section', { class: 'panel' }, h('div', { class: 'row between' }, h('div', { class: 'tight' },
      h('h2', {}, c.due_reviews ? plural(c.due_reviews, 'palavra para revisar', 'palavras para revisar')
        : fresh ? plural(fresh, 'palavra nova para conhecer', 'palavras novas para conhecer') : 'Nenhuma revisão vencida'),
      s.streak_days > 0 && h('p', { class: 'muted' }, plural(s.streak_days, 'dia seguido de estudo', 'dias seguidos de estudo'))),
      h('a', { class: 'btn', href: '#/cartoes' }, 'Abrir cartões'))),
    (c.proposed_corrections > 0 || waiting > 0) && h('section', { class: 'panel' }, h('h2', {}, 'Correções'),
      c.proposed_corrections > 0 && h('p', {}, `${plural(c.proposed_corrections, 'correção da IA espera', 'correções da IA esperam')} sua revisão, em `,
        h('a', { href: '#/escrita' }, 'Escrita'), ' ou ', h('a', { href: '#/conversa' }, 'Conversa'), '.'),
      waiting > 0 && h('p', { class: 'muted' }, `${plural(waiting, 'texto aguarda', 'textos aguardam')} análise.`)),
    weak.length > 0 && h('section', { class: 'panel' }, h('h2', {}, 'Para reforçar'), h('ul', { class: 'list' }, weak.map(k =>
      h('li', { class: 'row between' }, h('span', {}, h('b', {}, k.term), k.translation && ` ${k.translation}`),
        h('span', { class: 'muted small' }, k.errors ? plural(k.errors, 'erro', 'erros') : `${Math.round(rate(k) * 100)}% de acerto`))))),
    d.diagnosis && h('section', { class: 'panel' }, h('h2', {}, `Análise de ${date(d.created_at)}`), h('p', { class: 'prewrap' }, d.diagnosis)),
  );
}

// ---------- Execução ----------
function run(items, { sessionId = null, back = '#/hoje', onend, rounds = false }) {
  document.body.classList.add('focus');
  document.getElementById('top').hidden = document.getElementById('nav').hidden = true;
  const queue = [...items], total = items.length;
  const bar = h('div'), stage = h('div', { class: 'stack' }), label = h('span', { class: 'muted small' });
  let done = 0;
  show(h('div', { class: 'row' }, h('a', { class: 'btn quiet', href: back }, 'Sair'), h('div', { class: 'progress' }, bar), label), stage);
  const step = () => {
    bar.style.width = `${100 * done / total}%`;
    label.textContent = `${done} de ${total}`;
    if (!queue.length) return onend();
    const a = queue.shift();
    mount(stage, a, { sessionId, next: res => {
      // Cartões voltam na rodada até três avaliações positivas seguidas.
      const finished = !rounds || (res.correct && res.review?.streak === 0);
      if (finished) done++; else queue.splice(Math.min(4, queue.length), 0, a);
      step();
    } });
    scrollTo(0, 0);
  };
  step();
}

async function session() {
  const s = await post('/sessions', { language: state.lang });
  run(s.items, { sessionId: s.id, onend: async () => {
    try {
      const r = await post(`/sessions/${s.id}/finish`);
      show(h('section', { class: 'panel lead' }, h('h1', {}, 'Sessão concluída'),
        h('p', {}, `${r.correct} de ${r.graded} respostas certas em ${Math.max(1, minutes(r.duration_ms))} min.`),
        h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/hoje' }, 'Voltar ao início'))));
    } catch (e) { toast(e.message); go('#/hoje'); }
  } });
}

async function cards() {
  const { items } = await get('/flashcards/queue' + q({ limit: 15 }));
  if (!items.length) return show(h('section', { class: 'panel' }, h('h1', {}, 'Cartões em dia'), h('p', {}, 'Nenhum cartão venceu. Pratique em outras modalidades para recordar e usar as palavras.'), h('div', {}, h('a', { class: 'btn primary', href: '#/praticar' }, 'Praticar'))));
  run(items, { rounds: true, onend: () => show(h('section', { class: 'panel lead' }, h('h1', {}, 'Rodada concluída'),
    h('p', {}, 'Cada cartão teve três avaliações positivas seguidas.'), h('div', {}, h('a', { class: 'btn', href: '#/hoje' }, 'Voltar ao início')))) });
}

async function practice(type) {
  if (type) {
    const { items } = await get('/activities' + q({ type, limit: 10 }));
    if (!items.length) { toast('Ainda não há atividades desta modalidade.'); return go('#/praticar'); }
    return run(items, { back: '#/praticar', onend: () => { toast('Prática concluída.'); go('#/praticar'); } });
  }
  const types = await get('/activities/types' + q());
  show(h('h1', {}, 'Praticar'), Object.entries(SKILLS).map(([skill, name]) => h('section', { class: 'stack' }, h('h2', {}, name),
    h('div', { class: 'types' }, types.filter(t => t.skill === skill).map(t =>
      btn([TYPE_NAMES[t.type], h('span', {}, t.total)], () => go(t.type === 'external_conversation' ? '#/conversa' : `#/praticar/${t.type}`), '', { disabled: !t.total }))))));
}

// ---------- Correções ----------
function corrections(item) {
  return item.errors.length > 0 && h('ul', { class: 'list' }, item.errors.map(e => {
    const actions = h('div', { class: 'row' });
    const decide = accept => busy(async () => {
      const r = await post(`/errors/${e.id}/decision`, { accept });
      actions.replaceChildren(h('span', { class: 'muted small' }, accept ? `Aceita. ${plural(r.activities, 'exercício criado', 'exercícios criados')}.` : 'Descartada.'));
    });
    if (e.status === 'proposed') actions.append(btn('Aceitar correção', decide(true), 'primary'), btn('Descartar', decide(false)));
    else actions.append(h('span', { class: 'muted small' }, e.status === 'accepted' ? 'Aceita' : 'Descartada'));
    return h('li', {}, h('p', {}, h('del', {}, e.original), ' → ', h('ins', {}, e.correction)), h('p', { class: 'small' }, e.explanation), actions);
  }));
}
function evaluation(item) {
  const v = item.evaluation;
  return v && h('div', { class: 'stack' },
    v.corrected_text && h('div', { class: 'note' }, h('h3', {}, 'Versão corrigida'), h('p', { class: 'prewrap' }, v.corrected_text)),
    v.feedback && h('p', { class: 'prewrap' }, v.feedback), corrections(item));
}

async function writing() {
  const [types, subs] = await Promise.all([get('/activities/types' + q()), get('/submissions' + q())]);
  const open = types.filter(t => t.skill === 'writing' && t.grading === 'open' && t.total);
  show(h('h1', {}, 'Escrita'),
    h('section', { class: 'stack' }, h('h2', {}, 'Escrever'), h('div', { class: 'types' }, open.map(t => btn(TYPE_NAMES[t.type], () => go(`#/praticar/${t.type}`))))),
    h('section', { class: 'stack' }, h('h2', {}, 'Seus textos'),
      !subs.length && h('p', { class: 'muted' }, 'Os textos que você escrever aparecem aqui com as correções.'),
      subs.map(s => h('article', { class: 'panel' }, h('div', { class: 'row between small muted' }, h('span', {}, `${TYPE_NAMES[s.type]}, ${date(s.created_at)}`),
        h('span', {}, { pending: 'Aguardando análise', evaluated: 'Corrigido', no_text: 'Só gravação' }[s.status])),
        h('p', {}, h('b', {}, s.payload.sentence || s.prompt)), s.text && h('p', { class: 'prewrap' }, s.text),
        s.media_id && btn('Ouvir gravação', busy(async e => {
          const b = e.currentTarget, src = await mediaUrl(s.media_id);
          b.replaceWith(h('audio', { controls: true, autoplay: true, src }));
        })), evaluation(s)))));
}

// ---------- Conversa ----------
const LEVELS = { beginner: 'iniciante', intermediate: 'intermediário', advanced: 'avançado' };
async function conversation(_, params) {
  const [reports, shadow] = await Promise.all([get('/conversations/reports' + q()), get('/shadowing' + q())]);
  const topic = h('input', { value: params.get('tema') || '', placeholder: 'viagens, trabalho, um filme…' });
  const goals = h('input', { value: params.get('objetivos') || '' });
  const level = h('select', {}, Object.values(LEVELS).map(l => h('option', { selected: l === LEVELS[state.settings.level] }, l)));
  const draft = `lingue.report.${state.lang}`;
  const report = h('textarea', { value: localStorage.getItem(draft) || '' });
  report.addEventListener('input', () => localStorage.setItem(draft, report.value));
  const promptBox = h('textarea', { 'aria-label': 'Prompt', rows: 9 });
  const promptArea = h('div', { class: 'stack', hidden: true }, promptBox, btn('Copiar prompt', busy(async () => { await copy(promptBox.value); toast('Prompt copiado. Cole no ChatGPT e inicie o modo de voz.'); }), 'primary'));
  const title = h('input'), mins = h('input', { type: 'number', min: 1, max: 600, inputmode: 'numeric' }), hard = h('input');
  show(h('h1', {}, 'Conversa'),
    h('section', { class: 'panel' }, h('h2', {}, 'Preparar conversa no ChatGPT'), h('label', {}, 'Tema', topic),
      h('div', { class: 'cols' }, h('label', {}, 'Nível', level), h('label', {}, 'Objetivos (opcional)', goals)),
      btn('Gerar prompt', busy(async () => {
        if (!topic.value.trim()) throw new Error('Escolha um tema.');
        promptBox.value = (await post('/conversations/prompt', { language: state.lang, topic: topic.value, level: level.value, goals: goals.value })).prompt;
        promptArea.hidden = false;
      })), promptArea),
    h('section', { class: 'panel' }, h('h2', {}, 'Guardar relatório'), h('label', {}, 'Relatório do ChatGPT', h('span', { class: 'muted' }, 'Cole como veio. Ele entra na próxima análise.'), report),
      btn('Salvar relatório', busy(async () => {
        if (!report.value.trim()) throw new Error('Cole o relatório antes de salvar.');
        await post('/conversations/reports', { language: state.lang, topic: topic.value.trim() || 'Conversa livre', level: level.value, prompt: promptBox.value, report: report.value });
        localStorage.removeItem(draft);
        toast('Relatório salvo.');
        go('#/conversa');
      }), 'primary')),
    reports.length > 0 && h('section', { class: 'stack' }, h('h2', {}, 'Relatórios'), reports.map(r => h('article', { class: 'panel' },
      h('div', { class: 'row between small muted' }, h('span', {}, `${r.topic}, ${date(r.created_at)}`), h('span', {}, r.status === 'pending' ? 'Aguardando análise' : 'Analisado')),
      h('details', {}, h('summary', {}, 'Ver relatório'), h('p', { class: 'prewrap' }, r.report)), evaluation(r)))),
    h('section', { class: 'panel' }, h('h2', {}, 'Registrar shadowing'), h('p', { class: 'muted' }, 'Para vídeos e séries praticados fora do app.'),
      h('div', { class: 'cols' }, h('label', {}, 'Título', title), h('label', {}, 'Minutos', mins)), h('label', {}, 'Dificuldades (opcional)', hard),
      btn('Registrar', busy(async () => {
        await post('/shadowing', { language: state.lang, title: title.value, minutes: Number(mins.value), difficulties: hard.value });
        toast('Shadowing registrado.');
        go('#/conversa');
      })),
      shadow.length > 0 && h('ul', { class: 'list' }, shadow.map(s => h('li', {}, h('span', {}, `${s.title}, ${s.minutes} min`), h('span', { class: 'muted small' }, [date(s.practiced_on + 'T12:00'), s.difficulties].filter(Boolean).join('. ')))))));
}

// ---------- Progresso ----------
const STATUS = { new: 'Nova', learning: 'Aprendendo', recognized: 'Reconhece', recalled: 'Recorda', mastered: 'Domina' };
async function progress(_, params) {
  const days = Number(params.get('dias')) || 7;
  const [s, concepts] = await Promise.all([get('/stats' + q({ days })), get('/concepts' + q({ limit: 200 }))]);
  const max = Math.max(1, ...s.daily.map(d => Number(d.duration_ms)));
  const readout = h('p', { class: 'muted small', 'aria-live': 'polite' }, 'Toque numa barra para ver o dia.');
  const describe = d => `${date(d.day + 'T12:00')}: ${minutes(d.duration_ms)} min, ${plural(d.attempts, 'resposta', 'respostas')}, acerto ${percent(d)}`;
  show(h('div', { class: 'row between' }, h('h1', {}, 'Progresso'), h('label', { class: 'small' }, h('select', { 'aria-label': 'Período', onchange: e => go(`#/progresso?dias=${e.target.value}`) },
    [7, 30, 90].map(n => h('option', { value: n, selected: n === days }, `Últimos ${n} dias`))))),
    h('section', { class: 'panel figures' },
      h('div', {}, h('strong', {}, percent(s.totals)), 'de acerto'), h('div', {}, h('strong', {}, `${minutes(s.totals.duration_ms)} min`), 'de estudo'),
      h('div', {}, h('strong', {}, s.retention.reviews ? `${Math.round(100 * s.retention.retained / s.retention.reviews)}%` : 'sem dados'), 'de retenção após 1 dia ou mais'),
      s.counts.shadowing_minutes > 0 && h('div', {}, h('strong', {}, `${s.counts.shadowing_minutes} min`), 'de shadowing')),
    s.totals.attempts === 0 ? h('p', { class: 'muted' }, 'Ainda não há respostas neste período. Faça uma sessão para ver a evolução.') : [
      h('section', { class: 'panel' }, h('h2', {}, 'Minutos por dia'), h('div', { class: 'bars' }, s.daily.map(d => h('button', {
        type: 'button', 'aria-label': describe(d), onclick: () => { readout.textContent = describe(d); }, onpointerenter: () => { readout.textContent = describe(d); },
      }, h('i', { 'height%': 100 * Number(d.duration_ms) / max })))),
        h('div', { class: 'row between small muted' }, h('span', {}, date(s.daily[0].day + 'T12:00')), h('span', {}, `máximo ${Math.max(1, minutes(max))} min`), h('span', {}, 'hoje')), readout,
        h('details', {}, h('summary', {}, 'Ver em tabela'), h('div', { class: 'scroll' }, h('table', {}, h('tr', {}, h('th', {}, 'Dia'), h('th', { class: 'n' }, 'Min'), h('th', { class: 'n' }, 'Respostas'), h('th', { class: 'n' }, 'Acerto')),
          s.daily.map(d => h('tr', {}, h('td', {}, date(d.day + 'T12:00')), h('td', { class: 'n' }, minutes(d.duration_ms)), h('td', { class: 'n' }, d.attempts), h('td', { class: 'n' }, percent(d)))))))),
      h('section', { class: 'panel' }, h('h2', {}, 'Acerto por competência'), Object.keys(SKILLS).map(name => s.by_skill.find(k => k.skill === name)).filter(Boolean).map(k => h('div', { class: 'hbar', title: `${k.correct} de ${k.graded}` }, h('span', {}, SKILLS[k.skill]),
        h('div', {}, h('i', { 'width%': k.graded ? 100 * k.correct / k.graded : 0 })), h('span', {}, `${percent(k)} de ${k.graded}`)))),
      h('section', { class: 'panel' }, h('h2', {}, 'Por modalidade'), h('div', { class: 'scroll' }, h('table', {}, h('tr', {}, h('th', {}, 'Modalidade'), h('th', {}, 'Correção'), h('th', { class: 'n' }, 'Respostas'), h('th', { class: 'n' }, 'Acerto'), h('th', { class: 'n' }, 'Tempo médio')),
        s.by_type.map(t => h('tr', {}, h('td', {}, TYPE_NAMES[t.type]), h('td', {}, { deterministic: 'Automática', self: 'Autoavaliação', pending_ai: 'Aguarda IA' }[t.evaluation]), h('td', { class: 'n' }, t.attempts), h('td', { class: 'n' }, percent(t)), h('td', { class: 'n' }, `${Math.round(t.avg_ms / 1000)} s`)))))),
    ],
    s.recurring_errors.length > 0 && h('section', { class: 'panel' }, h('h2', {}, 'Erros recorrentes'), h('ul', { class: 'list' }, s.recurring_errors.map(e => h('li', {}, h('div', { class: 'row between' }, h('b', {}, e.term), h('span', { class: 'muted small' }, plural(e.occurrences, 'vez', 'vezes'))), h('p', { class: 'small' }, h('del', {}, e.last_original), ' → ', h('ins', {}, e.last_correction)))))),
    h('section', { class: 'panel' }, h('h2', {}, 'Palavras e estruturas'), h('p', { class: 'muted small' }, 'Só “Domina” quem recorda sem ajuda e usa em texto ou fala.'),
      h('ul', { class: 'list' }, concepts.map(k => h('li', { class: 'row between' }, h('span', {}, h('b', {}, k.term), k.translation && ` ${k.translation}`), h('span', { class: 'muted small' }, STATUS[k.status]))))));
}

// ---------- Ajustes ----------
function wordsPanel() {
  const words = h('textarea', { placeholder: 'dejar de = parar de | Dejé de fumar. = Parei de fumar.' });
  const parse = text => text.split('\n').map(l => l.trim()).filter(Boolean).map((line, i) => {
    const [head, ...examples] = line.split('|').map(p => p.split('=').map(x => x.trim()));
    if (head.length !== 2 || !head[0] || !head[1]) throw new Error(`Linha ${i + 1}: use palavra = tradução.`);
    return { term: head[0], translation: head[1], examples: examples.filter(e => e[0]).map(([text, translation = '']) => ({ text, translation })) };
  });
  return h('section', { class: 'panel' }, h('h2', {}, 'Adicionar palavras e frases'),
    h('label', {}, 'Uma por linha', h('span', { class: 'muted' }, 'palavra = tradução | frase = tradução da frase. Com frases, o app também cria lacunas, ditado, tradução e ordenação.'), words),
    btn('Adicionar', busy(async () => {
      const items = parse(words.value);
      if (!items.length) throw new Error('Escreva ao menos uma palavra.');
      const r = await post('/vocabulary', { language: state.lang, items });
      words.value = '';
      toast(`${plural(items.length, 'item', 'itens')} e ${plural(r.created, 'atividade nova', 'atividades novas')}.`);
    }), 'primary'));
}
async function importText(text) {
  if (!text.trim()) throw new Error('Escolha um arquivo ou cole o conteúdo.');
  const clean = text.trim().replace(/^```(?:json)?\s*|\s*```$/g, '');
  if (!clean.startsWith('{')) return post('/vocabulary/csv', { language: state.lang, csv: clean });
  let data;
  try { data = JSON.parse(clean); } catch { throw new Error('O JSON está incompleto ou inválido.'); }
  if (data.words) return post('/import/legacy', { language: 'es', data });
  if ('evaluations' in data || 'diagnosis' in data || 'priority_concepts' in data) return post('/ai/results', data);
  return post('/activities/import', data);
}
async function settings() {
  const s = state.settings;
  const num = (key, min, max) => h('input', { type: 'number', min, max, value: s[key], inputmode: 'numeric', name: key });
  const size = num('session_size', 3, 40), goal = num('daily_goal_minutes', 1, 240);
  const level = h('select', {}, Object.entries(LEVELS).map(([k, v]) => h('option', { value: k, selected: k === s.level }, v)));
  const intervals = h('input', { value: s.intervals_days.join(', ') });
  const mix = Object.fromEntries(['review', 'difficulty', 'new', 'challenge'].map(k => [k, h('input', { type: 'number', min: 0, max: 100, value: s.mix[k], inputmode: 'numeric' })]));
  const toggles = Object.entries(TYPE_NAMES).filter(([t]) => t !== 'external_conversation').map(([t, name]) => {
    const box = h('input', { type: 'checkbox', checked: !s.disabled_types.includes(t) });
    return { t, box, el: h('label', { class: 'check' }, box, name) };
  });
  const paste = h('textarea', { placeholder: 'Cole aqui o JSON da IA ou o CSV' });
  const file = h('input', { type: 'file', accept: '.json,.csv,application/json,text/csv,text/plain' });
  file.addEventListener('change', async () => { if (file.files[0]) paste.value = await file.files[0].text(); });
  const result = h('p', { class: 'prewrap', role: 'status' });
  show(h('h1', {}, 'Ajustes'), wordsPanel(),
    h('section', { class: 'panel' }, h('h2', {}, 'Análise por IA'), h('p', {}, 'Copie o prompt, envie ao ChatGPT ou ao Claude e cole a resposta abaixo. No computador, “cli.py analyze” faz tudo sozinho.'),
      h('div', {}, btn('Copiar prompt de análise', busy(async () => { await copy((await get('/ai/prompt' + q())).prompt); toast('Prompt copiado, com seus textos, erros e estatísticas.'); }), 'primary'))),
    h('section', { class: 'panel' }, h('h2', {}, 'Importar'), h('label', {}, 'Arquivo', file), h('label', {}, 'Conteúdo', h('span', { class: 'muted' }, 'Resposta da IA, atividades em JSON, backup antigo ou CSV com term e translation.'), paste),
      btn('Importar', busy(async () => {
        result.textContent = '';
        try {
          const r = await importText(paste.value);
          result.textContent = `${plural(r.created, 'atividade nova', 'atividades novas')}, ${plural(r.updated, 'atualizada', 'atualizadas')}.` + (r.errors_proposed ? ` ${plural(r.errors_proposed, 'correção espera', 'correções esperam')} sua revisão.` : '');
          paste.value = ''; file.value = '';
        } catch (e) { result.textContent = `Nada foi importado.\n${e.message}`; }
      })), result,
      h('div', {}, btn('Copiar vocabulário em CSV', busy(async () => { await copy((await get('/vocabulary/csv' + q())).csv); toast('Vocabulário copiado em CSV.'); }), 'quiet'))),
    h('section', { class: 'panel' }, h('h2', {}, 'Estudo'), h('div', { class: 'cols' }, h('label', {}, 'Nível', level), h('label', {}, 'Atividades por sessão', size), h('label', {}, 'Meta diária (min)', goal)),
      h('label', {}, 'Intervalos de revisão, em dias', intervals), h('h3', {}, 'Composição da sessão (%)'),
      h('div', { class: 'cols' }, h('label', {}, 'Revisão', mix.review), h('label', {}, 'Dificuldades', mix.difficulty), h('label', {}, 'Conteúdo novo', mix.new), h('label', {}, 'Desafios', mix.challenge)),
      h('details', {}, h('summary', {}, 'Modalidades na sessão'), h('div', { class: 'cols' }, toggles.map(t => t.el))),
      btn('Salvar ajustes', busy(async () => {
        state.settings = await api('PATCH', '/settings', {
          level: level.value, session_size: Number(size.value), daily_goal_minutes: Number(goal.value),
          intervals_days: intervals.value.split(',').map(Number), mix: Object.fromEntries(Object.entries(mix).map(([k, i]) => [k, Number(i.value)])),
          disabled_types: toggles.filter(t => !t.box.checked).map(t => t.t),
        });
        toast('Ajustes salvos.');
      }), 'primary')),
    h('section', {}, btn('Sair deste aparelho', () => { token.clear(); login(); }, 'quiet'),
      window.LingueAndroid && btn('Trocar servidor', () => window.LingueAndroid.changeServer(), 'quiet')));
}

// ---------- Rotas ----------
const routes = { hoje: home, sessao: session, cartoes: cards, praticar: practice, escrita: writing, conversa: conversation, progresso: progress, ajustes: settings };
async function route() {
  if (!token.get()) return login();
  stopAudio();
  const [path, query] = location.hash.slice(2).split('?');
  const [name, arg] = path.split('/');
  const key = routes[name] ? name : 'hoje';
  document.body.classList.remove('focus');
  document.getElementById('top').hidden = document.getElementById('nav').hidden = false;
  document.querySelectorAll('#nav a').forEach(a => a.toggleAttribute('aria-current', a.getAttribute('href') === `#/${key}`));
  try {
    await routes[key](arg, new URLSearchParams(query));
    view.focus({ preventScroll: true });
    scrollTo(0, 0);
  } catch (e) {
    if (token.get()) show(h('section', { class: 'panel' }, h('h1', {}, 'Não deu para abrir'), h('p', { class: 'prewrap' }, e.message), h('div', { class: 'row' }, btn('Tentar de novo', route, 'primary'), h('a', { class: 'btn', href: '#/hoje' }, 'Início'))));
  }
}
async function start() {
  [state.languages, state.settings] = await Promise.all([get('/languages'), get('/settings')]);
  state.lang = state.settings.language;
  drawLanguages();
  await route();
}
addEventListener('hashchange', route);
if (token.get()) start().catch(e => { if (token.get()) show(h('section', { class: 'panel' }, h('h1', {}, 'Servidor indisponível'), h('p', {}, e.message), h('div', {}, btn('Tentar de novo', () => location.reload(), 'primary')))); });
else login();
