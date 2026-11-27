"""Search Panelinha recipes through Serper and fetch them live, one request at a time.

Nothing is cached: every call fetches the pages it needs and returns them to the caller.
"""

import asyncio
import logging
import os

import httpx

from panelinha import Recipe, RecipeParseError, normalize_recipe_url, parse_recipe_page

logger = logging.getLogger(__name__)

SERPER_URL = "https://google.serper.dev/search"
SERPER_RESULT_COUNT = 10
DEFAULT_RESULTS = 3
MAX_RESULTS = 5
FETCH_TIMEOUT_S = 10.0
FETCH_MAX_ATTEMPTS = 2
FETCH_RETRY_BACKOFF_S = 0.5


class SerperResponseError(ValueError):
    """Raised when Serper answers with something that is not a list of organic results."""


USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Safari/605.1.15"


async def search_recipes(query: str, max_results: int = DEFAULT_RESULTS) -> dict[str, object]:
    """Search Panelinha for recipes and return up to max_results candidates with their summary labels."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return {"error": "query must be a non-empty string"}
    api_key = os.environ.get("SERPER_API_KEY", "").strip()
    if not api_key:
        logger.error("SERPER_API_KEY is not configured")
        return {"error": "web search is not configured"}

    result_count = _clamp_result_count(max_results)
    async with _http_client() as client:
        try:
            recipe_urls = await _search_recipe_urls(client, api_key, cleaned_query)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Serper search failed: %s", exc)
            return {"error": f"web search failed for '{cleaned_query}'"}
        selected_urls = recipe_urls[:result_count]
        outcomes = await asyncio.gather(*(_fetch_recipe(client, url) for url in selected_urls), return_exceptions=True)

    candidates = []
    for url, outcome in zip(selected_urls, outcomes, strict=True):
        if isinstance(outcome, Recipe):
            candidates.append(outcome.to_candidate_dict())
        else:
            logger.warning("Skipping %s: %s", url, outcome)
    every_candidate_failed = bool(selected_urls) and not candidates
    if every_candidate_failed:
        return {"error": f"found recipes for '{cleaned_query}' but could not read any of them right now"}
    return {"query": cleaned_query, "results": candidates}


async def get_recipe(url: str) -> dict[str, object]:
    """Fetch one Panelinha recipe by url or slug and return its ingredients and steps in order."""
    recipe_url = normalize_recipe_url(url or "")
    if recipe_url is None:
        return {"error": f"not a Panelinha recipe url: {url!r}"}
    async with _http_client() as client:
        try:
            recipe = await _fetch_recipe(client, recipe_url)
        except httpx.HTTPError as exc:
            logger.warning("Fetching %s failed: %s", recipe_url, exc)
            return {"error": f"could not fetch the recipe at {recipe_url}"}
        except RecipeParseError as exc:
            return {"error": str(exc)}
    return recipe.to_full_dict()


def _clamp_result_count(max_results: object) -> int:
    try:
        requested = int(max_results)
    except (TypeError, ValueError):
        requested = DEFAULT_RESULTS
    return max(1, min(requested, MAX_RESULTS))


def _http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=FETCH_TIMEOUT_S, follow_redirects=True, headers={"User-Agent": USER_AGENT})


async def _search_recipe_urls(client: httpx.AsyncClient, api_key: str, query: str) -> list[str]:
    """Return canonical recipe URLs from a site-restricted Serper search, in rank order, without duplicates.

    The query is restricted to the whole domain, not to ``panelinha.com.br/receita``: Google drops matches
    for a path-restricted ``site:`` (on 2026-11-25 "arroz branco soltinho" returned nothing with the path and
    both rice recipes without it). Blog and category links are dropped here instead.
    """
    response = await client.post(
        SERPER_URL,
        headers={"X-API-KEY": api_key},
        json={"q": f"site:panelinha.com.br {query}", "num": SERPER_RESULT_COUNT},
    )
    response.raise_for_status()
    payload = response.json()
    organic = payload.get("organic") if isinstance(payload, dict) else None
    if not isinstance(organic, list):
        raise SerperResponseError("Serper response is missing organic results")

    recipe_urls: list[str] = []
    for hit in organic:
        link = hit.get("link", "") if isinstance(hit, dict) else ""
        recipe_url = normalize_recipe_url(link if isinstance(link, str) else "")
        if recipe_url is not None and recipe_url not in recipe_urls:
            recipe_urls.append(recipe_url)
    return recipe_urls


def _is_transient_error(exc: Exception) -> bool:
    """Return True for failures worth retrying once: transport errors and server-side 5xx."""
    if isinstance(exc, httpx.TransportError):
        return True
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500


async def _fetch_recipe(client: httpx.AsyncClient, recipe_url: str) -> Recipe:
    """Fetch and parse one recipe, retrying transient failures once before giving up."""
    for attempt in range(FETCH_MAX_ATTEMPTS):
        try:
            response = await client.get(recipe_url)
            response.raise_for_status()
            return parse_recipe_page(response.text, recipe_url)
        except (httpx.HTTPError, RecipeParseError) as exc:
            if _is_transient_error(exc) and attempt < FETCH_MAX_ATTEMPTS - 1:
                logger.warning("Retrying %s after %s", recipe_url, exc)
                await asyncio.sleep(FETCH_RETRY_BACKOFF_S)
                continue
            raise
