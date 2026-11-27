"""Tests for the Gradio MCP app wiring."""

import app


def test_app_exposes_both_api_names():
    api_names = {dependency.api_name for dependency in app.demo.fns.values()}
    expected = {"search_recipes", "get_recipe"}
    assert expected <= api_names


def test_api_descriptions_tell_the_model_how_to_search():
    descriptions = {dependency.api_name: dependency.api_description for dependency in app.demo.fns.values()}
    assert "pular porca" in descriptions["search_recipes"]
    assert "panelinha.com.br/receita" in descriptions["get_recipe"]
