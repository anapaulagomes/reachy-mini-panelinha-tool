"""Gradio MCP app for the Reachy Mini Panelinha tool Space."""

import gradio as gr
import spaces

from recipe_tools import DEFAULT_RESULTS, MAX_RESULTS, get_recipe, search_recipes


@spaces.GPU
def _zerogpu_declaration() -> None:
    """Mark the Space as ZeroGPU-compatible for the Hugging Face runner.

    This Space does no GPU work, but a free Hugging Face account can only host
    ZeroGPU Spaces, and the runner refuses to start a ZeroGPU Space that never
    references ``@spaces.GPU``. The decorator is effect-free outside ZeroGPU
    and this function is never called, so no GPU is ever acquired.
    """


SEARCH_RECIPES_DESCRIPTION = (
    "Search Panelinha (Rita Lobo's Brazilian recipe site) and return up to max_results recipe candidates with "
    "title, url, serves, prep_time, categories, description, ingredient_count and step_count. Results are in "
    "Portuguese. Before calling, rewrite the user's request into likely recipe terms in Portuguese, fixing words "
    "the speech recognizer may have misheard (for example 'pular porca' is 'pulled pork'). An empty results list "
    "means nothing matched: ask the user about the dish instead of inventing a recipe. An error means Panelinha "
    "could not be reached: tell the user, do not ask about the dish."
)
GET_RECIPE_DESCRIPTION = (
    "Fetch one Panelinha recipe by its url or slug and return title, serves, prep_time, description, ingredients "
    "and steps in order. Only panelinha.com.br/receita pages are accepted."
)


with gr.Blocks(title="Reachy Mini Panelinha Tool") as demo:
    gr.Markdown(
        "Search [Panelinha](https://panelinha.com.br) recipes for Reachy Mini. "
        "Content belongs to Panelinha and is fetched live for each request."
    )
    with gr.Tab("Search"):
        query = gr.Textbox(label="Query", placeholder="cogumelo desfiado pulled pork")
        max_results = gr.Slider(label="Max results", minimum=1, maximum=MAX_RESULTS, step=1, value=DEFAULT_RESULTS)
        search_button = gr.Button("Search", variant="primary")
        search_output = gr.JSON(label="Candidates")
        search_button.click(
            search_recipes, inputs=[query, max_results], outputs=search_output, api_name=False, queue=True
        )
    with gr.Tab("Recipe"):
        url = gr.Textbox(label="Recipe url or slug", placeholder="arroz-branco-soltinho")
        recipe_button = gr.Button("Fetch", variant="primary")
        recipe_output = gr.JSON(label="Recipe")
        recipe_button.click(get_recipe, inputs=url, outputs=recipe_output, api_name=False, queue=True)

    # queue=True keeps MCP tool calls on the queued HTTP loopback; the queue=False
    # fast path hands Gradio a raw request that the ZeroGPU gradio patch cannot read.
    gr.api(
        search_recipes,
        api_name="search_recipes",
        api_description=SEARCH_RECIPES_DESCRIPTION,
        queue=True,
        concurrency_limit=None,
    )
    gr.api(
        get_recipe,
        api_name="get_recipe",
        api_description=GET_RECIPE_DESCRIPTION,
        queue=True,
        concurrency_limit=None,
    )


if __name__ == "__main__":
    demo.launch(mcp_server=True)
