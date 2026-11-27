"""Tests for the Panelinha recipe page parser."""

import json
import re
from pathlib import Path

import pytest

from panelinha import RecipeParseError, normalize_recipe_url, parse_recipe_page

FIXTURES = Path(__file__).parent / "fixtures"
ARROZ_URL = "https://panelinha.com.br/receita/arroz-branco-soltinho"
ARROZ_HTML = (FIXTURES / "arroz-branco-soltinho.html").read_text()
ARROZ_NO_STATS_HTML = (FIXTURES / "arroz-branco-soltinho-no-stats.html").read_text()
LASANHA_URL = "https://panelinha.com.br/receita/lasanha-a-bolonhesa"
LASANHA_HTML = (FIXTURES / "lasanha-a-bolonhesa.html").read_text()
JSON_LD_PATTERN = re.compile(r"(<script[^>]*application/ld\+json[^>]*>)(.*?)(</script>)", re.DOTALL)


def _replace_json_ld(html: str, edit) -> str:
    """Return *html* with its JSON-LD object passed through *edit*."""
    match = JSON_LD_PATTERN.search(html)
    data = json.loads(match.group(2))
    edited = json.dumps(edit(data), ensure_ascii=False)
    return html[: match.start(2)] + edited + html[match.end(2) :]


def test_parse_recipe_page_reads_json_ld_and_stats():
    recipe = parse_recipe_page(ARROZ_HTML, ARROZ_URL)
    expected_first_ingredient = "2 xícaras (chá) de arroz"
    expected_categories = ["Acompanhamentos", "Pê-efe"]
    assert recipe.title == "Arroz branco soltinho (8 porções)"
    assert recipe.url == ARROZ_URL
    assert recipe.serves == "Mais de 6 porções"
    assert recipe.prep_time == "Pá-Pum"
    assert recipe.ingredients[0] == expected_first_ingredient
    assert recipe.steps[0].startswith("Descasque e pique fino a cebola.")
    assert recipe.categories == expected_categories


def test_parse_recipe_page_without_stats_returns_empty_labels():
    recipe = parse_recipe_page(ARROZ_NO_STATS_HTML, ARROZ_URL)
    assert recipe.serves == ""
    assert recipe.prep_time == ""


def test_parse_recipe_page_orders_steps_by_position():
    def reverse_steps(data):
        data["recipeInstructions"] = list(reversed(data["recipeInstructions"]))
        return data

    recipe = parse_recipe_page(_replace_json_ld(ARROZ_HTML, reverse_steps), ARROZ_URL)
    assert recipe.steps[0].startswith("Descasque e pique fino a cebola.")


def test_parse_recipe_page_without_recipe_json_ld_raises():
    html = JSON_LD_PATTERN.sub("", ARROZ_HTML)
    with pytest.raises(RecipeParseError):
        parse_recipe_page(html, ARROZ_URL)


def test_parse_recipe_page_with_empty_ingredients_raises():
    def drop_ingredients(data):
        data["recipeIngredient"] = []
        return data

    html = _replace_json_ld(ARROZ_HTML, drop_ingredients)
    html = re.sub(r'<div class="blockIngredientListingsctn.*?</div>', "", html, flags=re.DOTALL)
    with pytest.raises(RecipeParseError):
        parse_recipe_page(html, ARROZ_URL)


def test_parse_recipe_page_keeps_ingredient_sections_as_header_items():
    recipe = parse_recipe_page(LASANHA_HTML, LASANHA_URL)
    expected_start = ["Para o molho à bolonhesa:", "500 g de patinho moído"]
    expected_branco_header_index = 12
    assert recipe.ingredients[:2] == expected_start
    assert recipe.ingredients[expected_branco_header_index] == "Para o molho branco:"
    assert "Para a montagem:" in recipe.ingredients


def test_parse_recipe_page_flattens_step_sections_with_header_items():
    recipe = parse_recipe_page(LASANHA_HTML, LASANHA_URL)
    expected_header_count = 3
    headers = [step for step in recipe.steps if step.endswith(":")]
    assert recipe.steps[0] == "Para o molho à bolonhesa:"
    assert recipe.steps[1].startswith("Numa panela média, coloque o óleo")
    assert len(headers) == expected_header_count


def test_single_section_recipe_has_no_header_items():
    recipe = parse_recipe_page(ARROZ_HTML, ARROZ_URL)
    assert not any(item.endswith(":") for item in recipe.ingredients)
    assert not any(step.endswith(":") for step in recipe.steps)


def test_to_candidate_dict_counts_items():
    candidate = parse_recipe_page(ARROZ_HTML, ARROZ_URL).to_candidate_dict()
    expected_keys = {
        "title",
        "url",
        "serves",
        "prep_time",
        "categories",
        "description",
        "ingredient_count",
        "step_count",
    }
    assert set(candidate) == expected_keys
    assert candidate["ingredient_count"] == 6


def test_to_candidate_dict_does_not_count_section_headers():
    candidate = parse_recipe_page(LASANHA_HTML, LASANHA_URL).to_candidate_dict()
    expected_ingredient_count = 18
    expected_step_count = 12
    assert candidate["ingredient_count"] == expected_ingredient_count
    assert candidate["step_count"] == expected_step_count


def test_to_full_dict_has_every_field():
    full = parse_recipe_page(ARROZ_HTML, ARROZ_URL).to_full_dict()
    expected_keys = {"title", "url", "serves", "prep_time", "description", "categories", "ingredients", "steps"}
    assert set(full) == expected_keys


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("arroz-branco-soltinho", ARROZ_URL),
        ("https://www.panelinha.com.br/receita/arroz-branco-soltinho", ARROZ_URL),
        ("https://panelinha.com.br/receita/arroz-branco-soltinho/?utm=x#top", ARROZ_URL),
        ("http://panelinha.com.br/receita/arroz-branco-soltinho", ARROZ_URL),
        ("  arroz-branco-soltinho  ", ARROZ_URL),
        ("https://panelinha.com.br/blog/ritalobo/post/x", None),
        ("https://evil.example/receita/arroz", None),
        ("https://panelinha.com.br.evil.example/receita/arroz", None),
        ("https://panelinha.com.br/receita/arroz/extra", None),
        ("arroz branco", None),
        ("", None),
    ],
)
def test_normalize_recipe_url(raw, expected):
    assert normalize_recipe_url(raw) == expected
