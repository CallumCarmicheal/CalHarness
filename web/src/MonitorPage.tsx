import { saveBlob } from "./api";
import { useNames } from "./modelNames";
import { Fragment, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { setServer, useServer } from "./server";
import { Icon, type IconName } from "./icons";
import { kwh, money, ownCurrency, usedIn } from "./money";
import type { Energy, Gpu, MonitorPoint, MonitorState, ProgramUse, RequestRow, RunningCall } from "./types";
import type { Settings } from "./types";
import { Choice, IconButton } from "./ui";

const POINTS = 180;
const SHORT = 8;

const GB = 1024 ** 3;
const MB = 1024 ** 2;

const n = (value: number, digits = 0) =>
    value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });

const speed = (v: number) => n(v, v < 100 ? 1 : 0);
const gb = (bytes: number) => n(bytes / GB, 1);
const mb = (bytes: number) => n(bytes / MB, bytes < 10 * MB ? 1 : 0);
const k = (tokens: number) => (tokens < 1000 ? String(tokens) : `${n(tokens / 1000, tokens < 100_000 ? 1 : 0)}k`);
const duration = (s: number) => (s < 60 ? `${n(s, 1)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);

const sum = (values: (number | null | undefined)[]) => {
    const known = values.filter((v) => v != null);

    return known.length ? known.reduce((a, b) => a + b, 0) : null;
};

const mean = (values: (number | null | undefined)[]) => {
    const s = sum(values);

    return s === null ? null : s / values.filter((v) => v != null).length;
};

const most = (values: (number | null | undefined)[]) => {
    const known = values.filter((v) => v != null);

    return known.length ? Math.max(...known) : null;
};

/** Our own replies. Small questions in the background say nothing about the chat they belong to. */
const isMain = (r: RequestRow) => r.what !== null && !["Title", "Suggestions", "Summary"].includes(r.what);

type Live = Omit<MonitorState, "energy"> & {
    points: MonitorPoint[];
    rows: RequestRow[];
    /** Null when the server is from before it was measured. */
    energy: Energy | null;
};

/** What the user pays for electricity. */
interface Price {
    perKwh: number;
    currency: string;
}

/** The server only measures while this is open. */
function useMonitor() {
    const [live, setLive] = useState<Live | null>(null);
    const [online, setOnline] = useState(true);

    useEffect(() => {
        const source = new EventSource("/api/monitor/events");

        source.onopen = () => setOnline(true);
        source.onerror = () => setOnline(false);

        source.onmessage = ({ data }) => {
            const next = JSON.parse(data) as MonitorState;

            setLive((old) => ({
                ...next,
                hardware: next.hardware ?? old?.hardware ?? null,
                rows: next.rows ?? old?.rows ?? [],
                energy: next.energy ?? old?.energy ?? null,
                programs: next.programs ?? old?.programs,
                points: next.history ?? [...(old?.points ?? []), next.point].slice(-POINTS)
            }));
        };

        return () => source.close();
    }, []);

    return { live, online };
}

interface Series {
    points: MonitorPoint[];
    of: (p: MonitorPoint) => number | null;
    show: (value: number) => string;
    /** Without it the scale fits the highest value. */
    max?: number;
}

/** The last minutes as a line. Pointing at it tells the value of that moment. */
function Line({ points, of, show, max, label, tall }: Series & { label: string; tall?: boolean }) {
    const [at, setAt] = useState<number | null>(null);
    const values = points.map(of);
    const top = max ?? (Math.max(0, ...values.map((v) => v ?? 0)) * 1.15 || 1);
    // The first minute already fills the width, then it takes in more.
    const span = Math.max(60, points.length);
    const x = (i: number) => ((span - points.length + i) / (span - 1)) * 100;
    const y = (v: number) => 100 - Math.min(1, v / top) * 96;
    // A gap in the numbers stays a gap in the line.
    const runs: number[][] = [];

    values.forEach((v, i) => {
        if (v === null) {
            return;
        }

        if (i && values[i - 1] !== null && runs.length) {
            runs.at(-1)!.push(i);
        } else {
            runs.push([i]);
        }
    });

    const path = (run: number[]) =>
        run.map((i, at) => `${at ? "L" : "M"}${x(i).toFixed(2)},${y(values[i]!).toFixed(2)}`).join("");

    const value = at === null ? null : values[at];

    const move = (e: React.PointerEvent) => {
        const box = e.currentTarget.getBoundingClientRect();
        const i = Math.round(((e.clientX - box.x) / box.width) * (span - 1)) - (span - points.length);

        setAt(i >= 0 && i < points.length ? i : null);
    };

    return (
        <div className={`line ${tall ? "tall" : ""}`} onPointerMove={move} onPointerLeave={() => setAt(null)}>
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label={`${label}, last minutes`}>
                {tall && <path className="grid" d="M0,4H100M0,52H100M0,100H100" />}
                {runs.map((run) => (
                    <g key={run[0]}>
                        <path className="area" d={`${path(run)}L${x(run.at(-1)!)},100L${x(run[0])},100Z`} />
                        <path className="stroke" d={path(run)} />
                    </g>
                ))}
            </svg>
            {tall && <span className="top">{show(top)}</span>}
            {value != null && (
                <>
                    <i className="cross" style={{ left: `${x(at!)}%` }} />
                    <i className="dot" style={{ left: `${x(at!)}%`, top: `${y(value)}%` }} />
                    <span className="tip" style={{ left: `clamp(44px, ${x(at!)}%, calc(100% - 44px))` }}>
                        <b>{show(value)}</b> {new Date(points[at!].at * 1000).toLocaleTimeString()}
                    </span>
                </>
            )}
        </div>
    );
}

type Tile = Series & {
    id: string;
    icon: IconName;
    title: string;
    value: number | null;
    big?: (v: number) => string;
    unit: string;
    sub?: ReactNode;
    /** Said when there is no number. */
    none?: string;
};

function TileCard({ tall, ...t }: Tile & { tall: boolean }) {
    return (
        <section className="tile" data-tile={t.id}>
            <h3>
                <Icon name={t.icon} size={15} />
                {t.title}
            </h3>
            {t.value === null ? (
                <p className="number none">{t.none ?? "Unavailable"}</p>
            ) : (
                <p className="number">
                    {(t.big ?? n)(t.value)}
                    <span>{t.unit}</span>
                </p>
            )}
            <p className="sub">{t.sub}</p>
            <Line points={t.points} of={t.of} show={t.show} max={t.max} label={t.title} tall={tall} />
        </section>
    );
}

function tiles(live: Live, card: number | null, only: ProgramUse | undefined): Tile[] {
    const { points, hardware, running, rows } = live;
    const gpus = (hardware?.gpus ?? []).filter((_, i) => card === null || i === card);
    const pick = (values: (number | null)[]) => (card === null ? values : [values[card] ?? null]);
    const last = rows.find((r) => r.speed && isMain(r));
    const now = sum(running.map((r) => r.speed));
    // With only a few new tokens the speed says little, so a prompt with more of them counts first.
    const fresh = (r: RequestRow) => (r.prompt ?? 0) - (r.reused ?? 0);
    // Only of the model that answered last: a speed of another one, maybe in another program, says nothing about this one.
    const same = rows.filter((r) => r.read_speed && r.model === rows[0]!.model);
    const lastRead = same.find((r) => fresh(r) >= 256) ?? same[0];
    const asked = running.flatMap((r) => (r.prompt?.speed ? [r.prompt] : []))[0];
    const reads = running.flatMap((r) => (r.reading ? [r.reading] : []));

    const memory = sum(gpus.map((g) => g.memory?.total));
    const limit = sum(gpus.map((g) => g.power_limit));
    const power = sum(gpus.map((g) => g.power));

    const [first] = gpus as (Gpu | undefined)[];
    const names = gpus.length === 1 ? first!.name.replace(/^NVIDIA /, "") : `${gpus.length} graphics cards`;
    const noGpu = hardware ? "No NVIDIA card" : "…";
    const tokens = (v: number) => `${speed(v)} tokens/s`;

    const readSub = reads.length
        ? `${k(sum(reads.map((r) => r.read))!)} of ${k(sum(reads.map((r) => r.total))!)} tokens`
        : asked
          ? `${n(asked.total - (asked.reused ?? 0))} new tokens${asked.reused ? `, ${n(asked.reused)} reused` : ""}`
          : lastRead
            ? `${n(fresh(lastRead))} new tokens${lastRead.reused ? `, ${n(lastRead.reused)} reused` : ""}`
            : "";

    const vramTile: Tile =
        only && only.vram !== null
            ? {
                  id: "vram",
                  icon: "layers",
                  title: `VRAM · ${only.name}`,
                  points,
                  of: (p) => p.programs?.[only.name]?.[0] ?? null,
                  show: (v) => `${gb(v)} GB`,
                  max: memory ?? undefined,
                  value: only.vram,
                  big: gb,
                  unit: memory ? `/ ${gb(memory)} GB` : "GB",
                  sub: memory ? `${n((only.vram / memory) * 100)}% of the card` : ""
              }
            : {
                  id: "vram",
                  icon: "layers",
                  title: "VRAM",
                  points,
                  of: (p) => sum(pick(p.memory)),
                  show: (v) => `${gb(v)} GB`,
                  max: memory ?? undefined,
                  value: sum(gpus.map((g) => g.memory?.used)),
                  big: gb,
                  unit: memory ? `/ ${gb(memory)} GB` : "GB",
                  none: noGpu,
                  sub: memory ? `${gb(memory - sum(gpus.map((g) => g.memory?.used))!)} GB free` : ""
              };

    const ramTile: Tile = only
        ? {
              id: "ram",
              icon: "table",
              title: `Memory · ${only.name}`,
              points,
              of: (p) => p.programs?.[only.name]?.[1] ?? null,
              show: (v) => `${gb(v)} GB`,
              max: hardware?.ram.total,
              value: only.ram,
              big: gb,
              unit: hardware ? `/ ${gb(hardware.ram.total)} GB` : "GB",
              sub: `${only.count} ${only.count === 1 ? "process" : "processes"}`
          }
        : {
              id: "ram",
              icon: "table",
              title: "Memory",
              points,
              of: (p) => p.ram,
              show: (v) => `${gb(v)} GB`,
              max: hardware?.ram.total,
              value: hardware?.ram.used ?? null,
              big: gb,
              unit: hardware ? `/ ${gb(hardware.ram.total)} GB` : "",
              none: "…",
              sub: hardware && `${gb(hardware.ram.total - hardware.ram.used)} GB free`
          };

    return [
        {
            id: "speed",
            icon: "bolt",
            title: "Writing speed",
            points,
            of: (p) => p.speed,
            show: tokens,
            value: now ?? last?.speed ?? null,
            big: speed,
            unit: now === null ? "tok/s, last reply" : "tok/s",
            none: "No reply yet",
            sub: last?.output ? `${n(last.output)} tokens in the last reply` : ""
        },
        {
            id: "read",
            icon: "text",
            title: "Reading speed",
            points,
            of: (p) => p.read ?? null,
            show: tokens,
            value: sum(reads.map((r) => r.speed)) ?? asked?.speed ?? lastRead?.read_speed ?? null,
            big: n,
            unit: reads.length ? "tok/s" : asked ? "tok/s, this prompt" : "tok/s, last prompt",
            none: live.log
                ? "No prompt yet"
                : live.server?.features.includes("log") === false
                  ? "Not told by the server"
                  : "Needs LM Studio's log",
            sub: readSub
        },
        {
            id: "gpu",
            icon: "gauge",
            title: "GPU load",
            points,
            of: (p) => mean(pick(p.load)),
            show: (v) => `${n(v)}%`,
            max: 100,
            value: mean(gpus.map((g) => g.load)),
            unit: "%",
            none: noGpu,
            sub: gpus.length ? names : ""
        },
        vramTile,
        {
            id: "heat",
            icon: "heat",
            title: "GPU temperature",
            points,
            of: (p) => most(pick(p.temperature)),
            show: (v) => `${n(v)} °C`,
            max: 100,
            value: most(gpus.map((g) => g.temperature)),
            unit: "°C",
            none: noGpu,
            sub: first?.fan != null ? `Fan at ${n(most(gpus.map((g) => g.fan))!)}%` : ""
        },
        {
            id: "power",
            icon: "plug",
            title: "Power",
            points,
            of: (p) => (card === null ? p.power : null),
            show: (v) => `${n(v)} W`,
            max: limit ?? undefined,
            value: power,
            unit: "W",
            none: noGpu,
            sub: limit && power !== null ? `${n((power / limit) * 100)}% of the ${n(limit)} W limit` : ""
        },
        {
            id: "pcie",
            icon: "link",
            title: "PCIe",
            points,
            of: (p) => (card === null ? p.pcie : null),
            show: (v) => `${mb(v)} MB/s`,
            value: sum(gpus.map((g) => g.pcie.into)),
            big: mb,
            unit: "MB/s in",
            none: noGpu,
            sub: first?.pcie.gen ? (
                <>
                    Gen {first.pcie.gen} ×{first.pcie.lanes}
                    {first.pcie.out != null && ` · ${mb(sum(gpus.map((g) => g.pcie.out))!)} MB/s out`}
                </>
            ) : (
                ""
            )
        },
        {
            id: "cpu",
            icon: "chip",
            title: "CPU",
            points,
            of: (p) => p.cpu,
            show: (v) => `${n(v)}%`,
            max: 100,
            value: hardware?.cpu.load ?? null,
            unit: "%",
            none: "…",
            sub: hardware && (
                <>
                    {hardware.cpu.name.replace(/ \d+-Core Processor/, "")}
                    {hardware.cpu.cores && ` · ${hardware.cpu.cores} cores, ${hardware.cpu.threads} threads`}
                </>
            )
        },
        ramTile,
        {
            id: "disk",
            icon: "disk",
            title: "Disk read",
            points,
            of: (p) => p.disk,
            show: (v) => `${mb(v)} MB/s`,
            value: hardware?.disk?.read ?? null,
            big: mb,
            unit: "MB/s",
            none: "…",
            sub: hardware?.disk && `${mb(hardware.disk.write)} MB/s written`
        }
    ];
}

const STATES: Record<MonitorState["state"], string> = {
    idle: "Idle",
    queued: "Queued",
    reading: "Reading",
    generating: "Writing",
    error: "Error"
};

const PHASES: Record<string, string> = {
    waiting: "Waiting",
    thinking: "Thinking",
    writing: "Writing",
    "calling a tool": "Calling a tool"
};

/** A request of our own has a name. LM Studio's log does not say which program sent the others. */
const From = ({ what }: { what: string | null }) =>
    what !== null ? (
        <>{what}</>
    ) : (
        <span
            className="foreign"
            title="LM Studio's log has this request, but this CalHarness did not send it. It can also be from before CalHarness kept this list."
        >
            <Icon name="link" size={13} />
            Another app<small>not CalHarness</small>
        </span>
    );

function Running({ call: c }: { call: RunningCall }) {
    const part = c.reading ? c.reading.read / c.reading.total : null;

    return (
        <li className={c.what === null ? "other" : ""}>
            <div>
                <b>
                    <From what={c.what} />
                </b>
                <span>{c.reading ? "Reading the prompt" : (PHASES[c.phase] ?? c.phase)}</span>
                <span className="right">
                    {c.reading
                        ? `${k(c.reading.read)} of ${k(c.reading.total)} tokens · ${n(c.reading.speed)} tok/s · about ${n(Math.ceil(c.reading.seconds_left))} s left`
                        : [
                              c.tokens ? `${n(c.tokens)} tokens` : "",
                              c.speed ? `${speed(c.speed)} tok/s` : "",
                              duration(c.seconds)
                          ]
                              .filter(Boolean)
                              .join(" · ")}
                </span>
            </div>
            <div className={`bar ${part === null ? "busy" : ""}`}>
                <i style={{ width: part === null ? undefined : `${part * 100}%` }} />
            </div>
        </li>
    );
}

function StateCard({ live }: { live: Live }) {
    const model = live.models[0];

    return (
        <section className="card state">
            <header>
                <h3>Model state</h3>
                <div className="states" role="img" aria-label={`State: ${STATES[live.state]}`}>
                    {Object.entries(STATES).map(([id, name]) => (
                        <span key={id} className={`${id} ${live.state === id ? "on" : ""}`}>
                            {name}
                        </span>
                    ))}
                </div>
            </header>
            {live.running.length ? (
                <ul>
                    {live.running.map((c, i) => (
                        <Running key={i} call={c} />
                    ))}
                </ul>
            ) : (
                <p className="calm">
                    {live.state === "error"
                        ? "The last request failed."
                        : model
                          ? "Waiting for a request"
                          : "No model is loaded"}
                </p>
            )}
            {live.queued > 0 && <p className="hint">{live.queued} waiting for a free place.</p>}
        </section>
    );
}

function Bar({ name, value, part }: { name: string; value: string; part: number }) {
    return (
        <div className="amount">
            <span>{name}</span>
            <span>{value}</span>
            <div className="bar">
                <i style={{ width: `${Math.min(100, part * 100)}%` }} />
            </div>
        </div>
    );
}

function ContextCard({ live }: { live: Live }) {
    const last = live.rows.find((r) => r.prompt && isMain(r));

    const now = live.running.find((r) => r.prompt);
    const size = (live.models.find((m) => m.id === last?.model) ?? live.models[0])?.context_length;

    const used = now ? now.prompt!.total + (now.tokens ?? 0) : last ? last.prompt! + (last.output ?? 0) : null;
    const part = used !== null && size ? used / size : null;
    const { hardware, cache } = live;

    return (
        <section className="card fill">
            <h3>Context fill</h3>
            <div
                className="ring"
                role="img"
                aria-label={part === null ? "Unknown" : `${n(part * 100)}% of the context`}
                style={{ "--part": `${(part ?? 0) * 100}%` } as CSSProperties}
            >
                <strong>{part === null ? "–" : `${n(part * 100, part < 0.1 ? 1 : 0)}%`}</strong>
                <small>{used !== null && size ? `${k(used)} / ${k(size)}` : "No request yet"}</small>
            </div>
            <p className="hint">{now ? "Right now" : last ? "By the last request" : ""}</p>
            {hardware && (
                <Bar
                    name="System memory"
                    value={`${gb(hardware.ram.used)} / ${gb(hardware.ram.total)} GB`}
                    part={hardware.ram.used / hardware.ram.total}
                />
            )}
            {cache && (
                <Bar
                    name="Prompt cache"
                    value={`${gb(cache.used)} / ${gb(cache.limit)} GB`}
                    part={cache.used / cache.limit}
                />
            )}
            {!!last?.drafted && (
                <Bar
                    name="Drafts accepted"
                    value={`${n((last.accepted! / last.drafted) * 100)}%`}
                    part={last.accepted! / last.drafted}
                />
            )}
        </section>
    );
}

const TONES = ["var(--accent)", "var(--f)", "var(--n)", "var(--s)", "var(--k)", "var(--t)"];

interface Held {
    key: string;
    name: string;
    bytes: number;
    tone: string;
    /** The rows of the table it stands for. */
    of: string[];
    note?: string;
}

/** One kind of memory as a bar. Each part says what it is, lights up its row in the table, and can be picked. */
function MemoryBar({
    name,
    parts,
    used,
    total,
    over,
    picked,
    onOver,
    onPick
}: {
    name: string;
    parts: Held[];
    used: number;
    total: number;
    over: string | null;
    picked: string | null;
    onOver: (program: string | null) => void;
    onPick: (program: string) => void;
}) {
    const [at, setAt] = useState<string | null>(null);
    const told = sum(parts.map((p) => p.bytes)) ?? 0;

    const rest = Math.max(0, used - told);
    const free = Math.max(0, total - Math.max(used, told));

    const all: Held[] = [
        ...parts,
        ...(rest > total * 0.004
            ? [
                  {
                      key: " rest",
                      name: "Not told apart",
                      bytes: rest,
                      tone: "",
                      of: [],
                      note: "The system, drivers and what programs share"
                  }
              ]
            : []),
        { key: " free", name: "Free", bytes: free, tone: "", of: [] }
    ];

    const whole = sum(all.map((p) => p.bytes)) || 1;
    const share = (bytes: number) => `${((bytes / whole) * 100).toFixed(1)}%`;

    const spot = at ? all.findIndex((p) => p.key === at) : -1;
    const tip = all[spot];

    const lit = over ?? picked;

    return (
        <div className="memory-bar" role="group" aria-label={`${name} by program`}>
            <p>
                <span>{name}</span>
                <b>
                    {gb(used)} / {gb(total)} GB
                </b>
                <small>{share(used)}</small>
            </p>
            <div
                className="map"
                onPointerLeave={() => {
                    setAt(null);
                    onOver(null);
                }}
            >
                {all.map((p) => (
                    <button
                        key={p.key}
                        type="button"
                        disabled={p.of.length !== 1}
                        className={`${p.key.trim()} ${lit && !p.of.includes(lit) ? "dim" : ""} ${picked && p.of.includes(picked) ? "at" : ""}`}
                        aria-label={`${p.name}: ${gb(p.bytes)} GB, ${share(p.bytes)}`}
                        aria-pressed={p.of.length === 1 ? p.of[0] === picked : undefined}
                        style={{ flexGrow: p.bytes / whole, background: p.tone || undefined }}
                        onPointerEnter={() => {
                            setAt(p.key);
                            onOver(p.of.length === 1 ? p.of[0] : null);
                        }}
                        onFocus={() => {
                            setAt(p.key);
                            onOver(p.of[0] ?? null);
                        }}
                        onBlur={() => {
                            setAt(null);
                            onOver(null);
                        }}
                        onClick={() => onPick(p.of[0])}
                    />
                ))}
                {tip && (
                    <div
                        className="tip"
                        style={{
                            left: `clamp(110px, ${(((sum(all.slice(0, spot).map((p) => p.bytes)) ?? 0) + tip.bytes / 2) / whole) * 100}%, calc(100% - 110px))`
                        }}
                    >
                        <b>{tip.name}</b>
                        <span>
                            {tip.bytes < 0.1 * GB ? `${mb(tip.bytes)} MB` : `${gb(tip.bytes)} GB`} · {share(tip.bytes)}
                        </span>
                        {tip.note && <span>{tip.note}</span>}
                    </div>
                )}
            </div>
        </div>
    );
}

/** What each program holds, with the one for models and the ones of plugins first. Picking one also makes the memory tiles about it. */
function ProgramsCard({
    live,
    only,
    onOnly
}: {
    live: Live;
    only: string | null;
    onOnly: (name: string | null) => void;
}) {
    const programs = live.programs ?? [];
    const [every, setEvery] = useState(false);
    const total = sum((live.hardware?.gpus ?? []).map((g) => g.memory?.total));

    const known = programs.filter((p) => p.known);
    const others = programs.filter((p) => !p.known);

    const tone = (p: ProgramUse) =>
        p.known ? TONES[known.indexOf(p) % TONES.length] : "color-mix(in oklab, var(--muted) 55%, var(--raised))";

    const picked = programs.find((p) => p.name === only);
    const FEW = 4;
    const rows = picked ? [picked] : every ? programs : [...known, ...others.slice(0, FEW)];
    const [over, setOver] = useState<string | null>(null);
    const ram = live.hardware?.ram;

    /** Every program big enough to point at, and the small ones as one. */
    const held = (of: (p: ProgramUse) => number | null, whole: number): Held[] => {
        const own = programs.filter((p) => (of(p) ?? 0) > 0);
        const small = own.filter((p) => !p.known && of(p)! < whole * 0.006);

        return [
            ...own
                .filter((p) => !small.includes(p) || small.length === 1)
                .map((p) => ({
                    key: `${p.known}${p.name}`,
                    name: p.name,
                    bytes: of(p)!,
                    tone: tone(p),
                    of: [p.name],
                    note: p.count > 1 ? `${p.count} processes` : undefined
                })),
            ...(small.length > 1
                ? [
                      {
                          key: " small",
                          name: `${small.length} small programs`,
                          bytes: sum(small.map(of))!,
                          tone: "color-mix(in oklab, var(--muted) 30%, var(--raised))",
                          of: small.map((p) => p.name)
                      }
                  ]
                : [])
        ];
    };

    const pick = (name: string) => onOnly(picked?.name === name ? null : name);
    const bar = { over, picked: picked?.name ?? null, onOver: setOver, onPick: pick };

    const size = (bytes: number | null) =>
        bytes === null ? <span className="none">–</span> : bytes < 0.1 * GB ? `${mb(bytes)} MB` : `${gb(bytes)} GB`;

    return (
        <section className="card programs" aria-label="Memory by program">
            <header>
                <h3>
                    <Icon name="layers" size={15} />
                    Memory by program
                </h3>
                <div className="filter" role="group" aria-label="Show one program">
                    {[null, ...known.map((p) => p.name)].map((name) => (
                        <button
                            key={name ?? ""}
                            type="button"
                            aria-pressed={(picked?.name ?? null) === name}
                            onClick={() => onOnly(name)}
                        >
                            {name ?? "All"}
                        </button>
                    ))}
                </div>
            </header>
            <div className="memory-bars">
                {total !== null && total > 0 && (
                    <MemoryBar
                        {...bar}
                        name="VRAM"
                        total={total}
                        used={sum((live.hardware?.gpus ?? []).map((g) => g.memory?.used)) ?? 0}
                        parts={held((p) => p.vram, total)}
                    />
                )}
                {ram && (
                    <MemoryBar
                        {...bar}
                        name="Memory"
                        total={ram.total}
                        used={ram.used}
                        parts={held((p) => p.ram, ram.total)}
                    />
                )}
            </div>
            <div className="table-scroll" tabIndex={0}>
                <table>
                    <thead>
                        <tr>
                            <th>Program</th>
                            <th>VRAM</th>
                            <th>RAM</th>
                            <th>Processes</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows.map((p) => (
                            <Fragment key={`${p.known}${p.name}`}>
                                <tr
                                    className={`${p.known ? "" : "other"} ${over === p.name ? "lit" : ""}`}
                                    onPointerEnter={() => setOver(p.name)}
                                    onPointerLeave={() => setOver(null)}
                                >
                                    <td>
                                        <i style={{ background: tone(p) }} />
                                        <button
                                            type="button"
                                            className="pick"
                                            aria-pressed={p === picked}
                                            onClick={() => pick(p.name)}
                                        >
                                            {p.name}
                                        </button>
                                        {(p.note || p.data) && (
                                            <small>
                                                {[p.note, ...Object.entries(p.data ?? {}).map(([k, v]) => `${k}: ${v}`)]
                                                    .filter(Boolean)
                                                    .join(" · ")}
                                            </small>
                                        )}
                                    </td>
                                    {p.count ? (
                                        <>
                                            <td>{size(p.vram)}</td>
                                            <td>{size(p.ram)}</td>
                                            <td>{p.count}</td>
                                        </>
                                    ) : (
                                        <td colSpan={3} className="none">
                                            Not running
                                        </td>
                                    )}
                                </tr>
                                {p === picked &&
                                    p.processes.map((one) => (
                                        <tr key={one.pid} className="process">
                                            <td title={one.path}>
                                                {one.name} <small>{one.pid}</small>
                                            </td>
                                            <td>{size(one.vram)}</td>
                                            <td>{size(one.ram)}</td>
                                            <td />
                                        </tr>
                                    ))}
                            </Fragment>
                        ))}
                    </tbody>
                </table>
            </div>
            {!picked && others.length > FEW && (
                <button type="button" className="link" onClick={() => setEvery(!every)}>
                    {every ? "Show fewer" : `Show ${others.length - FEW} more programs`}
                </button>
            )}
            {programs.every((p) => p.vram === null) && (
                <p className="hint">This computer does not say how much graphics memory each program uses.</p>
            )}
        </section>
    );
}

const SPANS = { Today: 1, "7 days": 7, "30 days": 30, "All time": Infinity };

/** What our own replies used, and what that cost. */
function EnergyCard({ energy, price, onPrice }: { energy: Energy; price: Price; onPrice: () => void }) {
    const all = usedIn(energy, Infinity);
    const since = Object.keys(energy).sort()[0];
    const cost = (wh: number) => money((wh / 1000) * price.perKwh, price.currency);

    return (
        <section className="card energy">
            <header>
                <h3>
                    <Icon name="plug" size={15} />
                    Electricity for your replies
                </h3>
                <button type="button" className="link" onClick={onPrice}>
                    {price.perKwh ? `${money(price.perKwh, price.currency)} per kWh` : "Set a price per kWh"}
                </button>
            </header>
            <dl>
                {Object.entries(SPANS).map(([name, days]) => {
                    const used = usedIn(energy, days);

                    return (
                        <div key={name}>
                            <dt>{name}</dt>
                            <dd>{price.perKwh ? cost(used.wh) : kwh(used.wh)}</dd>
                            <small>
                                {price.perKwh ? `${kwh(used.wh)} · ` : ""}
                                {n(used.requests)} {used.requests === 1 ? "request" : "requests"}
                            </small>
                        </div>
                    );
                })}
            </dl>
            <p className="hint">
                {all.tokens > 0 &&
                    price.perKwh > 0 &&
                    `About ${cost((all.wh / all.tokens) * 1e6)} per million tokens written. `}
                {since
                    ? `Counted since ${new Date(`${since}T12:00`).toLocaleDateString()}, for the graphics card only.`
                    : "Counted from now on, for the graphics card only."}
            </p>
        </section>
    );
}

const STATUS: Record<RequestRow["status"], string> = { done: "Done", stopped: "Stopped", error: "Failed" };

const or = <T,>(value: T | null, show: (v: T) => ReactNode) =>
    value === null ? <span className="none">–</span> : show(value);

function Requests({
    rows: every,
    detailed,
    log,
    price,
    others,
    onOthers
}: {
    price: Price;
    others: boolean;
    onOthers: (on: boolean) => void;
    rows: RequestRow[];
    detailed: boolean;
    log: boolean;
}) {
    const called = useNames();
    const server = useServer();
    const [all, setAll] = useState(false);
    const measured = every.some((r) => r.wh != null);
    const mine = every.filter((r) => r.what !== null);
    const rows = others ? every : mine;
    const shown = all ? rows : rows.slice(0, detailed ? 2 * SHORT : SHORT);

    return (
        <section className="card requests">
            <header>
                <h3>Recent requests</h3>
                {every.length > mine.length && (
                    <label className="others">
                        <input type="checkbox" checked={others} onChange={(e) => onOthers(e.target.checked)} />
                        Also from other apps ({every.length - mine.length})
                    </label>
                )}
                <span className="space" />
                {rows.length > shown.length || all ? (
                    <button type="button" className="link" onClick={() => setAll(!all)}>
                        {all ? "Show fewer" : `Show all (${rows.length})`}
                    </button>
                ) : null}
            </header>
            {!rows.length ? (
                <p className="calm">None yet.</p>
            ) : (
                <div className="table-scroll" tabIndex={0}>
                    <table>
                        <thead>
                            <tr>
                                <th>Time</th>
                                <th>From</th>
                                <th>Status</th>
                                <th>Prompt</th>
                                <th>Reused</th>
                                <th>Output</th>
                                <th>Read tok/s</th>
                                <th>Write tok/s</th>
                                {detailed && <th>Drafts accepted</th>}
                                <th>Duration</th>
                                {measured && <th>{price.perKwh ? "Cost" : "Energy"}</th>}
                                {detailed && <th className="model">Model</th>}
                            </tr>
                        </thead>
                        <tbody>
                            {shown.map((r) => (
                                <tr key={r.id} className={r.what === null ? "other" : ""}>
                                    <td>{new Date(r.ended * 1000).toLocaleTimeString()}</td>
                                    <td>
                                        <From what={r.what} />
                                    </td>
                                    <td>
                                        <span className={`status ${r.status}`}>{STATUS[r.status]}</span>
                                    </td>
                                    <td>{or(r.prompt, (v) => n(v))}</td>
                                    <td>
                                        {or(r.reused, (v) => (
                                            <>
                                                {n(v)}
                                                {!!r.prompt && <small> {n((v / r.prompt) * 100)}%</small>}
                                            </>
                                        ))}
                                    </td>
                                    <td>{or(r.output, (v) => n(v))}</td>
                                    <td>{or(r.read_speed, (v) => n(v))}</td>
                                    <td>{or(r.speed, speed)}</td>
                                    {detailed && (
                                        <td>
                                            {r.drafted ? (
                                                `${n((r.accepted! / r.drafted) * 100)}%`
                                            ) : (
                                                <span className="none">–</span>
                                            )}
                                        </td>
                                    )}
                                    <td>{or(r.seconds, duration)}</td>
                                    {measured && (
                                        <td title={r.wh != null ? kwh(r.wh) : undefined}>
                                            {or(r.wh ?? null, (wh) =>
                                                price.perKwh
                                                    ? money((wh / 1000) * price.perKwh, price.currency)
                                                    : kwh(wh)
                                            )}
                                        </td>
                                    )}
                                    {detailed && (
                                        <td className="model" title={r.model}>
                                            {called(r.model) || <span className="none">–</span>}
                                        </td>
                                    )}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
            {!log && server.can("log") && (
                <p className="hint">
                    Reused tokens, reading speed and requests of other apps come from LM Studio's log, which is not
                    being read. It can be turned on in the settings under Monitor, when LM Studio runs on this computer.
                </p>
            )}
            {!server.can("log") && server.known && (
                <p className="hint">
                    {server.can("timings")
                        ? `${server.Name} tells the timings of what CalHarness asks it. Requests of other apps are not in this list.`
                        : "This server tells no timings beyond the length of a reply. Requests of other apps are not in this list."}
                </p>
            )}
        </section>
    );
}

const NAMES: Record<string, string> = {
    context_length: "Context",
    eval_batch_size: "Batch size",
    physical_batch_size: "Physical batch size",
    parallel: "Requests at once",
    flash_attention: "Flash attention",
    offload_kv_cache_to_gpu: "Cache on the GPU",
    context_checkpoints: "Context checkpoints",
    speculative_draft_mtp: "Drafts by the model itself",
    speculative_draft_max_tokens: "Tokens per draft"
};

/** How each model is loaded. A setting without a name here shows under its own. */
function Loaded({ models }: { models: Live["models"] }) {
    return (
        <section className="card loaded">
            <h3>Loaded models</h3>
            {!models.length && <p className="calm">None</p>}
            {models.map(({ id, name, details: d }) => (
                <div key={id}>
                    <p>
                        <b>{name}</b>{" "}
                        <small>
                            {[d?.engine, d?.architecture, d?.quantization, d?.size && `${gb(d.size)} GB`]
                                .filter(Boolean)
                                .join(" · ")}
                        </small>
                    </p>
                    <dl>
                        {Object.entries(d?.config ?? {})
                            .filter(([, v]) => v !== null && v !== "" && typeof v !== "object")
                            .map(([key, v]) => (
                                <div key={key}>
                                    <dt>{NAMES[key] ?? key.replaceAll("_", " ")}</dt>
                                    <dd>
                                        {typeof v === "boolean"
                                            ? v
                                                ? "On"
                                                : "Off"
                                            : typeof v === "number"
                                              ? n(v)
                                              : String(v)}
                                    </dd>
                                </div>
                            ))}
                    </dl>
                </div>
            ))}
        </section>
    );
}

export function MonitorPage({
    onChats,
    onPrice,
    settings
}: {
    onPrice: () => void;
    settings: Settings | null;
    /** Shows the hidden chat list. */
    onChats?: () => void;
}) {
    const { live, online } = useMonitor();

    useEffect(() => setServer(live?.server), [live?.server]);

    const [mode, setMode] = useState<"overview" | "detailed">(() =>
        localStorage.getItem("monitor") === "detailed" ? "detailed" : "overview"
    );

    const [card, setCard] = useState<number | null>(null);
    const [others, setOthers] = useState(() => localStorage.getItem("monitor-others") !== "no");
    const [only, setOnly] = useState(() => localStorage.getItem("monitor-program"));

    const shown = useMemo(
        () =>
            live &&
            tiles(
                live,
                card,
                live.programs?.find((p) => p.known && p.count && p.name === only)
            ),
        [live, card, only]
    );

    if (!live || !shown) {
        return (
            <div className="monitor">
                <p className="calm">{online ? "Measuring…" : "CalHarness is not responding. Reconnecting…"}</p>
            </div>
        );
    }

    const gpus = live.hardware?.gpus ?? [];
    const price: Price = { perKwh: settings?.energy_price ?? 0, currency: settings?.energy_currency || ownCurrency() };
    const now = sum(live.running.map((r) => r.speed));
    const reads = live.running.flatMap((r) => (r.reading ? [r.reading] : []));

    const facts =
        live.state === "generating"
            ? [now && `${speed(now)} tok/s`]
            : live.state === "reading" && reads.length
              ? [
                    `${n((sum(reads.map((r) => r.read))! / sum(reads.map((r) => r.total))!) * 100)}%`,
                    `${n(sum(reads.map((r) => r.speed))!)} tok/s`
                ]
              : [];

    const snapshot = () => {
        const { points, rows, models, hardware, state, running, queued, cache, energy } = live;

        // Without the folders, which can have the name of the user in them.
        const programs = live.programs?.map((p) => ({
            ...p,
            processes: p.processes.map(({ path: _, ...rest }) => rest)
        }));

        saveBlob(
            new Blob(
                [
                    JSON.stringify(
                        {
                            taken: new Date().toISOString(),
                            state,
                            queued,
                            running,
                            hardware,
                            cache,
                            models,
                            programs,
                            requests: rows,
                            energy,
                            price,
                            points
                        },
                        null,
                        2
                    )
                ],
                { type: "application/json" }
            ),
            `monitor-${new Date().toISOString().slice(0, 19).replaceAll(":", "-")}.json`
        );
    };

    return (
        <div className={`monitor ${mode}`}>
            <div className="inner">
                <header className="monitor-head">
                    {onChats && <IconButton icon="sidebar" size={18} label="Show chats" onClick={onChats} />}
                    <div>
                        <h2>Monitor</h2>
                        <p>{live.models.map((m) => m.name).join(", ") || "No model loaded"}</p>
                    </div>
                    <span className={`pill ${live.state}`} role="status">
                        <i />
                        <b>{STATES[live.state]}</b>
                        {facts.filter(Boolean).map((f) => (
                            <span key={f as string}>{f}</span>
                        ))}
                    </span>
                    <span className="space" />
                    {gpus.length > 1 && (
                        <select
                            aria-label="Graphics card"
                            value={card ?? ""}
                            onChange={(e) => setCard(e.target.value === "" ? null : Number(e.target.value))}
                        >
                            <option value="">All GPUs ({gpus.length})</option>
                            {gpus.map((g, i) => (
                                <option key={i} value={i}>
                                    {g.name}
                                </option>
                            ))}
                        </select>
                    )}
                    <Choice
                        label="Detail"
                        options={{ overview: "Overview", detailed: "Detailed" }}
                        value={mode}
                        onChange={(m) => {
                            setMode(m);
                            localStorage.setItem("monitor", m);
                        }}
                    />
                    <button type="button" onClick={snapshot} title="Saves these numbers as a file">
                        <Icon name="save" size={14} /> Save snapshot
                    </button>
                </header>
                {!online && (
                    <div className="banner error" role="alert">
                        CalHarness is not responding. Reconnecting…
                    </div>
                )}
                <div className="monitor-grid">
                    <StateCard live={live} />
                    <ContextCard live={live} />
                    <div className="tiles">
                        {shown
                            .filter((t) => mode === "detailed" || t.id !== "ram")
                            .map((t) => (
                                <TileCard key={t.id} {...t} tall={mode === "detailed"} />
                            ))}
                    </div>
                </div>
                {live.programs && (
                    <ProgramsCard
                        live={live}
                        only={only}
                        onOnly={(name) => {
                            setOnly(name);

                            if (name) {
                                localStorage.setItem("monitor-program", name);
                            } else {
                                localStorage.removeItem("monitor-program");
                            }
                        }}
                    />
                )}
                {mode === "detailed" && <Loaded models={live.models} />}
                {live.energy && (gpus.length > 0 || Object.keys(live.energy).length > 0) && (
                    <EnergyCard energy={live.energy} price={price} onPrice={onPrice} />
                )}
                <Requests
                    others={others}
                    onOthers={(on) => {
                        setOthers(on);
                        localStorage.setItem("monitor-others", on ? "yes" : "no");
                    }}
                    price={price}
                    rows={live.rows}
                    detailed={mode === "detailed"}
                    log={live.log}
                />
            </div>
        </div>
    );
}
