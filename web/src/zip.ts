/** Reads ZIP files in the page. Only what is asked for is unpacked, so a large file of pictures costs nothing until then. */
export interface Entry {
    name: string;
    size: number;
    /** Fails when more comes out than `limit`, whatever the file says about itself. */ read: (
        limit: number
    ) => Promise<Blob>;
}

const DAMAGED = "This ZIP file is damaged, or of a kind that cannot be read here.";

export async function unzip(file: Blob): Promise<Entry[]> {
    const view = async (from: number, to: number) => new DataView(await file.slice(from, to).arrayBuffer());

    try {
        const tailAt = Math.max(0, file.size - 65_557);
        const tail = await view(tailAt, file.size);

        let end = tail.byteLength - 22;

        while (end >= 0 && tail.getUint32(end, true) !== 0x06054b50) {
            end--;
        }

        if (end < 0) {
            throw new Error(DAMAGED);
        }

        const count = tail.getUint16(end + 10, true);
        const length = tail.getUint32(end + 12, true);
        const start = tail.getUint32(end + 16, true);

        const list = await view(start, start + length);
        const entries: Entry[] = [];

        for (let i = 0, at = 0; i < count; i++) {
            if (list.getUint32(at, true) !== 0x02014b50) {
                throw new Error(DAMAGED);
            }

            const method = list.getUint16(at + 10, true);
            const packed = list.getUint32(at + 20, true);
            const size = list.getUint32(at + 24, true);

            const name = list.getUint16(at + 28, true);
            const more = list.getUint16(at + 30, true) + list.getUint16(at + 32, true);
            const offset = list.getUint32(at + 42, true);

            const secret = list.getUint16(at + 8, true) & 1;

            entries.push({
                name: new TextDecoder().decode(new Uint8Array(list.buffer, at + 46, name)).replaceAll("\\", "/"),
                size,
                read: async (limit) => {
                    if (secret || (method !== 0 && method !== 8)) {
                        throw new Error(DAMAGED);
                    }

                    const head = await view(offset, offset + 30);
                    const from = offset + 30 + head.getUint16(26, true) + head.getUint16(28, true);

                    const data = file.slice(from, from + packed);

                    if (method === 0 ? data.size > limit : size > limit) {
                        throw new Error(DAMAGED);
                    }

                    return method === 0 ? data : inflate(data, limit);
                }
            });

            at += 46 + name + more;
        }

        return entries;
    } catch (e) {
        throw e instanceof RangeError ? new Error(DAMAGED) : e;
    }
}

async function inflate(data: Blob, limit: number): Promise<Blob> {
    const reader = data.stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
    const out: BlobPart[] = [];

    for (let size = 0; ;) {
        const { done, value } = await reader.read().catch(() => {
            throw new Error(DAMAGED);
        });

        if (done) {
            return new Blob(out);
        }

        if ((size += value.length) > limit) {
            void reader.cancel();
            throw new Error(DAMAGED);
        }

        out.push(value);
    }
}
