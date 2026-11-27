"""Tests for the Space functions search_recipes and get_recipe."""

import json
from pathlib import Path

import httpx
import pytest
import respx

from recipe_tools import DEFAULT_RESULTS, MAX_RESULTS, SERPER_URL, _clamp_result_count, get_recipe, search_recipes

FIXTURES = Path(__file__).parent / "fixtures"
ARROZ_URL = "https://panelinha.com.br/receita/arroz-branco-soltinho"
LASANHA_URL = "https://panelinha.com.br/receita/lasanha-a-bolonhesa"
BOLO_URL = "https://panelinha.com.br/receita/bolo-de-cenoura-com-cobertura-de-chocolate"
ARROZ_HTML = (FIXTURES / "arroz-branco-soltinho.html").read_text()
LASANHA_HTML = (FIXTURES / "lasanha-a-bolonhesa.html").read_text()
BOLO_HTML = (FIXTURES / "bolo-de-cenoura-com-cobertura-de-chocolate.html").read_text()
SERPER_RESPONSE = json.loads((FIXTURES / "serper-receitas.json").read_text())


@pytest.fixture
def http():
    with respx.mock(assert_all_called=False) as mock:
        yield mock


@pytest.fixture
def serper_key(monkeypatch):
    monkeypatch.setenv("SERPER_API_KEY", "test-key")


def _route(http, url, outcome):
    """Answer GET *url* with *outcome*, a response or an exception to raise."""
    route = http.get(url)
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)


def _serve_recipes(http, *, lasanha=None, arroz=None, bolo=None):
    """Serve the Serper fixture and the recipe pages; each page outcome can be overridden."""
    http.post(SERPER_URL).mock(return_value=httpx.Response(200, json=SERPER_RESPONSE))
    _route(http, LASANHA_URL, lasanha or httpx.Response(200, text=LASANHA_HTML))
    _route(http, ARROZ_URL, arroz or httpx.Response(200, text=ARROZ_HTML))
    _route(http, BOLO_URL, bolo or httpx.Response(200, text=BOLO_HTML))


def _urls(result):
    return [candidate["url"] for candidate in result["results"]]


async def test_search_recipes_returns_candidates_with_labels(http, serper_key):
    _serve_recipes(http)
    result = await search_recipes("lasanha", max_results=2)
    expected_titles = ["Lasanha à bolonhesa", "Arroz branco soltinho (8 porções)"]
    titles = [candidate["title"] for candidate in result["results"]]
    assert titles == expected_titles
    assert result["results"][0]["prep_time"] == "Mais de 2h"
    assert result["results"][1]["serves"] == "Mais de 6 porções"
    assert result["query"] == "lasanha"


async def test_search_recipes_restricts_the_query_to_the_panelinha_domain(http, serper_key):
    _serve_recipes(http)
    await search_recipes("cogumelo", max_results=1)
    serper_request = http.calls[0].request
    sent = json.loads(serper_request.content)
    assert sent["q"] == "site:panelinha.com.br cogumelo"
    assert serper_request.headers["X-API-KEY"] == "test-key"


async def test_search_recipes_dedups_and_drops_non_recipe_links(http, serper_key):
    _serve_recipes(http)
    result = await search_recipes("receitas", max_results=5)
    expected_urls = [LASANHA_URL, ARROZ_URL, BOLO_URL]
    assert _urls(result) == expected_urls
    assert result["results"][2]["title"] == "Bolo de cenoura com cobertura de chocolate"


async def test_search_recipes_skips_a_candidate_that_fails(http, serper_key):
    _serve_recipes(http, lasanha=httpx.Response(404), arroz=httpx.ReadTimeout("slow"))
    result = await search_recipes("receitas", max_results=3)
    assert _urls(result) == [BOLO_URL]


async def test_search_recipes_retries_a_transient_fetch_error(http, serper_key, monkeypatch):
    monkeypatch.setattr("recipe_tools.FETCH_RETRY_BACKOFF_S", 0)
    http.post(SERPER_URL).mock(return_value=httpx.Response(200, json=SERPER_RESPONSE))
    _route(http, LASANHA_URL, httpx.Response(200, text=LASANHA_HTML))
    _route(http, ARROZ_URL, httpx.Response(200, text=ARROZ_HTML))
    http.get(BOLO_URL).mock(side_effect=[httpx.Response(503), httpx.Response(200, text=BOLO_HTML)])
    result = await search_recipes("receitas", max_results=3)
    assert _urls(result) == [LASANHA_URL, ARROZ_URL, BOLO_URL]


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        (0, 1),
        (1, 1),
        (3, 3),
        (MAX_RESULTS, MAX_RESULTS),
        (99, MAX_RESULTS),
        ("abc", DEFAULT_RESULTS),
        (None, DEFAULT_RESULTS),
    ],
)
def test_clamp_result_count(requested, expected):
    assert _clamp_result_count(requested) == expected


async def test_search_recipes_with_no_matches_returns_empty_results(http, serper_key):
    http.post(SERPER_URL).mock(return_value=httpx.Response(200, json={"organic": []}))
    result = await search_recipes("pular porca")
    expected = {"query": "pular porca", "results": []}
    assert result == expected


async def test_search_recipes_without_key_returns_error(http, monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    result = await search_recipes("lasanha")
    expected = {"error": "web search is not configured"}
    assert result == expected
    assert http.calls.call_count == 0


async def test_search_recipes_with_blank_query_returns_error(http, serper_key):
    result = await search_recipes("   ")
    assert "error" in result
    assert http.calls.call_count == 0


@pytest.mark.parametrize(
    "serper_response",
    [httpx.Response(500), httpx.Response(200, json={"unexpected": True}), httpx.Response(200, text="not json")],
)
async def test_search_recipes_when_serper_fails_returns_error(http, serper_key, serper_response):
    http.post(SERPER_URL).mock(return_value=serper_response)
    result = await search_recipes("cogumelo")
    expected = {"error": "web search failed for 'cogumelo'"}
    assert result == expected


async def test_search_recipes_when_serper_times_out_returns_error(http, serper_key):
    http.post(SERPER_URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    result = await search_recipes("cogumelo")
    expected = {"error": "web search failed for 'cogumelo'"}
    assert result == expected


@pytest.mark.parametrize(
    "raw", ["arroz-branco-soltinho", "https://www.panelinha.com.br/receita/arroz-branco-soltinho"]
)
async def test_get_recipe_accepts_slug_and_www_url(http, raw):
    http.get(ARROZ_URL).mock(return_value=httpx.Response(200, text=ARROZ_HTML))
    result = await get_recipe(raw)
    expected_first_ingredient = "2 xícaras (chá) de arroz"
    assert result["url"] == ARROZ_URL
    assert result["ingredients"][0] == expected_first_ingredient
    assert result["serves"] == "Mais de 6 porções"


@pytest.mark.parametrize("raw", ["https://evil.example/receita/arroz", "https://panelinha.com.br/blog/ritalobo", ""])
async def test_get_recipe_rejects_foreign_url_without_request(http, raw):
    result = await get_recipe(raw)
    assert "error" in result
    assert http.calls.call_count == 0


async def test_get_recipe_on_parse_failure_returns_error_naming_url(http):
    http.get(ARROZ_URL).mock(return_value=httpx.Response(200, text="<html><body>no recipe</body></html>"))
    result = await get_recipe(ARROZ_URL)
    assert ARROZ_URL in result["error"]


@pytest.mark.parametrize("failure", [httpx.ReadTimeout("slow"), httpx.Response(404), httpx.Response(503)])
async def test_get_recipe_on_fetch_failure_returns_error(http, failure):
    _route(http, ARROZ_URL, failure)
    result = await get_recipe(ARROZ_URL)
    assert ARROZ_URL in result["error"]


async def test_get_recipe_retries_a_transient_fetch_error(http, monkeypatch):
    monkeypatch.setattr("recipe_tools.FETCH_RETRY_BACKOFF_S", 0)
    http.get(ARROZ_URL).mock(side_effect=[httpx.Response(503), httpx.Response(200, text=ARROZ_HTML)])
    result = await get_recipe(ARROZ_URL)
    assert result["url"] == ARROZ_URL
    assert result["title"] == "Arroz branco soltinho (8 porções)"


async def test_search_recipes_when_every_candidate_fails_returns_error(http, serper_key):
    _serve_recipes(http, lasanha=httpx.Response(403), arroz=httpx.ReadTimeout("slow"), bolo=httpx.Response(503))
    result = await search_recipes("receitas", max_results=3)
    expected = {"error": "found recipes for 'receitas' but could not read any of them right now"}
    assert result == expected
