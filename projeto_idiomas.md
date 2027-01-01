# Aplicativo de aprendizado adaptativo de idiomas

## 1. Objetivo

Construir um aplicativo pessoal de estudo de idiomas, inicialmente espanhol, com atividades variadas, revisão espaçada e análise de progresso por inteligência artificial. O sistema deve transformar dificuldades reais de escrita, compreensão e conversação em exercícios personalizados, evitando sessões repetitivas.

## 2. Arquitetura proposta

- Android: aplicativo WebView com HTML, CSS e JavaScript; ponte Kotlin para gravação e reprodução de áudio quando necessário.
- Backend: Python com FastAPI, executado no computador pessoal.
- Banco: PostgreSQL no computador, acessível somente pelo backend.
- Rede: Tailscale ou outra VPN, com HTTPS, autenticação da API e acesso restrito aos dispositivos autorizados.
- CLI: interface de terminal para consultar estatísticas, exportar relatórios e importar atividades.
- IA externa: análise de relatórios e geração de atividades em JSON, inicialmente por transferência manual de conteúdo.

```mermaid
flowchart TD
    A[Android WebView] -->|VPN e HTTPS| B[FastAPI]
    B --> C[(PostgreSQL)]
    D[CLI Python] --> B
    D -->|Exportação JSON| E[IA externa]
    E -->|Atividades JSON| D
    A -->|Copiar prompt| F[ChatGPT por voz]
    F -->|Relatório copiado manualmente| A
    G[Vídeos e séries: shadowing externo] -.->|Registro opcional| A
```

Não conectar o WebView diretamente ao PostgreSQL nem distribuir credenciais do banco no APK. O servidor precisa estar ligado e acessível para sincronização. Um modo offline com fila local é uma evolução opcional.

## 3. Modelos de atividades aprovados

### 3.1. Vocabulário e gramática

| ID | Modelo | Funcionamento |
|---|---|---|
| flashcard | Flashcards | Frente e verso; tradução, conceito, pronúncia e exemplos quando aplicável. |
| matching | Associação de pares | Relacionar palavras, traduções, sinônimos, antônimos e conceitos. |
| cloze | Preenchimento de lacunas | Completar frases com palavras ou conjugações, com ou sem alternativas. |
| word_order | Ordenação de palavras | Organizar palavras embaralhadas para formar frases. |
| error_correction | Correção de erros | Identificar e corrigir erros, especialmente os cometidos pelo usuário. |
| transformation | Transformação de frases | Alterar tempo verbal, pronome ou construção gramatical. |

A associação visual de objetos (modelo 02 da proposta anterior) não foi selecionada. Isso não exclui as atividades de descrição de imagens aprovadas abaixo.

### 3.2. Escrita e leitura

| ID | Modelo | Funcionamento |
|---|---|---|
| written_translation | Tradução escrita | Traduzir frases sem alternativas. |
| guided_writing | Escrita dirigida | Produzir texto com vocabulário ou estruturas obrigatórias. |
| diary | Diário pessoal | Relatar acontecimentos e experiências. |
| story_continuation | Continuação de história | Desenvolver uma narrativa incompleta. |
| image_writing | Descrição escrita de imagem | Descrever uma cena apresentada. |
| reading_summary | Resumo e interpretação | Ler, interpretar e resumir um texto. |

### 3.3. Compreensão auditiva

| ID | Modelo | Funcionamento |
|---|---|---|
| dictation | Ditado | Escutar e transcrever. |
| audio_translation | Tradução auditiva | Escutar e traduzir ou explicar o significado. |
| listening_comprehension | Interpretação de áudio | Responder perguntas sobre um diálogo ou narrativa. |
| phonetic_discrimination | Identificação fonética | Diferenciar palavras com sons semelhantes. |
| audio_cloze | Áudio com lacunas | Completar a transcrição de um áudio. |
| progressive_listening | Escuta progressiva | Ouvir conteúdo em velocidades diferentes. |

Áudios podem ser produzidos por TTS ou importados de fontes autorizadas.

### 3.4. Produção oral

| ID | Modelo | Funcionamento |
|---|---|---|
| read_aloud | Leitura em voz alta | Ler um texto e gravar a resposta. |
| oral_translation | Tradução oral | Traduzir uma frase oralmente. |
| monologue | Monólogo improvisado | Falar sobre um assunto sorteado. |
| image_speaking | Descrição visual oral | Descrever uma imagem espontaneamente. |
| debate | Debate | Defender uma opinião e responder contra-argumentos; pode usar o fluxo externo de voz. |
| corrective_repetition | Repetição corretiva | Praticar frases e sons que causaram dificuldades. |
| external_conversation | Conversação com ChatGPT | Copiar prompt, conversar externamente por voz e importar relatório. |

### 3.5. Shadowing externo

O shadowing será realizado fora do aplicativo, com vídeos e séries. Não será implementado um player dedicado a essa modalidade. Opcionalmente, o aplicativo poderá registrar título, duração, data e dificuldades percebidas, sem exigir integração com serviços de streaming.

## 4. Conversação por voz com ChatGPT

O aplicativo terá uma tela dedicada com prompt copiável e um campo de notas para colar o relatório final. Não haverá implementação de um modelo próprio de conversação em tempo real no escopo inicial.

Fluxo:

1. Selecionar tema, idioma, nível e objetivos da conversa.
2. Gerar um prompt com conceitos prioritários e erros anteriores.
3. Copiar o prompt e iniciar uma conversa por voz no ChatGPT.
4. Solicitar ao ChatGPT um relatório ao terminar.
5. Colar o relatório no bloco de notas do aplicativo e salvar o registro original.
6. Incluir o relatório na próxima exportação para a IA analisar e gerar atividades corretivas.

### Prompt-base proposto

> Atue como meu parceiro de conversação em espanhol. Converse naturalmente comigo sobre [tema], considerando meu nível [nível]. Procure criar oportunidades para eu utilizar [conceitos prioritários]. Corrija erros relevantes sem interromper excessivamente o diálogo. Quando eu disser que terminei, produza um relatório com resumo, frases que falei incorretamente, correções, explicações, vocabulário desconhecido, dificuldades gramaticais, observações de pronúncia quando verificáveis e sugestões de exercícios. Diferencie erros observados de hipóteses e não invente exemplos que eu não tenha falado.

O relatório pode ser texto livre. Uma versão JSON opcional facilitará a importação estruturada. Avaliações de pronúncia fornecidas por IA não devem ser tratadas como medições fonéticas precisas sem evidência suficiente.

## 5. Ciclo de correção da escrita

Toda palavra ou expressão realmente utilizada de forma incorreta em textos deve alimentar a fila de aprendizado, juntamente com erros de gramática e construções. Não transformar palavras corretas ou simples preferências estilísticas em erros.

1. Salvar texto original e contexto da atividade.
2. Avaliar o texto por IA, preservando original e versão corrigida.
3. Extrair cada erro com trecho original, correção, explicação, categoria e conceito associado.
4. Criar ou atualizar flashcards para os conceitos afetados, evitando duplicatas sem perder ocorrências históricas.
5. Gerar exercícios complementares de lacunas, tradução, transformação, ditado ou produção oral conforme o erro.
6. Revisar em novos contextos e verificar retenção.

Exemplo: `Yo olvidó la frase` → `Yo olvidé la frase` ou `Se me olvidó la frase`, conforme a construção desejada. O erro gera revisão de conjugação e exercícios de uso contextual, não apenas memorização da palavra isolada.

A avaliação poderá ocorrer em lote pela IA externa; textos ainda não corrigidos permanecem com status pendente. Sugere-se permitir revisão manual de correções antes de consolidá-las.

## 6. Motor adaptativo

A unidade central de aprendizagem é o conceito: palavra, expressão, construção, conjugação ou contraste fonético. Um conceito pode estar associado a várias atividades e competências.

- Registrar tentativas individuais, inclusive erros repetidos.
- Priorizar revisões vencidas, erros recorrentes e competências com pouca evidência de domínio.
- Alternar modalidades e contextos para reduzir monotonia e evitar memorização mecânica de respostas.
- Diferenciar reconhecimento, recuperação ativa e aplicação espontânea.
- Nos flashcards, permitir avaliações muito ruim, ruim, bom e muito bom. Como regra inicial proposta, três avaliações positivas consecutivas encerram a rodada; erros reiniciam a sequência.
- Revisão espaçada inicial proposta: 1, 3, 7, 15 e 30 dias, ajustável conforme retenção.
- Não considerar um conceito plenamente dominado apenas porque foi reconhecido em um flashcard.

Distribuição inicial sugerida: 40% revisão, 30% correção de dificuldades, 20% conteúdo novo e 10% desafios. Os percentuais são configuráveis, não requisitos fixos.

## 7. Modelo de dados conceitual

| Entidade | Responsabilidade |
|---|---|
| languages | Idiomas e configurações de estudo. |
| concepts | Vocabulário, gramática e demais unidades de aprendizagem. |
| activities | Tipo, instruções, dificuldade e conteúdo específico. |
| activity_concepts | Relação muitos-para-muitos entre atividades e conceitos. |
| sessions | Sessões de estudo e duração. |
| attempts | Respostas, avaliações, tempo e modalidade. |
| errors | Ocorrências de erros e respectivas correções. |
| review_states | Estado de revisão por conceito e modalidade quando aplicável. |
| submissions | Textos, transcrições e referências a gravações. |
| conversation_reports | Prompts, relatórios originais e dados extraídos. |
| media | Referências a imagens e áudios. |
| ai_batches | Exportações, importações, versão e origem dos resultados. |

Usar colunas relacionais para dados consultados frequentemente e JSONB para conteúdo específico de cada modalidade. Manter histórico de tentativas imutável sempre que possível; o estado de revisão pode ser recalculado. Áudios podem ficar no sistema de arquivos com referências no banco.

## 8. Contrato de atividades — proposta preliminar

```json
{
  "schema_version": 1,
  "language": "es",
  "activities": [
    {
      "external_id": "es-cloze-001",
      "type": "cloze",
      "difficulty": "intermediate",
      "concepts": ["llevar_duration_gerund"],
      "prompt": "Llevo dos meses ___ español.",
      "payload": {
        "accepted_answers": ["estudiando"],
        "explanation": "Llevar + tempo + gerúndio expressa duração."
      }
    }
  ]
}
```

Cada modalidade terá um esquema específico de payload. Validar versões, tipos, campos obrigatórios e referências antes de importar. Importações repetidas não devem duplicar atividades com o mesmo identificador e origem. Respostas abertas admitem múltiplas formulações válidas e avaliação qualitativa.

## 9. Estatísticas e integração por CLI

Indicadores: acertos por modalidade e competência, retenção após intervalos, tempo de resposta, tempo estudado, conceitos revisados, revisões pendentes, erros recorrentes, evolução temporal e volume de evidências por competência. Separar autoavaliação, correção determinística e avaliação por IA.

Comandos propostos (ainda não implementados):

```bash
# Consulta desempenho dos últimos sete dias, agrupado por competência e modalidade.
python cli.py stats --days 7

# Recupera erros recorrentes dos últimos 30 dias, com contexto e correções disponíveis.
python cli.py errors --days 30

# Exporta relatório estruturado para enviar à IA, incluindo notas de conversação
# e textos pendentes de avaliação, sem credenciais ou dados desnecessários.
python cli.py export --format json > progresso.json

# Valida o arquivo de atividades produzido pela IA antes de persistir no banco.
python cli.py import atividades.json
```

A IA deverá devolver diagnóstico, correções estruturadas, conceitos prioritários e atividades compatíveis com o contrato. A aplicação deve validar o retorno e preservar sua origem. Não enviar gravações ou informações pessoais desnecessárias por padrão.

## 10. Telas principais

- Início: sessão diária dinâmica, revisões pendentes e continuidade.
- Atividades: renderizadores específicos por modalidade.
- Flashcards: fila de revisão e avaliações de domínio.
- Escrita: editor, histórico, correções e exercícios derivados.
- Conversação: prompt copiável, bloco de notas e histórico de relatórios.
- Progresso: indicadores por competência, conceitos e erros recorrentes.
- Importação/exportação: arquivos JSON e CSV para flashcards quando compatíveis.
- Configurações: idioma, metas, duração, modalidades, rede e sincronização.

## 11. Implementação sugerida

- P0: backend, PostgreSQL, WebView, seis modelos de vocabulário/gramática, tradução escrita, escrita dirigida, registro de erros, revisão espaçada, CLI e tela de conversação externa.
- P1: demais modelos de escrita e leitura, processamento de relatórios, áudio, ditado, compreensão auditiva e gravação de respostas.
- P2: demais modalidades orais, avaliação fonética quando viável, refinamento adaptativo e sincronização offline opcional.

As prioridades são propostas técnicas e não excluem nenhuma modalidade aprovada. O projeto não exige integração direta com a API de voz do ChatGPT nem avaliação automática em tempo real na primeira versão.

## 12. Critérios de aceite essenciais

- Uma atividade importada e validada pode ser executada no WebView e sua tentativa persistida.
- Uma palavra errada em texto corrigido gera ou atualiza flashcard e fica disponível para exercícios complementares.
- Um relatório de conversação colado é preservado e incluído na exportação para IA.
- A sessão diária combina modalidades e prioriza dificuldades e revisões vencidas.
- O usuário consegue exportar estatísticas e importar atividades sem editar diretamente o banco.
- A API não expõe credenciais do PostgreSQL e rejeita acesso não autorizado.

## 13. Próxima etapa

Formalizar o contrato JSON de cada modalidade, incluindo entradas, respostas aceitas, regras de avaliação, metadados de conceitos e formato de retorno das correções da IA. Esse contrato orientará o esquema físico do PostgreSQL e os renderizadores do WebView.
