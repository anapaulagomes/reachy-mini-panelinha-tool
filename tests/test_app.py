"""Tests for the Gradio MCP app wiring."""

from pathlib import Path

import app


def test_app_exposes_both_api_names():
    api_names = {dependency.api_name for dependency in app.demo.fns.values()}
    expected = {"search_recipes", "get_recipe"}
    assert expected <= api_names


def test_api_descriptions_tell_the_model_how_to_search():
    descriptions = {dependency.api_name: dependency.api_description for dependency in app.demo.fns.values()}
    assert "pular porca" in descriptions["search_recipes"]
    assert "panelinha.com.br/receita" in descriptions["get_recipe"]


def test_app_declares_zerogpu_for_the_hf_runner():
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert "@spaces.GPU" in source
    assert app._zerogpu_declaration() is None
