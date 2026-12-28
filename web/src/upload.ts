import { api } from "./api";
import type { Attachment } from "./types";

const LONGEST_SIDE = 2048;
const AS_IT_IS = ["image/png", "image/jpeg", "image/webp"];
const MAX_IMAGE_BYTES = 6_000_000;
/** The server takes no larger image. */
const MAX_KEPT_BYTES = 25 * 1024 * 1024;
const MAX_FILE_BYTES = 40_000_000;

function base64(blob: Blob): Promise<string> {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();

        reader.onload = () => resolve((reader.result as string).split(",", 2)[1] ?? "");
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(blob);
    });
}

/** Whether an image generator may have written its prompt into this file, which drawing it again would lose. In a PNG it can also be hidden in the pixels, so those always count. */
async function mayHavePrompt(file: File): Promise<boolean> {
    if (!AS_IT_IS.includes(file.type) || file.size > MAX_KEPT_BYTES) {
        return false;
    }

    if (file.type === "image/png") {
        return true;
    }

    const ends = await new Blob([
        file.slice(0, 500_000),
        file.slice(Math.max(500_000, file.size - 500_000))
    ]).arrayBuffer();

    return /Steps: ?\d|"class_type"|NovelAI|"sui_image_params"|invokeai/i.test(
        new TextDecoder("latin1").decode(ends).replaceAll("\0", "")
    );
}

/** Photos are far larger than a model looks at, and it cannot read every type, so those are redrawn. */
async function prepared(file: File): Promise<Blob> {
    if (!file.type.startsWith("image/") || file.type === "image/svg+xml") {
        return file;
    }

    const picture = await createImageBitmap(file).catch(() => null);

    if (!picture) {
        return file;
    }

    const scale = Math.min(1, LONGEST_SIDE / Math.max(picture.width, picture.height));

    if ((scale === 1 && AS_IT_IS.includes(file.type) && file.size < MAX_IMAGE_BYTES) || (await mayHavePrompt(file))) {
        picture.close();
        return file;
    }

    const canvas = new OffscreenCanvas(
        Math.max(1, Math.round(picture.width * scale)),
        Math.max(1, Math.round(picture.height * scale))
    );

    canvas.getContext("2d")!.drawImage(picture, 0, 0, canvas.width, canvas.height);
    picture.close();
    // A photo as PNG would be huge; anything else may have see-through parts that JPEG loses.
    return canvas.convertToBlob(
        file.type === "image/jpeg" ? { type: "image/jpeg", quality: 0.92 } : { type: "image/png" }
    );
}

/** A file as the server takes it. */
export async function fileData(file: File): Promise<string> {
    if (file.size > MAX_FILE_BYTES) {
        throw new Error(`${file.name} is too large.`);
    }

    return base64(await prepared(file));
}

/** Tells the server that a file of an unsent message is not wanted any more. */
export function dropFile(file: Attachment) {
    if (file.type === "image") {
        void api("DELETE", `/attachments/${file.url.split("/").pop()}`).catch(() => {});
    }
}

/** Uploads files one after another. One that fails does not hold up the rest. */
export async function uploadAll(
    files: File[],
    onPart: (part: Attachment) => void,
    onError: (text: string) => void,
    onEach: () => void = () => {}
) {
    for (const file of files) {
        try {
            onPart(await upload(file));
        } catch (error) {
            onError((error as Error).message);
        }

        onEach();
    }
}

export async function upload(file: File): Promise<Attachment> {
    return api<Attachment>("POST", "/attachments", { name: file.name, data: await fileData(file) });
}
