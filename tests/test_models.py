"""Loading and unloading models, against the stand-in only."""

from __future__ import annotations

import pytest

from .fake_lmstudio import LOADED
from .test_browser import SHOTS, browser, expect, finished, last, page, say


@pytest.fixture
def changes(fake):
    before = dict(LOADED)
    fake.app.state.changes.clear()
    yield fake.app.state.changes
    LOADED.clear()
    LOADED.update(before)


def of(client, key):
    return next(m for m in client.call("GET", "/api/status")["models"] if m["key"] == key)


def test_unload_and_load(client, changes):
    client.call("POST", "/api/models/unload", {"id": "fake-empty"})
    assert of(client, "fake-empty")["loaded"] is False and of(client, "fake-empty")["instances"] == []
    client.call("POST", "/api/models/unload", {"id": "fake-empty"}, expect=404)
    done = client.call(
        "POST",
        "/api/models/load",
        {
            "model": "fake-empty",
            "options": {"context_length": 2048, "flash_attention": False},
            "unload": ["fake-overlap", "unknown"],
        },
    )
    assert done["id"] == "fake-empty" and done["config"]["context_length"] == 2048
    assert [(w, b.get("instance_id") or b["model"]) for w, b in changes] == [
        ("unload", "fake-empty"),
        ("unload", "fake-overlap"),
        ("load", "fake-empty"),
    ]
    assert of(client, "fake-empty")["context_length"] == 2048
    assert client.call("GET", "/api/settings")["load_options"] == {
        "fake-empty": {"context_length": 2048, "flash_attention": False}
    }


def test_what_is_refused(client, changes):
    for body in (
        {"options": {"context_length": 1}},
        {"options": {"context_length": True}},
        {"options": {"flash_attention": 1}},
        {"options": {"path": "x"}},
        {"unload": "all"},
    ):
        client.call("POST", "/api/models/load", {"model": "fake-good", **body}, expect=400)
    client.call("POST", "/api/models/load", {"model": "nothing"}, expect=404)
    assert "Not enough memory" in str(client.call("POST", "/api/models/load", {"model": "fake-hopeless"}, expect=502))
    assert (
        client.call("GET", "/api/settings")["load_options"] == {}
        and client.call("GET", "/api/status")["loading"] is None
    )
    # Not under a reply that is being written.
    chat = client.new_chat()
    client.send(chat, "slow " + "word " * 60, wait=False)
    client.call("POST", "/api/models/unload", {"id": "fake-good"}, expect=409)
    client.call("POST", "/api/models/load", {"model": "fake-good"}, expect=409)
    client.call("POST", f"/api/chats/{chat}/stop")
    assert [w for w, _ in changes] == ["load"]


def test_on_the_page(page, client, changes):
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Model:").click()
    page.get_by_role("button", name="Load or unload models").click()
    dialog = page.get_by_role("dialog", name="Models in LM Studio")
    row = dialog.get_by_role("region", name="Loaded models").get_by_role("listitem").filter(has_text="Fake Empty")
    row.get_by_role("button", name="Unload").click()
    other = dialog.get_by_role("region", name="Other models").get_by_role("listitem").filter(has_text="Fake Empty")
    other.get_by_role("button", name="Load…").click()
    form = dialog.get_by_role("form", name="Load Fake Empty")
    form.get_by_label("Context length").fill("3000")
    form.get_by_role("group", name="Flash attention").get_by_role("radio", name="On", exact=True).check()
    form.get_by_role("switch", name="Unload first").click()
    page.screenshot(path=SHOTS / "models.png")
    form.get_by_role("button", name="Load", exact=True).click()
    expect(other.get_by_text("Loading for")).to_be_visible()
    expect(row).to_contain_text("context 3,000")
    assert changes[-1] == (
        "load",
        {"model": "fake-empty", "context_length": 3000, "flash_attention": True, "echo_load_config": True},
    )
    # What was chosen is there the next time.
    row.get_by_role("button", name="Unload").click()
    other.get_by_role("button", name="Load…").click()
    expect(form.get_by_label("Context length")).to_have_value("3000")


def test_what_a_standard_model_list_says_beyond_the_name():
    """Strata has no list like that of LM Studio, but adds the same facts to the standard one."""
    from server.providers import Standard

    entry = {
        "id": "qwen4",
        "object": "model",
        "owned_by": "strata",
        "status": {"value": "loaded"},
        "context_length": 262144,
        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
        "meta": {"label": "Qwen 4", "n_ctx": 262144},
    }
    model = Standard.model_of(entry)
    assert model == {
        "id": "qwen4",
        "name": "Qwen 4",
        "loaded": True,
        "context_length": 262144,
        "vision": True,
        "tools": None,
        "can_skip_thinking": False,
        "efforts": [],
    }
    assert Standard.model_of({**entry, "status": {"value": "unloaded"}})["loaded"] is False
    assert Standard.model_of({**entry, "id": "other", "alias_of": "qwen4"}) is None  # The same model twice.
    assert Standard.model_of({"id": "painter", "architecture": {"output_modalities": ["image"]}}) is None
    assert Standard.model_of({"id": "text-embedding-x"}) is None
    # A server that says nothing more than it must, or something odd.
    for odd in ({}, {"status": "loaded", "meta": None, "architecture": "llama", "context_length": "8k"}):
        assert Standard.model_of({"id": "a", **odd}) == {
            "id": "a",
            "name": "a",
            "loaded": None,
            "context_length": None,
            "vision": None,
            "tools": None,
            "can_skip_thinking": False,
            "efforts": [],
        }
