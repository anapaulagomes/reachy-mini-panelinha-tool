"""Parse Panelinha recipe pages into a small, structured recipe.

Panelinha publishes a schema.org ``Recipe`` as JSON-LD on every recipe page, but it leaves
out yield and time, which the page shows only as labels in a ``<dl class=stats>`` block
("Tempo de preparo: Pá-Pum", "Serve: Mais de 6 porções").

Multi-part recipes (a lasagna with two sauces and an assembly) split their preparation into
``HowToSection`` entries in the JSON-LD, but flatten their ingredients, so the ingredient
section titles exist only in the HTML ingredient blocks. Both are read here, and a section
title becomes its own list item ("Para o molho branco:") when a recipe has more than one
section.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup, Tag

RECIPE_URL_PREFIX = "https://panelinha.com.br/receita/"
SLUG_PATTERN = r"[a-z0-9]+(?:-[a-z0-9]+)*"
RECIPE_URL_REGEX = re.compile(rf"^https?://(?:www\.)?panelinha\.com\.br/receita/({SLUG_PATTERN})/?(?:[?#].*)?$")
BARE_SLUG_REGEX = re.compile(rf"^{SLUG_PATTERN}$")
PREP_TIME_LABEL = "Tempo de preparo"
SERVES_LABEL = "Serve"


class RecipeParseError(ValueError):
    """Raised when a page does not carry a usable recipe."""


@dataclass(frozen=True)
class Section:
    """A titled group of ingredients or steps; the title is empty when the page gives none."""

    title: str
    items: list[str]


@dataclass(frozen=True)
class Recipe:
    """A Panelinha recipe as the voice assistant needs it."""

    title: str
    url: str
    serves: str
    prep_time: str
    description: str
    categories: list[str]
    ingredient_sections: list[Section]
    step_sections: list[Section]

    @property
    def ingredients(self) -> list[str]:
        """Ingredients in page order, with section titles as their own items in multi-part recipes."""
        return _flatten(self.ingredient_sections)

    @property
    def steps(self) -> list[str]:
        """Steps in order, with section titles as their own items in multi-part recipes."""
        return _flatten(self.step_sections)

    def to_full_dict(self) -> dict[str, object]:
        """Return every field the dictation needs."""
        return {
            "title": self.title,
            "url": self.url,
            "serves": self.serves,
            "prep_time": self.prep_time,
            "description": self.description,
            "categories": self.categories,
            "ingredients": self.ingredients,
            "steps": self.steps,
        }

    def to_candidate_dict(self) -> dict[str, object]:
        """Return the summary used to pick a recipe; counts leave out section titles."""
        return {
            "title": self.title,
            "url": self.url,
            "serves": self.serves,
            "prep_time": self.prep_time,
            "categories": self.categories,
            "description": self.description,
            "ingredient_count": sum(len(section.items) for section in self.ingredient_sections),
            "step_count": sum(len(section.items) for section in self.step_sections),
        }


def normalize_recipe_url(url_or_slug: str) -> str | None:
    """Return the canonical recipe URL for a Panelinha recipe URL or bare slug, or None for anything else."""
    candidate = url_or_slug.strip()
    url_match = RECIPE_URL_REGEX.match(candidate)
    if url_match:
        return RECIPE_URL_PREFIX + url_match.group(1)
    if BARE_SLUG_REGEX.match(candidate):
        return RECIPE_URL_PREFIX + candidate
    return None


def parse_recipe_page(html: str, url: str) -> Recipe:
    """Parse a Panelinha recipe page; raise RecipeParseError when it has no usable recipe."""
    soup = BeautifulSoup(html, "html.parser")
    data = _find_recipe_json_ld(soup)
    if data is None:
        raise RecipeParseError(f"no Recipe data found at {url}")

    ingredient_sections = _ingredient_sections(soup, data)
    if not any(section.items for section in ingredient_sections):
        raise RecipeParseError(f"recipe at {url} has no ingredients")

    labels = _stats_labels(soup)
    return Recipe(
        title=_clean(data.get("name", "")),
        url=url,
        serves=labels.get(SERVES_LABEL, ""),
        prep_time=labels.get(PREP_TIME_LABEL, ""),
        description=_clean(data.get("description", "")),
        categories=[_clean(category) for category in _as_list(data.get("recipeCategory"))],
        ingredient_sections=ingredient_sections,
        step_sections=_step_sections(data.get("recipeInstructions")),
    )


def _flatten(sections: list[Section]) -> list[str]:
    titled = len(sections) > 1
    flat: list[str] = []
    for section in sections:
        if titled and section.title:
            flat.append(f"{section.title[0].upper()}{section.title[1:]}:")
        flat.extend(section.items)
    return flat


def _clean(text: object) -> str:
    return " ".join(str(text).split())


def _as_list(value: object) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def _is_recipe(item: object) -> bool:
    return isinstance(item, dict) and "Recipe" in _as_list(item.get("@type"))


def _find_recipe_json_ld(soup: BeautifulSoup) -> dict[str, Any] | None:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            payload = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue
        candidates = payload.get("@graph", [payload]) if isinstance(payload, dict) else _as_list(payload)
        for candidate in candidates:
            if _is_recipe(candidate):
                return candidate
    return None


def _ingredient_sections(soup: BeautifulSoup, data: dict[str, Any]) -> list[Section]:
    blocks = soup.find_all("div", class_="blockIngredientListingsctn")
    sections = [_ingredient_block_section(block) for block in blocks]
    sections = [section for section in sections if section.items]
    if sections:
        return sections
    return [Section(title="", items=[_clean(item) for item in _as_list(data.get("recipeIngredient")) if _clean(item)])]


def _ingredient_block_section(block: Tag) -> Section:
    heading = block.find_previous("h3")
    title = _clean(heading.get_text()) if heading is not None else ""
    items = [_clean(item.get_text()) for item in block.find_all("li")]
    return Section(title=title, items=[item for item in items if item])


def _position(entry: dict[str, Any]) -> int:
    position = entry.get("position", 0)
    return position if isinstance(position, int) else 0


def _step_text(step: dict[str, Any]) -> str:
    if "text" in step:
        return _clean(step["text"])
    directions = _as_list(step.get("itemListElement"))
    return _clean(
        " ".join(_clean(direction.get("text", "")) for direction in directions if isinstance(direction, dict))
    )


def _step_sections(instructions: object) -> list[Section]:
    entries = sorted((entry for entry in _as_list(instructions) if isinstance(entry, dict)), key=_position)
    sections: list[Section] = []
    loose_steps: list[str] = []
    for entry in entries:
        if "HowToSection" in _as_list(entry.get("@type")):
            if loose_steps:
                sections.append(Section(title="", items=loose_steps))
                loose_steps = []
            section_steps = sorted(
                (step for step in _as_list(entry.get("itemListElement")) if isinstance(step, dict)), key=_position
            )
            texts = [_step_text(step) for step in section_steps]
            sections.append(Section(title=_clean(entry.get("name", "")), items=[text for text in texts if text]))
        else:
            text = _step_text(entry)
            if text:
                loose_steps.append(text)
    if loose_steps:
        sections.append(Section(title="", items=loose_steps))
    return sections


def _stats_labels(soup: BeautifulSoup) -> dict[str, str]:
    stats = soup.find("dl", class_="stats")
    if stats is None:
        return {}
    labels: dict[str, str] = {}
    for term in stats.find_all("dt"):
        definition = term.find_next_sibling("dd")
        if definition is not None:
            labels[_clean(term.get_text())] = _clean(definition.get_text())
    return labels
