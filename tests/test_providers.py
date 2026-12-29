"""Programs other than LM Studio: Strata in both ways it runs, and any other server with the OpenAI API."""

import asyncio

import pytest

from server.llm import LLM, LLMError
from server.providers import LOAD, LOG, SLOTS, THINKS, TIMINGS

from .conftest import Served, free_port
from .fake_strata import create_fake
from .test_browser import SHOTS, browser, expect, page


@pytest.fixture
def strata():
    servers = []

    def start(**how) -> Served:
        servers.append(Served(create_fake(**how), free_port()))
        return servers[-1]

    yield start
    for server in servers:
        server.stop()


def use(client, server: Served) -> None:
    client.call(
        "PATCH",
        "/api/settings",
        {
            "lmstudio_url": f"http://127.0.0.1:{server.port}/v1",
            "smart_titles": False,
            "suggestions": False,
            "summaries": False,
        },
    )


def ask(work):
    async def run():
        llm = LLM()
        try:
            return await work(llm)
        finally:
            await llm.close()

    return asyncio.run(run())


def test_who_answers_is_found_out_and_what_it_can_do(client, strata):
    status = client.call("GET", "/api/status")
    assert (
        status["server"]["name"] == "LM Studio"
        and set(status["server"]["features"]) == {"load", "at_use", "log", "thinks"}
        and "context_length" in status["server"]["load_options"]
    )
    use(client, strata())
    status = client.call("GET", "/api/status")
    assert status["server"] == {
        "id": "strata",
        "name": "Strata",
        "features": ["load", "timings"],
        "load_options": [],
        "unsure": False,
        "patched": False,
    }
    small, *rest = status["models"]
    assert (
        small["name"] == "Qwen 4 Small"
        and small["loaded"]
        and small["context_length"] == 262144
        and small["vision"]
        and small["can_skip_thinking"]
    )
    assert (
        small["instances"]
        == [{"id": "run-qwen4-small", "config": {"context_length": 262144, "parallel": 1, "vision": True}}]
        and small["details"]["engine"] == "Strata 0.1.84"
    )
    assert [(m["id"], m["loaded"], m["max_context_length"]) for m in rest] == [
        ("hy4-large", False, 65536),
        ("broken", False, 8192),
    ]  # Not the one that is only half there.


def test_strata_with_nothing_loaded_is_still_strata(strata):
    for how in ({"app": True}, {"app": False, "auto_load": False}):
        server = strata(loaded=None, **how)

        async def look(llm, port=server.port):
            models = await llm.models(f"http://127.0.0.1:{port}/v1")
            return llm.provider.id, [m["loaded"] for m in models]

        assert ask(look) == ("strata", [False] * 3 if how["app"] else [])


@pytest.mark.parametrize(
    "told, can", [(None, True), ({}, True), ({"can_disable": True}, True), ({"can_disable": False}, False), ("?", True)]
)
def test_whether_a_model_of_strata_can_answer_without_thinking(strata, told, can):
    server = strata()
    if told is not None:
        server.app.state.strata["reasoning"] = told

    async def look(llm):
        return (await llm.models(f"http://127.0.0.1:{server.port}/v1"))[0]["can_skip_thinking"]

    assert ask(look) is can


@pytest.mark.parametrize("app", [True, False])
def test_the_patched_strata_is_told_apart(strata, app):
    """It is known by what only it says, once a model is loaded, and stays that when none is."""
    server = strata(app=app)
    state, url = server.app.state.strata, f"http://127.0.0.1:{server.port}/v1"

    async def look(llm):
        seen = []
        for loaded, reasoning in (([], None), (["qwen4-small"], {"can_disable": True}), ([], None)):
            state["loaded"] = loaded
            state.pop("reasoning", None)
            state.update({"reasoning": reasoning} if reasoning else {})
            await llm.models(url)
            llm.provider._state = 0.0, {}
            assert llm.provider.name == "Strata"  # In every message, whichever build it is.
            seen.append((llm.provider.patched, llm.provider.unsure, llm.can(THINKS) and llm.can(SLOTS)))
        assert llm.can(TIMINGS) and llm.can(LOAD)
        return seen

    first, *rest = ask(look)
    assert first == (False, app, False)  # Without its app, the one model is listed all the time.
    assert rest == [(True, False, True)] * 2


def test_strata_without_its_app_has_one_model(strata):
    server = strata(app=False)
    url = f"http://127.0.0.1:{server.port}/v1"

    async def look(llm):
        [model] = await llm.models(url)
        assert (
            model["key"] == "qwen4-small"
            and model["loaded"]
            and llm.can(LOAD)
            and llm.can(TIMINGS)
            and not llm.can(LOG)
        )
        await llm.unload(url, model["instances"][0]["id"])
        [model] = await llm.models(url)
        assert model["loaded"] is False and model["instances"] == []
        await llm.load(url, model["key"], {})
        assert (await llm.models(url))[0]["loaded"]
        assert not await llm.busy()
        server.app.state.strata["live"] = "decoding"
        return await llm.busy()

    assert ask(look) is True
    fixed = strata(app=False, auto_load=False)

    async def cannot(llm):
        await llm.models(f"http://127.0.0.1:{fixed.port}/v1")
        return llm.can(LOAD), llm.can(TIMINGS)

    assert ask(cannot) == (False, True)


def test_another_server_can_chat_and_nothing_else(client):
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from . import fake_lmstudio

    async def models(request):
        return JSONResponse(
            {
                "object": "list",
                "data": [
                    {"id": "fake-good", "object": "model", "owned_by": "llamacpp", "meta": {"n_ctx_train": 4096}},
                    {"id": "nomic-embed"},
                ],
            }
        )

    app = Starlette(
        routes=[Route("/v1/models", models), Route("/v1/chat/completions", fake_lmstudio.completions, methods=["POST"])]
    )
    app.state.requests, app.state.active, app.state.most_active = [], 0, 0
    server = Served(app, free_port())
    try:
        use(client, server)
        status = client.call("GET", "/api/status")
        assert status["server"] == {
            "id": "standard",
            "name": "The model server",
            "features": [],
            "load_options": [],
            "unsure": False,
            "patched": False,
        } and [m["id"] for m in status["models"]] == ["fake-good"]
        assert status["told"] == {"timing": False, "others": False}
        chat = client.new_chat("")
        assert client.message(chat, client.send(chat, "Hi"))["status"] == "done"
        assert "return_progress" not in app.state.requests[-1]  # Nothing it might not know.
        assert (
            "cannot be loaded from here"
            in client.call("POST", "/api/models/load", {"model": "fake-good"}, expect=400)["error"]
        )
    finally:
        server.stop()
    status = client.call("GET", "/api/status")
    assert not status["connected"] and "The model server is not reachable" in status["error"]


def test_an_address_that_changes_hands(client, strata, fake):
    """The one that answered before is asked first, and does not hold on to the address."""
    from server.providers import Standard, Strata

    async def look(llm):
        url = f"http://127.0.0.1:{fake.port}/v1"
        for old in (Strata, Standard):
            llm.provider = old(llm._client, url, "")
            await llm.models(url)
            assert llm.provider.name == "LM Studio"

    ask(look)


def test_a_key_that_is_missing_is_said_so(strata):
    server = strata(key="secret")
    url = f"http://127.0.0.1:{server.port}/v1"

    async def look(llm):
        with pytest.raises(LLMError, match="wants an API key"):
            await llm.models(url)
        llm.token = "secret"
        return len(await llm.models(url))

    assert ask(look) == 3


def test_a_chat_with_strata(client, strata):
    server = strata()
    chat = client.new_chat("fake-good")  # A model of LM Studio, which was used before.
    use(client, server)
    id = client.send(chat, "Hi")
    message = client.message(chat, id)
    assert message["status"] == "done" and message["model"] == "qwen4-small", message
    assert [p["text"] for p in message["parts"]] == ["Thinking about it.", "Hello from Strata."]
    body = server.app.state.log[-1][1]
    assert body["return_progress"] is True and body["model"] == "qwen4-small"
    too_long = client.message(chat, client.send(chat, "This is too long"))
    assert (
        too_long["status"] == "error"
        and "no longer fits" in str(too_long["error"])
        and "Strata said" in str(too_long["error"])
    ), too_long
    server.app.state.strata["loaded"] = []
    none = client.message(chat, client.send(chat, "Hi again"))
    assert none["status"] == "error" and "in Strata" in str(none["error"]), none


def test_the_size_of_a_chat_that_another_server_answered(client, strata):
    chat = client.new_chat("")
    client.send(chat, "Hi")  # By a model that Strata does not have.
    use(client, strata())
    assert client.call("GET", f"/api/chats/{chat}/size")["context_length"] == 262144
    assert client.call("GET", f"/api/chats/{chat}/context")["context_length"] == 262144


def test_how_far_the_prompt_was_read_and_how_fast_it_was(client, strata):
    use(client, strata())
    chat = client.new_chat()
    client.call("GET", "/api/status")
    began = client.call("POST", f"/api/chats/{chat}/send", {"text": "slowly"})["message_id"]
    seen = []
    while (state := client.state(chat))["running"]:
        if (m := client.message(chat, began)) and m.get("reading"):
            seen.append(m["reading"])
    assert {"read": 2000, "total": 4000, "reused": 1000, "speed": 2000.0, "seconds_left": 1.0} in seen, (
        seen[:3],
        state,
    )
    row = client.served.app.state.api.monitor.rows[-1]
    assert (
        row["prompt"],
        row["output"],
        row["reused"],
        row["read_speed"],
        row["speed"],
        row["drafted"],
        row["accepted"],
    ) == (4000, 12, 1000, 2000.0, 88.5, 10, 7), row


def test_loading_in_the_app_of_strata(client, strata):
    server = strata()
    use(client, server)
    client.call("GET", "/api/status")
    client.call(
        "POST", "/api/models/load", {"model": "hy4-large", "options": {"context_length": 4096}}, expect=400
    )  # It is loaded as it is set up there.
    client.call("POST", "/api/models/load", {"model": "half"}, expect=404)
    done = client.call("POST", "/api/models/load", {"model": "hy4-large", "unload": ["run-qwen4-small"]})
    assert done["id"] == "run-hy4-large"
    assert [e for e in server.app.state.log if e[0] != "chat"] == [
        ("unload", {"id": "run-qwen4-small"}),
        ("load", {"model": "hy4-large", "multiple": False}),
    ]
    client.call("POST", "/api/models/load", {"model": "qwen4-small"})
    assert server.app.state.log[-1] == ("load", {"model": "qwen4-small", "multiple": True})
    assert {m["id"] for m in client.call("GET", "/api/status")["models"] if m["loaded"]} == {"hy4-large", "qwen4-small"}
    assert "Not enough memory" in client.call("POST", "/api/models/load", {"model": "broken"}, expect=502)["error"]


def test_the_page_names_strata(page, client, strata):
    use(client, strata())
    page.reload()
    page.get_by_role("button", name="Model:").click()
    page.get_by_role("button", name="Load or unload models").click()
    dialog = page.get_by_role("dialog", name="Models in Strata")
    dialog.get_by_role("region", name="Other models").get_by_role("listitem").filter(has_text="Hy4 Large").get_by_role(
        "button", name="Load…"
    ).click()
    form = dialog.get_by_role("form", name="Load Hy4 Large")
    expect(form).to_contain_text("as it is set up in Strata")
    expect(form.get_by_label("Context length")).to_have_count(0)
    expect(form.get_by_role("group", name="Flash attention")).to_have_count(0)
    page.screenshot(path=SHOTS / "strata-models.png")
    form.get_by_role("button", name="Load", exact=True).click()
    expect(dialog.get_by_role("region", name="Loaded models")).to_contain_text("Hy4 Large", timeout=15000)


def test_the_settings_say_what_the_server_adds(page, client, strata):
    from .test_browser_look import settings as opened

    dialog = opened(page, "Model server")
    line = dialog.locator(".server-extras")
    expect(line).to_contain_text("Enhanced features enabled: LM Studio discovered")
    address = dialog.get_by_label("Address", exact=False).first

    def at(url):
        address.fill(url)
        address.press("Enter")

    patched = strata()
    patched.app.state.strata["reasoning"] = {"can_disable": True}
    at(f"http://127.0.0.1:{patched.port}/v1")
    expect(line).to_contain_text("Enhanced features enabled: Strata Patched discovered", timeout=15000)
    expect(line).to_contain_text("progress of each prompt while several requests run at once.")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "server-extras-patched.png")
    at(f"http://127.0.0.1:{strata().port}/v1")
    expect(line).to_contain_text("Enhanced features enabled: Strata discovered", timeout=15000)
    expect(line).to_contain_text("knowing which models can answer without thinking, progress of each prompt")
    expect(line).to_contain_text("Available: progress and time left while a prompt is read")
    expect(line).to_contain_text(
        "Not available with Strata: choosing the context length when loading, loading a model when a chat asks for it, requests of other apps"
    )
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "server-extras.png")
    at(f"http://127.0.0.1:{free_port()}/v1")
    expect(line).to_contain_text("No model server answers here.", timeout=15000)
    expect(line).not_to_contain_text("Strata discovered")


def test_the_monitor_only_has_speeds_of_the_model_in_use(page, client, strata):
    use(client, strata())
    chat = client.new_chat()
    monitor = client.served.app.state.api.monitor
    monitor.rows.append(
        {
            "id": "old",
            "ended": 1,
            "what": "Reply",
            "model": "of-lm-studio",
            "status": "done",
            "prompt": 40_897,
            "reused": 40_595,
            "output": 9,
            "speed": 9.0,
            "read_speed": 228.0,
            "seconds": 1,
            "accepted": None,
            "drafted": None,
            "wh": None,
            "logged": True,
        }
    )
    client.send(chat, "Hi")
    page.reload()
    tile = page.locator(".monitor [data-tile=read]")
    if not tile.count():
        page.get_by_role("button", name="Monitor").first.click()
    expect(tile.locator(".number")).to_contain_text("2,000")
    expect(tile).to_contain_text("3,000 new tokens, 1,000 reused")
    page.screenshot(path=SHOTS / "strata-monitor.png")
