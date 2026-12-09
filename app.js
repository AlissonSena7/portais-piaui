(() => {
  'use strict';

  const DATA_URL = './ies_piaui_dados.json';
  const SIGLAS_VALIDAS = new Set(['UFPI', 'UESPI', 'IFPI']);

  const state = {
    publicacoes: [],
    sigla: 'TODAS',
    origem: 'TODAS',
    busca: '',
  };

  const elements = {
    countTotal: document.getElementById('count-total'),
    countUfpi: document.getElementById('count-ufpi'),
    countUespi: document.getElementById('count-uespi'),
    countIfpi: document.getElementById('count-ifpi'),
    ultimaColetaTexto: document.getElementById('ultima-coleta-texto'),
    campoBusca: document.getElementById('campo-busca'),
    btnLimparBusca: document.getElementById('btn-limpar-busca'),
    filtroInstituicao: document.getElementById('filtro-instituicao'),
    filtroOrigem: document.getElementById('filtro-origem'),
    statusResultados: document.getElementById('status-resultados'),
    btnResetarFiltros: document.getElementById('btn-resetar-filtros'),
    estadoCarregamento: document.getElementById('estado-carregamento'),
    estadoErro: document.getElementById('estado-erro'),
    erroMensagem: document.getElementById('erro-mensagem'),
    btnTentarNovamente: document.getElementById('btn-tentar-novamente'),
    estadoVazio: document.getElementById('estado-vazio'),
    vazioMensagem: document.getElementById('vazio-mensagem'),
    btnLimparVazio: document.getElementById('btn-limpar-vazio'),
    gridPublicacoes: document.getElementById('grid-publicacoes'),
  };

  /**
   * Normaliza texto para busca insensível a maiúsculas e acentos.
   * @param {string} texto
   * @returns {string}
   */
  function normalizarTexto(texto) {
    if (typeof texto !== 'string') return '';
    return texto
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim();
  }

  /**
   * Valida se a URL usa protocolo seguro http/https.
   * @param {string} rawUrl
   * @returns {string}
   */
  function obterUrlSegura(rawUrl) {
    if (typeof rawUrl !== 'string' || !rawUrl.trim()) return '#';
    try {
      const parsed = new URL(rawUrl);
      if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
        return parsed.href;
      }
    } catch {
      return '#';
    }
    return '#';
  }

  /**
   * Formata data de publicação ou ISO datetime de forma amigável em pt-BR.
   * @param {string | null | undefined} valor
   * @param {boolean} incluirHora
   * @returns {string}
   */
  function formatarData(valor, incluirHora = false) {
    if (typeof valor !== 'string' || !valor.trim()) {
      return 'Data não informada';
    }

    const texto = valor.trim();

    // Formato dd/mm/aaaa já legível
    const brMatch = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(texto);
    if (brMatch) {
      return texto;
    }

    // Tenta interpretar ISO datetime / ISO date
    const parsed = new Date(texto);
    if (!Number.isNaN(parsed.getTime())) {
      const options = incluirHora
        ? {
            day: '2-digit',
            month: '2-digit',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
          }
        : {
            day: '2-digit',
            month: '2-digit',
            year: 'numeric',
          };
      return new Intl.DateTimeFormat('pt-BR', options).format(parsed);
    }

    return texto;
  }

  /**
   * Atualiza os contadores do cabeçalho e o timestamp da coleta mais recente.
   * @param {Array<Object>} lista
   */
  function atualizarResumo(lista) {
    const counts = { UFPI: 0, UESPI: 0, IFPI: 0 };
    let maisRecente = null;

    for (const item of lista) {
      if (SIGLAS_VALIDAS.has(item.sigla)) {
        counts[item.sigla] += 1;
      }
      if (typeof item.coletado_em === 'string') {
        const dt = new Date(item.coletado_em);
        if (!Number.isNaN(dt.getTime()) && (!maisRecente || dt > maisRecente)) {
          maisRecente = dt;
        }
      }
    }

    elements.countTotal.textContent = String(lista.length);
    elements.countUfpi.textContent = String(counts.UFPI);
    elements.countUespi.textContent = String(counts.UESPI);
    elements.countIfpi.textContent = String(counts.IFPI);

    elements.ultimaColetaTexto.textContent = maisRecente
      ? formatarData(maisRecente.toISOString(), true)
      : 'Indisponível';
  }

  /**
   * Retorna a lista filtrada combinando sigla, origem e busca textual.
   * @returns {Array<Object>}
   */
  function obterPublicacoesFiltradas() {
    const termo = normalizarTexto(state.busca);

    return state.publicacoes.filter((item) => {
      if (state.sigla !== 'TODAS' && item.sigla !== state.sigla) {
        return false;
      }

      if (state.origem !== 'TODAS' && item.origem_coleta !== state.origem) {
        return false;
      }

      if (termo) {
        const tituloNorm = normalizarTexto(item.titulo || '');
        const resumoNorm = normalizarTexto(item.resumo || '');
        const instNorm = normalizarTexto(item.instituicao || '');
        if (
          !tituloNorm.includes(termo) &&
          !resumoNorm.includes(termo) &&
          !instNorm.includes(termo)
        ) {
          return false;
        }
      }

      return true;
    });
  }

  /**
   * Cria um card de publicação de forma segura via DOM (sem innerHTML).
   * @param {Object} pub
   * @returns {HTMLElement}
   */
  function criarCardPublicacao(pub) {
    const card = document.createElement('article');
    card.className = 'pub-card';

    const sigla = SIGLAS_VALIDAS.has(pub.sigla) ? pub.sigla : 'IES';
    const siglaLower = sigla.toLowerCase();
    const origem = pub.origem_coleta === 'selenium' ? 'selenium' : 'estatica';
    const urlSegura = obterUrlSegura(pub.url);

    // Cabeçalho com badges
    const badgesRow = document.createElement('div');
    badgesRow.className = 'card-badges';

    const badgeSigla = document.createElement('span');
    badgeSigla.className = `badge badge-${siglaLower}`;
    badgeSigla.textContent = sigla;

    const badgeOrigem = document.createElement('span');
    badgeOrigem.className = `badge badge-origin badge-${origem}`;
    badgeOrigem.textContent = origem === 'selenium' ? 'Coleta: Selenium' : 'Coleta: Estática';

    badgesRow.append(badgeSigla, badgeOrigem);

    // Nome da instituição
    const instituicaoEl = document.createElement('p');
    instituicaoEl.className = 'card-institution';
    instituicaoEl.textContent = pub.instituicao || sigla;

    // Título com link
    const tituloEl = document.createElement('h2');
    tituloEl.className = 'card-title';

    const tituloLink = document.createElement('a');
    tituloLink.href = urlSegura;
    tituloLink.target = '_blank';
    tituloLink.rel = 'noopener noreferrer';
    tituloLink.textContent = pub.titulo || 'Publicação sem título';
    tituloEl.appendChild(tituloLink);

    // Resumo
    const resumoEl = document.createElement('p');
    const temResumo = typeof pub.resumo === 'string' && pub.resumo.trim().length > 0;
    resumoEl.className = temResumo ? 'card-summary' : 'card-summary is-empty';
    resumoEl.textContent = temResumo
      ? pub.resumo.trim()
      : 'Resumo não disponível no portal de origem.';

    // Rodapé do card
    const footerEl = document.createElement('div');
    footerEl.className = 'card-footer';

    const dataEl = document.createElement('span');
    dataEl.className = 'card-date';
    dataEl.textContent = pub.data_publicacao
      ? `Publicado em: ${formatarData(pub.data_publicacao)}`
      : `Coletado em: ${formatarData(pub.coletado_em)}`;

    const lerMaisLink = document.createElement('a');
    lerMaisLink.className = 'card-link';
    lerMaisLink.href = urlSegura;
    lerMaisLink.target = '_blank';
    lerMaisLink.rel = 'noopener noreferrer';
    lerMaisLink.textContent = 'Acessar publicação';
    lerMaisLink.setAttribute('aria-label', `Acessar publicação: ${pub.titulo || sigla}`);

    footerEl.append(dataEl, lerMaisLink);

    card.append(badgesRow, instituicaoEl, tituloEl, resumoEl, footerEl);
    return card;
  }

  /**
   * Atualiza visibilidade dos estados e renderiza os cards filtrados.
   */
  function renderizar() {
    const filtradas = obterPublicacoesFiltradas();
    const total = state.publicacoes.length;
    const temFiltroAtivo =
      state.sigla !== 'TODAS' || state.origem !== 'TODAS' || state.busca.trim() !== '';

    elements.btnResetarFiltros.hidden = !temFiltroAtivo;

    if (total === 0) {
      elements.statusResultados.textContent = 'Nenhuma publicação carregada.';
      elements.gridPublicacoes.hidden = true;
      elements.estadoVazio.hidden = false;
      elements.vazioMensagem.textContent =
        'O arquivo ies_piaui_dados.json não possui publicações registradas no momento.';
      return;
    }

    elements.statusResultados.textContent =
      filtradas.length === 1
        ? `Exibindo 1 de ${total} publicações`
        : `Exibindo ${filtradas.length} de ${total} publicações`;

    elements.gridPublicacoes.replaceChildren();

    if (filtradas.length === 0) {
      elements.gridPublicacoes.hidden = true;
      elements.estadoVazio.hidden = false;
      elements.vazioMensagem.textContent =
        'Não encontramos publicações que correspondam aos filtros selecionados.';
      return;
    }

    elements.estadoVazio.hidden = true;
    elements.gridPublicacoes.hidden = false;

    const fragment = document.createDocumentFragment();
    for (const pub of filtradas) {
      fragment.appendChild(criarCardPublicacao(pub));
    }
    elements.gridPublicacoes.appendChild(fragment);
  }

  function atualizarBotoesAtivos(container, attrName, valorAtivo) {
    const botoes = container.querySelectorAll('button');
    for (const btn of botoes) {
      const ativo = btn.dataset[attrName] === valorAtivo;
      btn.classList.toggle('active', ativo);
      btn.setAttribute('aria-pressed', String(ativo));
    }
  }

  function resetarFiltros() {
    state.sigla = 'TODAS';
    state.origem = 'TODAS';
    state.busca = '';
    elements.campoBusca.value = '';
    elements.btnLimparBusca.hidden = true;

    atualizarBotoesAtivos(elements.filtroInstituicao, 'sigla', 'TODAS');
    atualizarBotoesAtivos(elements.filtroOrigem, 'origem', 'TODAS');
    renderizar();
  }

  async function carregarDados() {
    elements.estadoCarregamento.hidden = false;
    elements.estadoErro.hidden = true;
    elements.estadoVazio.hidden = true;
    elements.gridPublicacoes.hidden = true;
    elements.statusResultados.textContent = 'Carregando publicações...';

    try {
      const response = await fetch(DATA_URL, { cache: 'no-store' });
      if (!response.ok) {
        throw new Error(`Erro HTTP ${response.status} ao buscar ${DATA_URL}.`);
      }

      const data = await response.json();
      if (!Array.isArray(data)) {
        throw new Error('O formato de ies_piaui_dados.json é inválido (esperada uma lista).');
      }

      state.publicacoes = data;
      elements.estadoCarregamento.hidden = true;
      atualizarResumo(state.publicacoes);
      renderizar();
    } catch (erro) {
      elements.estadoCarregamento.hidden = true;
      elements.estadoErro.hidden = false;
      elements.statusResultados.textContent = 'Erro ao carregar publicações.';

      const viaFile = window.location.protocol === 'file:';
      elements.erroMensagem.textContent = viaFile
        ? 'O navegador bloqueou a leitura de ./ies_piaui_dados.json porque a página foi aberta via file://.'
        : `Falha ao carregar ./ies_piaui_dados.json (${erro.message}). Verifique se o coletor já foi executado e gerou o arquivo.`;
    }
  }

  function registrarEventos() {
    elements.campoBusca.addEventListener('input', (event) => {
      const valor = event.target.value;
      state.busca = valor;
      elements.btnLimparBusca.hidden = valor.length === 0;
      renderizar();
    });

    elements.btnLimparBusca.addEventListener('click', () => {
      state.busca = '';
      elements.campoBusca.value = '';
      elements.btnLimparBusca.hidden = true;
      elements.campoBusca.focus();
      renderizar();
    });

    elements.filtroInstituicao.addEventListener('click', (event) => {
      const btn = event.target.closest('button[data-sigla]');
      if (!btn) return;
      state.sigla = btn.dataset.sigla;
      atualizarBotoesAtivos(elements.filtroInstituicao, 'sigla', state.sigla);
      renderizar();
    });

    elements.filtroOrigem.addEventListener('click', (event) => {
      const btn = event.target.closest('button[data-origem]');
      if (!btn) return;
      state.origem = btn.dataset.origem;
      atualizarBotoesAtivos(elements.filtroOrigem, 'origem', state.origem);
      renderizar();
    });

    elements.btnResetarFiltros.addEventListener('click', resetarFiltros);
    elements.btnLimparVazio.addEventListener('click', resetarFiltros);
    elements.btnTentarNovamente.addEventListener('click', carregarDados);
  }

  registrarEventos();
  carregarDados();
})();
