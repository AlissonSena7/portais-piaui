"""Coletor de publicações acadêmicas nos portais das IES do Piauí (UFPI, UESPI, IFPI)."""

from __future__ import annotations

import csv
import json
import logging
import re
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal, Optional
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup, Tag
from pydantic import BaseModel, Field, HttpUrl, field_validator
from selenium import webdriver
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

USER_AGENT = "ColetorAcademicoIESPiaui/1.0 (Educacional; Python/httpx)"
ROBOTS_TIMEOUT = 10.0
HTTP_TIMEOUT = 15.0
RATE_LIMIT_SECONDS = 1.5
SELENIUM_TIMEOUT = 15

LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "coletor_ies_piaui.log"
JSON_OUTPUT = Path("ies_piaui_dados.json")
CSV_OUTPUT = Path("ies_piaui_dados.csv")

SiglaIES = Literal["UFPI", "UESPI", "IFPI"]
OrigemColeta = Literal["estatica", "selenium"]


def configurar_logger(log_path: Path = LOG_FILE) -> logging.Logger:
    """Configura logger com saída em console e arquivo UTF-8."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("coletor_ies_piaui")
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)

        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)

        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)

    return logger


def _normalizar_espacos(texto: str) -> str:
    """Normaliza múltiplos espaços e quebras de linha em um único espaço."""
    return re.sub(r"\s+", " ", texto).strip()


class PublicacaoIES(BaseModel):
    """Modelo Pydantic v2 representando uma publicação coletada de uma IES."""

    instituicao: str
    sigla: SiglaIES
    titulo: str
    url: HttpUrl
    resumo: Optional[str] = None
    data_publicacao: Optional[str] = None
    origem_coleta: OrigemColeta = "estatica"
    coletado_em: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("instituicao", "titulo", mode="before")
    @classmethod
    def validar_texto_obrigatorio(cls, valor: object, info: object) -> str:
        """Normaliza espaços e rejeita strings vazias em campos obrigatórios."""
        if not isinstance(valor, str):
            raise ValueError(f"Campo '{getattr(info, 'field_name', 'texto')}' deve ser string.")
        limpo = _normalizar_espacos(valor)
        if not limpo:
            raise ValueError(f"Campo '{getattr(info, 'field_name', 'texto')}' não pode ser vazio.")
        return limpo

    @field_validator("resumo", "data_publicacao", mode="before")
    @classmethod
    def validar_texto_opcional(cls, valor: object) -> Optional[str]:
        """Normaliza espaços e converte strings vazias em None."""
        if valor is None:
            return None
        if not isinstance(valor, str):
            valor = str(valor)
        limpo = _normalizar_espacos(valor)
        return limpo if limpo else None


@dataclass(frozen=True)
class PortalConfig:
    """Configuração de coleta para um portal de IES."""

    instituicao: str
    sigla: SiglaIES
    url: str
    seletor_espera_selenium: str
    parser: Callable[[str, str], list[dict[str, Optional[str]]]]


def _eh_erro_ssl(exc: BaseException) -> bool:
    """Verifica se a exceção ou sua causa envolve falha de verificação SSL."""
    atual: Optional[BaseException] = exc
    while atual is not None:
        if isinstance(atual, ssl.SSLCertVerificationError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(atual) or "SSL" in str(atual).upper():
            return True
        atual = atual.__cause__ or atual.__context__
    return False


def _requisitar_com_fallback_ssl(
    url: str,
    timeout: float,
    logger: logging.Logger,
    client: Optional[httpx.Client] = None,
) -> httpx.Response:
    """Executa GET com TLS padrão e faz fallback para verify=False apenas em erro SSL."""
    headers = {"User-Agent": USER_AGENT}
    try:
        if client is not None:
            response = client.get(url, headers=headers, timeout=timeout, follow_redirects=True)
        else:
            with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as temp_client:
                response = temp_client.get(url)
        response.raise_for_status()
        return response
    except (httpx.ConnectError, ssl.SSLCertVerificationError) as exc:
        if not _eh_erro_ssl(exc):
            raise
        logger.warning(
            "Falha de verificação SSL ao acessar %s (%s). Aplicando fallback seguro com verify=False apenas nesta requisição.",
            url,
            exc,
        )
        with httpx.Client(
            headers=headers,
            timeout=timeout,
            follow_redirects=True,
            verify=False,
        ) as insecure_client:
            response = insecure_client.get(url)
            response.raise_for_status()
            return response


def verificar_robots_txt(
    url_alvo: str,
    logger: logging.Logger,
    user_agent: str = USER_AGENT,
) -> bool:
    """Consulta <domínio>/robots.txt com httpx e avalia permissão via RobotFileParser."""
    parsed = urlparse(url_alvo)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)

    try:
        resp = _requisitar_com_fallback_ssl(robots_url, timeout=ROBOTS_TIMEOUT, logger=logger)
        rp.parse(resp.text.splitlines())
        permitido = rp.can_fetch(user_agent, url_alvo)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            logger.info("robots.txt não encontrado (404) em %s; coleta permitida por padrão.", robots_url)
            permitido = True
        else:
            logger.warning(
                "Erro HTTP %s ao consultar %s; assumindo permissão padrão para continuar.",
                exc.response.status_code,
                robots_url,
            )
            permitido = True
    except Exception as exc:
        logger.warning("Não foi possível ler %s (%s); assumindo permissão padrão.", robots_url, exc)
        permitido = True

    status_texto = "PERMITIDA" if permitido else "BLOQUEADA"
    logger.info("robots.txt (%s): URL %s está %s para %s.", robots_url, url_alvo, status_texto, user_agent)
    return permitido


def _extrair_texto(elemento: Optional[Tag]) -> Optional[str]:
    """Extrai texto normalizado de um elemento BeautifulSoup, se existir."""
    if elemento is None:
        return None
    texto = _normalizar_espacos(elemento.get_text(" ", strip=True))
    return texto if texto else None


def parse_ufpi(html: str, base_url: str) -> list[dict[str, Optional[str]]]:
    """Extrai notícias do portal da UFPI (Joomla: h2.newsflash-title a + <p> irmão)."""
    soup = BeautifulSoup(html, "html.parser")
    registros: list[dict[str, Optional[str]]] = []

    for link in soup.select("h2.newsflash-title a"):
        href = (link.get("href") or "").strip()
        titulo = _extrair_texto(link)
        if not href or not titulo:
            continue

        heading = link.parent
        resumo_tag = heading.find_next_sibling("p") if heading else None
        registros.append(
            {
                "titulo": titulo,
                "url": urljoin(base_url, href),
                "resumo": _extrair_texto(resumo_tag),
                "data_publicacao": None,
            }
        )
    return registros


def parse_uespi(html: str, base_url: str) -> list[dict[str, Optional[str]]]:
    """Extrai notícias do portal da UESPI (WordPress/Elementor: article.eael-grid-post)."""
    soup = BeautifulSoup(html, "html.parser")
    registros: list[dict[str, Optional[str]]] = []

    for artigo in soup.select("article.eael-grid-post"):
        link = artigo.select_one(".eael-entry-title a")
        if link is None:
            continue
        href = (link.get("href") or "").strip()
        titulo = _extrair_texto(link)
        if not href or not titulo:
            continue

        resumo_tag = artigo.select_one(".eael-grid-post-excerpt") or artigo.select_one("p")
        data_tag = artigo.select_one(".eael-posted-on")

        registros.append(
            {
                "titulo": titulo,
                "url": urljoin(base_url, href),
                "resumo": _extrair_texto(resumo_tag),
                "data_publicacao": _extrair_texto(data_tag),
            }
        )
    return registros


def parse_ifpi(html: str, base_url: str) -> list[dict[str, Optional[str]]]:
    """Extrai notícias do portal do IFPI (Plone/Gov.br: .tileItem)."""
    soup = BeautifulSoup(html, "html.parser")
    registros: list[dict[str, Optional[str]]] = []

    for item in soup.select(".tileItem"):
        link = item.select_one("h2.tileHeadline a")
        if link is None:
            continue
        href = (link.get("href") or "").strip()
        titulo = _extrair_texto(link)
        if not href or not titulo:
            continue

        resumo_tag = item.select_one(".description")
        byline_text = _extrair_texto(item.select_one(".documentByLine"))
        data_pub: Optional[str] = None
        if byline_text:
            match = re.search(r"(\d{2}/\d{2}/\d{4})", byline_text)
            if match:
                data_pub = match.group(1)

        registros.append(
            {
                "titulo": titulo,
                "url": urljoin(base_url, href),
                "resumo": _extrair_texto(resumo_tag),
                "data_publicacao": data_pub,
            }
        )
    return registros


PORTAIS: list[PortalConfig] = [
    PortalConfig(
        instituicao="Universidade Federal do Piauí",
        sigla="UFPI",
        url="https://ufpi.br/",
        seletor_espera_selenium="h2.newsflash-title a",
        parser=parse_ufpi,
    ),
    PortalConfig(
        instituicao="Universidade Estadual do Piauí",
        sigla="UESPI",
        url="https://uespi.br/",
        seletor_espera_selenium="article.eael-grid-post",
        parser=parse_uespi,
    ),
    PortalConfig(
        instituicao="Instituto Federal do Piauí",
        sigla="IFPI",
        url="https://www.ifpi.edu.br/noticias",
        seletor_espera_selenium=".tileItem",
        parser=parse_ifpi,
    ),
]


def coletar_estatico(
    portal: PortalConfig,
    client: httpx.Client,
    logger: logging.Logger,
) -> list[dict[str, Optional[str]]]:
    """Realiza coleta estática primária via httpx + BeautifulSoup4."""
    response = _requisitar_com_fallback_ssl(
        url=portal.url,
        timeout=HTTP_TIMEOUT,
        logger=logger,
        client=client,
    )
    return portal.parser(response.text, str(response.url))


def coletar_com_selenium(
    portal: PortalConfig,
    logger: logging.Logger,
) -> list[dict[str, Optional[str]]]:
    """Fallback dinâmico com Selenium Chrome headless e espera explícita."""
    options = ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1920,1080")
    options.add_argument(f"--user-agent={USER_AGENT}")

    driver = webdriver.Chrome(options=options)
    try:
        logger.info("[%s] Acionando fallback Selenium para %s", portal.sigla, portal.url)
        driver.get(portal.url)
        WebDriverWait(driver, SELENIUM_TIMEOUT).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, portal.seletor_espera_selenium))
        )
        return portal.parser(driver.page_source, driver.current_url or portal.url)
    finally:
        driver.quit()


def validar_e_deduplicar(
    portal: PortalConfig,
    brutos: list[dict[str, Optional[str]]],
    origem: OrigemColeta,
    logger: logging.Logger,
) -> list[PublicacaoIES]:
    """Deduplica URLs por portal e valida cada registro com Pydantic v2."""
    validados: list[PublicacaoIES] = []
    urls_vistas: set[str] = set()

    for item in brutos:
        url_str = (item.get("url") or "").strip()
        if not url_str or url_str in urls_vistas:
            continue

        try:
            pub = PublicacaoIES(
                instituicao=portal.instituicao,
                sigla=portal.sigla,
                titulo=item.get("titulo") or "",
                url=url_str,
                resumo=item.get("resumo"),
                data_publicacao=item.get("data_publicacao"),
                origem_coleta=origem,
            )
            urls_vistas.add(str(pub.url))
            validados.append(pub)
        except Exception as exc:
            logger.warning("[%s] Registro descartado na validação Pydantic: %s", portal.sigla, exc)

    return validados


def exportar_json(publicacoes: list[PublicacaoIES], caminho: Path = JSON_OUTPUT) -> None:
    """Exporta publicações validadas para JSON UTF-8."""
    dados = [pub.model_dump(mode="json") for pub in publicacoes]
    caminho.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")


def exportar_csv(publicacoes: list[PublicacaoIES], caminho: Path = CSV_OUTPUT) -> None:
    """Exporta publicações validadas para CSV UTF-8 com cabeçalho e delimitador vírgula."""
    campos = [
        "instituicao",
        "sigla",
        "titulo",
        "url",
        "resumo",
        "data_publicacao",
        "origem_coleta",
        "coletado_em",
    ]
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        writer = csv.DictWriter(arquivo, fieldnames=campos, delimiter=",")
        writer.writeheader()
        for pub in publicacoes:
            writer.writerow(pub.model_dump(mode="json"))


def executar_coleta(
    portais: Optional[list[PortalConfig]] = None,
    json_path: Path = JSON_OUTPUT,
    csv_path: Path = CSV_OUTPUT,
) -> list[PublicacaoIES]:
    """Orquestra governança, coleta estática, fallback Selenium, validação e exportação."""
    logger = configurar_logger()
    alvos = portais or PORTAIS
    todas_publicacoes: list[PublicacaoIES] = []

    with httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=HTTP_TIMEOUT,
        follow_redirects=True,
    ) as client:
        for indice, portal in enumerate(alvos):
            if indice > 0:
                logger.info("Aguardando %.1fs (rate limiting ético) antes do próximo portal...", RATE_LIMIT_SECONDS)
                time.sleep(RATE_LIMIT_SECONDS)

            try:
                if not verificar_robots_txt(portal.url, logger=logger):
                    logger.warning("[%s] Coleta ignorada por restrição do robots.txt.", portal.sigla)
                    continue

                origem: OrigemColeta = "estatica"
                brutos = coletar_estatico(portal, client=client, logger=logger)
                logger.info("[%s] Coleta estática retornou %d registros brutos.", portal.sigla, len(brutos))

                if not brutos:
                    origem = "selenium"
                    brutos = coletar_com_selenium(portal, logger=logger)
                    logger.info("[%s] Fallback Selenium retornou %d registros brutos.", portal.sigla, len(brutos))

                validados = validar_e_deduplicar(portal, brutos, origem=origem, logger=logger)
                logger.info("[%s] %d publicações válidas e únicas mantidas.", portal.sigla, len(validados))
                todas_publicacoes.extend(validados)
            except Exception as exc:
                logger.error("[%s] Falha isolada durante coleta de %s: %s", portal.sigla, portal.url, exc)

    exportar_json(todas_publicacoes, json_path)
    exportar_csv(todas_publicacoes, csv_path)
    logger.info(
        "Coleta concluída: %d publicações exportadas para %s e %s.",
        len(todas_publicacoes),
        json_path,
        csv_path,
    )
    return todas_publicacoes


if __name__ == "__main__":
    executar_coleta()
