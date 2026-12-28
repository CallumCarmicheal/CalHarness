"""The lists behind the page with all pictures, see server/gallery.py. All pictures are drawn here."""

from __future__ import annotations

import base64
import io

from PIL import Image

from .test_compress import drawn
from .test_plugins import forge, forged, press, reply_with  # noqa: F401
from .test_users import share, visitor

SAID = "a red car on a cliff\nNegative prompt: blurry\nSteps: 20, Sampler: Euler, CFG scale: 6, Seed: 42, Size: 360x480"


def put(client, name, data, folder=""):
    return client.call(
        "POST", "/api/library", {"name": name, "folder": folder, "data": base64.b64encode(data).decode()}
    )


def test_the_pictures_of_a_library(client):
    first = put(client, "cliff.png", drawn(parameters=SAID), "Cars")
    second = put(client, "wide.png", drawn((800, 300), seed=2))
    client.call("POST", "/api/library", {"name": "cliff.md", "text": "no picture"})
    got = client.call("GET", "/api/library/pictures")
    assert [i["name"] for i in got["items"]] == ["wide.png", "cliff.png"] and got["all"] == 2 and not got["more"]
    wide, cliff = got["items"]
    assert (wide["w"], wide["h"]) == (800, 300) and (cliff["w"], cliff["h"], cliff["folder"], cliff["item"]) == (
        360,
        480,
        "Cars",
        first["id"],
    )
    # By words, all of which have to be there, and some at a time.
    assert [i["name"] for i in client.call("GET", "/api/library/pictures?q=CARS+cliff")["items"]] == ["cliff.png"]
    assert client.call("GET", "/api/library/pictures?q=cars+wide")["items"] == []
    some = client.call("GET", "/api/library/pictures?limit=1")
    assert len(some["items"]) == 1 and some["more"] and some["all"] == 2
    # What the file says of how it was made.
    told = client.call("GET", f"{cliff['url']}/file")
    assert (
        told["made"]["prompt"] == "a red car on a cliff"
        and told["made"]["data"]["Negative prompt"] == "blurry"
        and client.call("GET", f"{wide['url']}/file")["made"] is None
    )
    client.call("DELETE", f"/api/library/{second['id']}")
    assert client.call("GET", "/api/library/pictures")["all"] == 1


def test_a_small_one(client):
    url = client.call("GET", f"/api/library/{put(client, 'large.png', drawn((1200, 1600)))['id']}")["url"]
    r = client.http.get(f"{url}/small")
    assert (
        r.status_code == 200 and r.headers["content-type"] == "image/webp" and "immutable" in r.headers["cache-control"]
    )
    assert (
        Image.open(io.BytesIO(r.content)).size == (420, 560) and len(r.content) < len(client.http.get(url).content) / 5
    )
    # Only for those who may see the picture itself.
    bob = visitor(client, "Bob")
    assert bob.http.get(url).status_code == bob.http.get(f"{url}/small").status_code == 404


def test_the_pictures_of_chats(client, forged):  # noqa: F811
    chat, message = reply_with(client, "```imagegen.positive\na lighthouse at dusk\n```")
    made = press(client, chat, message)
    other = client.new_chat()
    got = client.call("GET", f"/api/chats/{chat}/pictures")["items"]
    assert (
        [i["url"] for i in got] == made["images"]
        and got[0]["message"] == message
        and got[0]["extra"] == made["id"]
        and got[0]["w"] > 0
        and got[0]["tag"] == made["tag"]
    )
    assert client.call("GET", f"/api/chats/{other}/pictures")["items"] == []
    assert [i["url"] for i in client.call("GET", "/api/workspaces/default/pictures")["items"]] == made["images"]
    assert client.call("GET", f"/api/chats/{chat}/pictures?q=lighthouse")["all"] == len(made["images"])
    assert client.call("GET", f"/api/chats/{chat}/pictures?q=submarine")["all"] == 0
    # Somebody else sees them once the chat is shared, and not before.
    bob = visitor(client, "Bob")
    assert (
        bob.http.get(f"/api/chats/{chat}/pictures").status_code == 404
        and bob.call("GET", "/api/workspaces/default/pictures")["items"] == []
    )
    client.call("DELETE", f"/api/messages/{message}/extras/{made['id']}/pictures/all")
    assert client.call("GET", f"/api/chats/{chat}/pictures")["all"] == 0
