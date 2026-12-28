import { expect, test } from "vitest";
import { headingFor, slugOf } from "./headings";

test("links find their heading", () => {
    const all = [
        "Contents",
        "01 — How to use this reference",
        "02 — Genre and visual identity",
        "Notes",
        "Notes",
        "Für Größe & Maß",
        "C++"
    ];

    expect(slugOf(all[2])).toBe("02--genre-and-visual-identity");
    expect(headingFor("#02--genre-and-visual-identity", all)).toBe(2);
    expect(headingFor("#02-genre-and-visual-identity", all)).toBe(2);
    expect(headingFor("#notes", all)).toBe(3);
    expect(headingFor("#notes-1", all)).toBe(4);
    expect(headingFor("#f%C3%BCr-gr%C3%B6%C3%9Fe--ma%C3%9F", all)).toBe(5);

    for (const none of ["#", "#nothing", "#%", "#--"]) {
        expect(headingFor(none, all)).toBe(-1);
    }
});
