# Monitor Acadêmico — Portais IES do Piauí

Sistema de coleta, validação, exportação e visualização de notícias e publicações dos portais oficiais das principais Instituições de Ensino Superior (IES) públicas do Piauí:

- **UFPI** — Universidade Federal do Piauí (`https://ufpi.br/`)
- **UESPI** — Universidade Estadual do Piauí (`https://uespi.br/`)
- **IFPI** — Instituto Federal do Piauí (`https://www.ifpi.edu.br/noticias`)

O projeto combina um coletor ético em Python (com governança via `robots.txt`, coleta estática primária, fallback dinâmico com Selenium e validação de dados com Pydantic v2) e uma interface web responsiva em HTML/CSS/JS para explorar as publicações coletadas.

---

## 1. Estrutura de Pastas

```text
Portais_piaui/
├── coletor_ies_piaui.py          # Script principal de coleta, validação e exportação
├── requirements.txt              # Dependências Python do projeto
├── index.html                    # Estrutura semântica da interface web
├── style.css                     # Estilos e identidade visual por instituição
├── app.js                        # Carregamento do JSON, filtros e renderização segura
├── ies_piaui_dados.json          # Dados exportados em JSON (UTF-8) após execução
├── ies_piaui_dados.csv           # Dados exportados em CSV (UTF-8) após execução
├── logs/
│   └── coletor_ies_piaui.log     # Histórico de execução, governança e alertas
└── tests/
    ├── __init__.py
    └── test_coletor_ies_piaui.py # Testes automatizados com pytest
```

---

## 2. Pré-requisitos e Configuração do Ambiente (Windows PowerShell)

### Pré-requisitos

- **Python 3.10+** instalado e disponível no PATH (`python --version`)
- **Google Chrome** instalado (necessário apenas caso o fallback dinâmico via Selenium seja acionado)
- **Git** (opcional, para versionamento)

### Passo a passo no Windows PowerShell

1. **Abra o PowerShell** e navegue até a pasta do projeto:

   ```powershell
   cd "c:\Users\usuario\OneDrive\Desktop\TÓPICOS_ESPECIAIS_EM_PROGRAMAÇÃO\Portais_piaui"
   ```

2. **Crie o ambiente virtual `.venv`** (caso ainda não exista):

   ```powershell
   python -m venv .venv
   ```

3. **Ative o ambiente virtual `.venv`**:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   > **Nota:** Se o PowerShell bloquear a execução de scripts por política de segurança, execute antes:
   > ```powershell
   > Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
   > ```
   > E tente ativar novamente com `.\.venv\Scripts\Activate.ps1`.

4. **Atualize o `pip` e instale todas as dependências**:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

   As bibliotecas instaladas a partir de `requirements.txt` são:
   - `httpx`
   - `beautifulsoup4`
   - `pydantic`
   - `selenium`
   - `pytest`

---

## 3. Como Executar

Com o ambiente `.venv` ativado na raiz do projeto:

### 3.1. Executar o coletor

```powershell
python coletor_ies_piaui.py
```

Ao finalizar, o script gera/atualiza os arquivos `ies_piaui_dados.json` e `ies_piaui_dados.csv` na raiz do projeto e grava os registros de execução em `logs/coletor_ies_piaui.log`.

### 3.2. Rodar os testes automatizados

```powershell
pytest -v
```

### 3.3. Abrir a interface web

Por questões de segurança (política CORS para `fetch`), os navegadores bloqueiam a leitura de arquivos locais via protocolo `file://`. Para visualizar a interface corretamente, suba um servidor HTTP local na raiz do projeto:

```powershell
python -m http.server 8000
```

Depois, abra o navegador e acesse:

```text
http://localhost:8000
```

---

## 4. Resumo Técnico: O que foi feito e Como foi feito

### Governança e Ética na Coleta
- **Verificação de `robots.txt`:** Antes de coletar cada portal, o coletor consulta `<dominio>/robots.txt` com `httpx` (timeout explícito de `10.0s`) e analisa as regras com `urllib.robotparser.RobotFileParser.parse(...)` para o `User-Agent` `ColetorAcademicoIESPiaui/1.0 (Educacional; Python/httpx)`, registrando o resultado no console e em `logs/coletor_ies_piaui.log`.
- **Rate Limiting:** Entre requisições de portais distintos é aplicado um intervalo ético (`time.sleep(1.5)`) para evitar sobrecarga nos servidores das instituições.
- **Isolamento de falhas:** Cada portal é processado dentro de blocos `try/except`, garantindo que falhas pontuais (ex.: erro HTTP 500 ou timeout) em uma instituição não interrompam a coleta das demais.

### Coleta Estática Primária (`httpx` + `BeautifulSoup4`)
- Utiliza `httpx.Client` (`timeout=15.0`, `follow_redirects=True`) para buscar o HTML e `BeautifulSoup4` para extrair título, URL absoluta (via `urllib.parse.urljoin`), resumo opcional e data de publicação opcional, com deduplicação de URLs por portal:
  - **UFPI (Joomla):** Extração baseada em blocos `h2.newsflash-title a` e elemento `<p>` irmão para o resumo. Conta ainda com tratamento específico de cadeia SSL: tenta TLS padrão primeiro e, caso ocorra erro de verificação de certificado (`CERTIFICATE_VERIFY_FAILED`), registra `WARNING` em log e realiza fallback para `verify=False` apenas nessa requisição.
  - **UESPI (WordPress/Elementor):** Extração baseada em `article.eael-grid-post` com `.eael-entry-title a`, `.eael-grid-post-excerpt` (ou `<p>`) e `.eael-posted-on`.
  - **IFPI (Plone/Gov.br):** Extração baseada em `.tileItem` com `h2.tileHeadline a`, `.description` e `.documentByLine` (com extração de data `dd/mm/aaaa` via expressão regular).

### Fallback Dinâmico (`Selenium WebDriver`)
- Caso a coleta estática retorne 0 registros para algum portal, uma função dedicada aciona o `webdriver.Chrome` em modo headless (`--headless=new`, `--disable-gpu`, `--no-sandbox`, `--window-size=1920,1080` e `--user-agent=...`).
- Utiliza exclusivamente esperas explícitas (`WebDriverWait` + `expected_conditions`) e garante o encerramento seguro do navegador com `try: ... finally: driver.quit()`.

### Validação de Esquema (`Pydantic v2`)
- Todos os itens coletados são validados pelo modelo `PublicacaoIES(BaseModel)` com os campos:
  - `instituicao` (`str`)
  - `sigla` (`Literal["UFPI", "UESPI", "IFPI"]`)
  - `titulo` (`str`)
  - `url` (`HttpUrl`)
  - `resumo` (`Optional[str]`)
  - `data_publicacao` (`Optional[str]`)
  - `origem_coleta` (`Literal["estatica", "selenium"]`)
  - `coletado_em` (`datetime` em UTC)
- Validadores normalizam espaços em branco, rejeitam títulos vazios e convertem strings vazias em `None`.

### Persistência e Exportação
- **`ies_piaui_dados.json`:** Lista de objetos JSON codificada em UTF-8 (`indent=2`, `ensure_ascii=False`).
- **`ies_piaui_dados.csv`:** Arquivo tabular codificado em UTF-8 com cabeçalho e delimitador padrão `,`.

### Frontend Web (`index.html`, `style.css`, `app.js`)
- Interface responsiva em Português do Brasil que consome `./ies_piaui_dados.json` via `fetch`.
- Exibe contadores totais e por instituição (UFPI, UESPI, IFPI), badges com identidade visual distinta por IES, busca por palavra-chave (título/resumo), filtros combinados por instituição e origem da coleta (`estatica` / `selenium`), formatação amigável de datas, tratamento de estado vazio/erro (incluindo instrução para uso do servidor HTTP local) e renderização segura no DOM via `textContent` para prevenir XSS.

---

## 5. Plano Sugerido de Commits Convencionais (Git)

Caso queira versionar este projeto seguindo o padrão [Conventional Commits](https://www.conventionalcommits.org/pt-br/), você pode organizar os commits na seguinte ordem:

```bash
# 1. Configuração inicial do ambiente, gitignore e dependências
git add .gitignore requirements.txt
git commit -m "chore(env): configura gitignore e dependencias do projeto"

# 2. Implementação do coletor ético, validação Pydantic e exportação JSON/CSV
git add coletor_ies_piaui.py
git commit -m "feat(scraper): implementa coleta das IES do Piaui com robots.txt, httpx, selenium e pydantic"

# 3. Suíte de testes automatizados do coletor
git add tests/
git commit -m "test(scraper): adiciona testes unitarios e de validacao para o coletor IES"

# 4. Interface web para visualização e filtragem das publicações
git add index.html style.css app.js
git commit -m "feat(frontend): cria monitor academico web com filtros por IES, origem e busca textual"

# 5. Documentação completa do projeto
git add README.md
git commit -m "docs(readme): adiciona documentacao completa de instalacao, uso, arquitetura e commits"
```
