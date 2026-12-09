"""Testes unitários e de integração mockados para coletor_ies_piaui.py (CT-01 a CT-05)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

import coletor_ies_piaui as coletor
from coletor_ies_piaui import (
    PORTAIS,
    PublicacaoIES,
    coletar_com_selenium,
    executar_coleta,
    exportar_csv,
    exportar_json,
    parse_ifpi,
    parse_uespi,
    parse_ufpi,
    verificar_robots_txt,
)

HTML_UFPI_REALISTA = """
<html>
  <body>
    <div class="newsflash">
      <h2 class="newsflash-title">
        <a href="/ultimas-noticias/123-edital-pesquisa-piaui">
          UFPI lança edital de   pesquisa no Piauí
        </a>
      </h2>
      <p>Inscrições abertas para bolsas de iniciação científica em Teresina.</p>
    </div>
  </body>
</html>
"""

HTML_UESPI_REALISTA = """
<html>
  <body>
    <article class="eael-grid-post">
      <h2 class="eael-entry-title">
        <a href="noticias/processo-seletivo-uespi-2026">
          UESPI divulga resultado do processo seletivo
        </a>
      </h2>
      <div class="eael-grid-post-excerpt">
        Confira a lista de convocados para matrícula institucional.
      </div>
      <span class="eael-posted-on">10/12/2026</span>
    </article>
  </body>
</html>
"""

HTML_IFPI_REALISTA = """
<html>
  <body>
    <div class="tileItem">
      <h2 class="tileHeadline">
        <a href="/noticias/ifpi-abre-vagas-extensao">
          IFPI abre vagas em cursos de extensão
        </a>
      </h2>
      <p class="description">Oportunidades gratuitas com certificação em todo o estado.</p>
      <span class="documentByLine">Publicado por Comunicação em 09/12/2026 14h30</span>
    </div>
  </body>
</html>
"""


def _mock_response(
    url: str,
    text: str = "",
    status_code: int = 200,
) -> httpx.Response:
    """Cria uma httpx.Response sintética associada a uma Request válida."""
    request = httpx.Request("GET", url)
    return httpx.Response(status_code=status_code, text=text, request=request)


def test_ct01_coleta_multi_portal_titulo_url_absoluta_e_modelo(tmp_path: Path) -> None:
    """CT-01: Coleta Multi-Portal (UFPI, UESPI, IFPI) com HTML realista, urljoin e PublicacaoIES."""
    # Validação direta dos parsers e urljoin
    ufpi_raw = parse_ufpi(HTML_UFPI_REALISTA, "https://ufpi.br/")
    uespi_raw = parse_uespi(HTML_UESPI_REALISTA, "https://uespi.br/")
    ifpi_raw = parse_ifpi(HTML_IFPI_REALISTA, "https://www.ifpi.edu.br/noticias")

    assert len(ufpi_raw) == 1
    assert ufpi_raw[0]["titulo"] == "UFPI lança edital de pesquisa no Piauí"
    assert ufpi_raw[0]["url"] == "https://ufpi.br/ultimas-noticias/123-edital-pesquisa-piaui"
    assert ufpi_raw[0]["resumo"] == "Inscrições abertas para bolsas de iniciação científica em Teresina."

    assert len(uespi_raw) == 1
    assert uespi_raw[0]["titulo"] == "UESPI divulga resultado do processo seletivo"
    assert uespi_raw[0]["url"] == "https://uespi.br/noticias/processo-seletivo-uespi-2026"
    assert uespi_raw[0]["data_publicacao"] == "10/12/2026"

    assert len(ifpi_raw) == 1
    assert ifpi_raw[0]["titulo"] == "IFPI abre vagas em cursos de extensão"
    assert ifpi_raw[0]["url"] == "https://www.ifpi.edu.br/noticias/ifpi-abre-vagas-extensao"
    assert ifpi_raw[0]["data_publicacao"] == "09/12/2026"

    # Validação integrada via executar_coleta com mocks de rede e sleep
    respostas_por_url = {
        "https://ufpi.br/": _mock_response("https://ufpi.br/", HTML_UFPI_REALISTA),
        "https://uespi.br/": _mock_response("https://uespi.br/", HTML_UESPI_REALISTA),
        "https://www.ifpi.edu.br/noticias": _mock_response(
            "https://www.ifpi.edu.br/noticias", HTML_IFPI_REALISTA
        ),
    }

    def fake_requisitar(url: str, timeout: float, logger: object, client: object = None) -> httpx.Response:
        if url.endswith("/robots.txt"):
            return _mock_response(url, "User-agent: *\nAllow: /\n")
        return respostas_por_url[url]

    json_out = tmp_path / "ies.json"
    csv_out = tmp_path / "ies.csv"

    with (
        patch.object(coletor, "_requisitar_com_fallback_ssl", side_effect=fake_requisitar),
        patch.object(coletor.time, "sleep"),
    ):
        publicacoes = executar_coleta(portais=PORTAIS, json_path=json_out, csv_path=csv_out)

    assert len(publicacoes) == 3
    assert all(isinstance(pub, PublicacaoIES) for pub in publicacoes)
    assert [pub.sigla for pub in publicacoes] == ["UFPI", "UESPI", "IFPI"]
    assert all(str(pub.url).startswith("https://") for pub in publicacoes)
    assert all(pub.origem_coleta == "estatica" for pub in publicacoes)


def test_ct02_validacao_robots_txt_disallow_bloqueia_raspagem(tmp_path: Path) -> None:
    """CT-02: robots.txt com 'Disallow: /' bloqueia a raspagem da rota."""
    logger = coletor.configurar_logger(tmp_path / "test_robots.log")

    with patch.object(
        coletor,
        "_requisitar_com_fallback_ssl",
        return_value=_mock_response("https://ufpi.br/robots.txt", "User-agent: *\nDisallow: /\n"),
    ):
        permitido = verificar_robots_txt("https://ufpi.br/", logger=logger)

    assert permitido is False

    # Garante que executar_coleta não raspa o portal bloqueado
    json_out = tmp_path / "bloqueado.json"
    csv_out = tmp_path / "bloqueado.csv"

    with (
        patch.object(
            coletor,
            "_requisitar_com_fallback_ssl",
            return_value=_mock_response("https://ufpi.br/robots.txt", "User-agent: *\nDisallow: /\n"),
        ),
        patch.object(coletor, "coletar_estatico") as mock_estatico,
        patch.object(coletor, "coletar_com_selenium") as mock_selenium,
    ):
        resultado = executar_coleta(portais=[PORTAIS[0]], json_path=json_out, csv_path=csv_out)

    assert resultado == []
    mock_estatico.assert_not_called()
    mock_selenium.assert_not_called()


def test_ct03_resiliencia_a_falha_http_500_e_timeout_nao_interrompe_demais(tmp_path: Path) -> None:
    """CT-03: HTTP 500 ou httpx.TimeoutException em um portal não interrompe os demais."""
    def fake_requisitar(url: str, timeout: float, logger: object, client: object = None) -> httpx.Response:
        if url.endswith("/robots.txt"):
            return _mock_response(url, "User-agent: *\nAllow: /\n")
        if "ufpi.br" in url:
            raise httpx.TimeoutException("Tempo limite excedido na UFPI")
        if "uespi.br" in url:
            resp_500 = _mock_response(url, "Internal Server Error", status_code=500)
            resp_500.raise_for_status()
        if "ifpi.edu.br" in url:
            return _mock_response(url, HTML_IFPI_REALISTA)
        raise AssertionError(f"URL inesperada: {url}")

    json_out = tmp_path / "resiliencia.json"
    csv_out = tmp_path / "resiliencia.csv"

    with (
        patch.object(coletor, "_requisitar_com_fallback_ssl", side_effect=fake_requisitar),
        patch.object(coletor.time, "sleep"),
    ):
        publicacoes = executar_coleta(portais=PORTAIS, json_path=json_out, csv_path=csv_out)

    assert len(publicacoes) == 1
    assert publicacoes[0].sigla == "IFPI"
    assert publicacoes[0].titulo == "IFPI abre vagas em cursos de extensão"
    assert json_out.exists()
    assert csv_out.exists()


def test_ct04_fallback_selenium_quando_estatica_vazia_e_quit_no_finally(tmp_path: Path) -> None:
    """CT-04: Fallback Selenium acionado quando estática retorna vazio; WebDriverWait e driver.quit() no finally."""
    logger = coletor.configurar_logger(tmp_path / "test_selenium.log")
    portal_ufpi = PORTAIS[0]

    # 4a) Sucesso do coletar_com_selenium: WebDriverWait.until e driver.quit() chamados
    mock_driver = MagicMock()
    mock_driver.page_source = HTML_UFPI_REALISTA
    mock_driver.current_url = "https://ufpi.br/"
    mock_wait_instance = MagicMock()

    with (
        patch.object(coletor.webdriver, "Chrome", return_value=mock_driver),
        patch.object(coletor, "WebDriverWait", return_value=mock_wait_instance) as mock_wait_cls,
    ):
        registros = coletar_com_selenium(portal_ufpi, logger=logger)

    assert len(registros) == 1
    assert registros[0]["titulo"] == "UFPI lança edital de pesquisa no Piauí"
    mock_driver.get.assert_called_once_with(portal_ufpi.url)
    mock_wait_cls.assert_called_once_with(mock_driver, coletor.SELENIUM_TIMEOUT)
    mock_wait_instance.until.assert_called_once()
    mock_driver.quit.assert_called_once()

    # 4b) Exceção dentro do WebDriverWait.until: driver.quit() AINDA deve ser chamado no finally
    mock_driver_erro = MagicMock()
    mock_wait_erro = MagicMock()
    mock_wait_erro.until.side_effect = RuntimeError("Timeout simulado no WebDriverWait")

    with (
        patch.object(coletor.webdriver, "Chrome", return_value=mock_driver_erro),
        patch.object(coletor, "WebDriverWait", return_value=mock_wait_erro),
    ):
        with pytest.raises(RuntimeError, match="Timeout simulado"):
            coletar_com_selenium(portal_ufpi, logger=logger)

    mock_driver_erro.quit.assert_called_once()

    # 4c) Integração com executar_coleta: coleta estática vazia aciona Selenium e marca origem_coleta='selenium'
    json_out = tmp_path / "selenium.json"
    csv_out = tmp_path / "selenium.csv"

    with (
        patch.object(coletor, "verificar_robots_txt", return_value=True),
        patch.object(coletor, "coletar_estatico", return_value=[]),
        patch.object(
            coletor,
            "coletar_com_selenium",
            return_value=[
                {
                    "titulo": "Notícia via Selenium",
                    "url": "https://ufpi.br/noticia-dinamica",
                    "resumo": "Conteúdo carregado via JS",
                    "data_publicacao": None,
                }
            ],
        ) as mock_fallback,
    ):
        publicacoes = executar_coleta(portais=[portal_ufpi], json_path=json_out, csv_path=csv_out)

    mock_fallback.assert_called_once()
    assert len(publicacoes) == 1
    assert publicacoes[0].origem_coleta == "selenium"


def test_ct05_exportacao_json_e_csv_utf8_e_schema_publicacao_ies(tmp_path: Path) -> None:
    """CT-05: Exportação JSON e CSV em UTF-8 preservando acentuação e conformes a PublicacaoIES."""
    publicacoes = [
        PublicacaoIES(
            instituicao="Universidade Federal do Piauí",
            sigla="UFPI",
            titulo="Ação de extensão e inovação tecnológica no Piauí",
            url="https://ufpi.br/noticias/acao-extensao",
            resumo="Seleção de bolsistas pela Pró-Reitoria de Ensino.",
            data_publicacao="09/12/2026",
            origem_coleta="estatica",
        ),
        PublicacaoIES(
            instituicao="Instituto Federal do Piauí",
            sigla="IFPI",
            titulo="Educação profissional: inscrições abertas",
            url="https://www.ifpi.edu.br/noticias/educacao-profissional",
            resumo=None,
            data_publicacao=None,
            origem_coleta="selenium",
        ),
    ]

    json_path = tmp_path / "ies_piaui_dados.json"
    csv_path = tmp_path / "ies_piaui_dados.csv"

    exportar_json(publicacoes, json_path)
    exportar_csv(publicacoes, csv_path)

    # Verifica JSON UTF-8 sem escaping ASCII
    json_texto = json_path.read_text(encoding="utf-8")
    assert "Piauí" in json_texto
    assert "Pró-Reitoria" in json_texto
    assert "\\u00" not in json_texto

    dados_json = json.loads(json_texto)
    assert isinstance(dados_json, list)
    assert len(dados_json) == 2

    campos_esperados = {
        "instituicao",
        "sigla",
        "titulo",
        "url",
        "resumo",
        "data_publicacao",
        "origem_coleta",
        "coletado_em",
    }
    for item in dados_json:
        assert set(item.keys()) == campos_esperados
        # Revalida contra o modelo Pydantic PublicacaoIES
        revalidado = PublicacaoIES.model_validate(item)
        assert revalidado.sigla in {"UFPI", "UESPI", "IFPI"}

    # Verifica CSV UTF-8 com cabeçalho e delimitador vírgula
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=",")
        assert reader.fieldnames == [
            "instituicao",
            "sigla",
            "titulo",
            "url",
            "resumo",
            "data_publicacao",
            "origem_coleta",
            "coletado_em",
        ]
        linhas = list(reader)

    assert len(linhas) == 2
    assert linhas[0]["instituicao"] == "Universidade Federal do Piauí"
    assert linhas[0]["titulo"] == "Ação de extensão e inovação tecnológica no Piauí"
    assert linhas[0]["resumo"] == "Seleção de bolsistas pela Pró-Reitoria de Ensino."
    assert linhas[1]["origem_coleta"] == "selenium"
