import { expect, test } from "vitest";
import { nameRows, partsOf, sameName } from "./names";

const NOVA = "Anima\\Nova_Asian_AM\\NovaAsianAMV10_SafeTensor_INT8_ConvRot_3520500.safetensors [81c0a2aebb]";

test("the parts of a file's name", () => {
    expect(partsOf(NOVA)).toEqual({
        name: "NovaAsianAMV10_SafeTensor_INT8_ConvRot_3520500",
        folder: "Anima/Nova_Asian_AM",
        hash: "81c0a2aebb",
        kinds: ["int8"]
    });

    expect(partsOf("DPM++ 2M SDE")).toEqual({ name: "DPM++ 2M SDE", folder: "", hash: "", kinds: [] });
    expect(partsOf("face_yolov8n.pt").name).toBe("face_yolov8n");

    expect([sameName(NOVA, "novaasianamv10_safetensor_int8_convrot_3520500"), sameName("Euler", "Euler a")]).toEqual([
        true,
        false
    ]);
});

test("the rows of a list", () => {
    const names = ["XL\\one_fp16.safetensors", NOVA, "loose.safetensors", "XL\\two.safetensors"];

    expect(nameRows(names, ["two"], "").map((r) => [r.group, r.value])).toEqual([
        ["In use in your settings", names[3]],
        ["Others", names[2]],
        ["Anima", NOVA],
        ["XL", names[0]]
    ]);

    expect(nameRows(names, [], "int8 asian").map((r) => r.value)).toEqual([NOVA]);
    expect(nameRows(["Euler", "LCM"], [], "").map((r) => r.group)).toEqual(["", ""]);
    expect(nameRows([], ["mine", "mine"], "").map((r) => r.value)).toEqual(["mine"]);
});
