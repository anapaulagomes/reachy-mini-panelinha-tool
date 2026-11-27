---
title: Reachy Mini Panelinha Tool
emoji: 🍲
colorFrom: yellow
colorTo: red
sdk: gradio
sdk_version: 6.20.0
python_version: "3.12"
app_file: app.py
pinned: false
short_description: Search Panelinha recipes and fetch them for Reachy Mini
tags:
  - reachy-mini-tool
  - mcp
---

# Reachy Mini Panelinha Tool

A Gradio MCP Space that lets Reachy Mini find recipes on [Panelinha](https://panelinha.com.br), Rita Lobo's recipe
site, and read them as structured data.

## Tools

- `search_recipes(query, max_results=3)`: web search restricted to Panelinha recipe pages (through
  [Serper](https://serper.dev)), then each candidate page is fetched for its summary: title, url, how many it serves,
  the prep time label ("Pá-Pum", "Mais de 2h"), categories, description, and ingredient and step counts.
- `get_recipe(url)`: one recipe by url or slug, with ingredients and steps in order. In multi-part recipes, section
  titles ("Para o molho branco:") are their own items. Only `panelinha.com.br/receita/` pages are fetched.

Both return `{"error": "..."}` on failure.

## Content

Recipes belong to Panelinha. This Space keeps no copy: pages are fetched live for each request and returned to the
caller. Keep it as a private Space for personal use; a public Space would redistribute Panelinha content.

## Configuration

`SERPER_API_KEY` is required, as a Space secret. See `.env.example`.

## Development

```bash
uv sync
uv run pytest
SERPER_API_KEY=... uv run python app.py
curl -s http://127.0.0.1:7860/gradio_api/mcp/schema
```

Test fixtures are trimmed real Panelinha pages; each one names its source URL and fetch date.
