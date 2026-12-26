const paths = {
  plus: "M12 5v14M5 12h14",
  send: "M12 19V5M6 11l6-6 6 6",
  stop: "M7 7h10v10H7z",
  copy: "M9 9h10v10H9zM5 15V5h10",
  check: "M5 12l5 5 9-10",
  edit: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  retry: "M20 11a8 8 0 1 0-2 6M20 5v6h-6",
  forward: "M5 12h14M13 6l6 6-6 6",
  toEnd: "M12 5v14M6 13l6 6 6-6",
  chats: "M4 5h16v11H9l-5 4z",
  tools: "M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4",
  upload: "M12 16V5M7 10l5-5 5 5M5 20h14",
  undo: "M9 7L4 12l5 5M4 12h10a6 6 0 0 1 6 6",
  branch: "M7 4v16M7 14c7 0 10-2 10-7M14 9l3-3 3 3",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  left: "M14 6l-6 6 6 6",
  right: "M10 6l6 6-6 6",
  down: "M6 10l6 6 6-6",
  gear: "M10.3 5.6L10.4 2.9L13.6 2.9L13.7 5.6L15.3 6.3L17.3 4.5L19.5 6.7L17.7 8.7L18.4 10.3L21.1 10.4L21.1 13.6L18.4 13.7L17.7 15.3L19.5 17.3L17.3 19.5L15.3 17.7L13.7 18.4L13.6 21.1L10.4 21.1L10.3 18.4L8.7 17.7L6.7 19.5L4.5 17.3L6.3 15.3L5.6 13.7L2.9 13.6L2.9 10.4L5.6 10.3L6.3 8.7L4.5 6.7L6.7 4.5L8.7 6.3zM12 9a3 3 0 1 0 .01 0",
  sliders: "M6 4v9M6 17v3M12 4v3M12 11v9M18 4v9M18 17v3M4 15h4M10 9h4M16 15h4",
  menu: "M4 7h16M4 12h16M4 17h16",
  pin: "M9 4h6l-1 6 3 3H7l3-3zM12 13v7",
  code: "M9 8l-5 4 5 4M15 8l5 4-5 4",
  eye: "M3 12c3-5 6-7 9-7s6 2 9 7c-3 5-6 7-9 7s-6-2-9-7zM12 9.500a2.500 2.500 0 1 0 .01 0",
  clip: "M19 11l-7.500 7.500a4 4 0 0 1-6-6L13 5a2.700 2.700 0 0 1 4 4l-7.500 7.500a1.200 1.200 0 0 1-2-2L14 8",
  save: "M12 4v11M7 11l5 5 5-5M5 20h14",
  panel: "M4 5h16v14H4zM13 5v14",
  more: "M5 11.500a.6.6 0 1 0 .01 0M12 11.500a.6.6 0 1 0 .01 0M19 11.500a.6.6 0 1 0 .01 0",
  sidebar: "M4 5h16v14H4zM9 5v14",
  search: "M11 4a7 7 0 1 0 .01 0M16 16l4 4",
  gauge: "M4 17a8 8 0 1 1 16 0M12 16l4-5",
  plugin: "M9 5a2 2 0 0 1 4 0v2h5v5h-2a2 2 0 0 0 0 4h2v4H5v-5h1a2 2 0 0 0 0-4H5V7h4z",
  palette: "M12 4a8 8 0 1 0 0 16c1.500 0 1.800-1 1.300-2-.6-1.300.2-2.500 1.700-2.500h2a3 3 0 0 0 3-3C20 7.500 16.500 4 12 4zM8 11h.01M11 8h.01M15 8.500h.01",
  terminal: "M4 5h16v14H4zM8 10l3 2.500-3 2.500M13 15h3",
  compose: "M12 5H5v14h14v-7M10 14l1-3 7.500-7.500 2 2L13 13z",
  ring: "M12 4a8 8 0 1 0 8 8M15 4.600a8 8 0 0 1 4.400 4.400",
  box: "M12 3l8 4.500v9L12 21l-8-4.500v-9zM4 7.500l8 4.500 8-4.500M12 12v9",
  bolt: "M13 3L5 14h6l-1 7 8-11h-6z",
  steps: "M12 4l8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4",
  text: "M5 7V5h14v2M12 5v14M9 19h6",
  pulse: "M3 12h4l2.500-7 5 14 2.500-7h4",
  chip: "M7 7h10v10H7zM10 7V4M14 7V4M10 20v-3M14 20v-3M7 10H4M7 14H4M20 10h-3M20 14h-3",
  popOut: "M14 4h6v6M20 4l-8 8M18 14v6H4V6h6",
  layers: "M12 4l8 4-8 4-8-4zM4 12l8 4 8-4M4 16l8 4 8-4",
  plug: "M12 3v8M7 6.500a8 8 0 1 0 10 0",
  bulb: "M9 18h6M10 21h4M8.500 15a6 6 0 1 1 7 0c-.7.600-1 1.500-1 3h-5c0-1.500-.300-2.400-1-3z",
  heat: "M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0zM12 10v6",
  link: "M10 14l4-4M9 11l-3 3a3.500 3.500 0 0 0 5 5l3-3M15 13l3-3a3.500 3.500 0 0 0-5-5l-3 3",
  disk: "M4 7h16v10H4zM7 14h5M16.500 14h.01",
  picture: "M4 5h16v14H4zM4 16l5-5 4 4 2.500-2.500L20 17M15 9h.01",
  chart: "M4 20h16M7 17v-5M12 17V6M17 17v-8",
  table: "M4 5h16v14H4zM4 10h16M4 14.500h16M10 5v14",
  close: "M6 6l12 12M18 6L6 18",
} as const;

export type IconName = keyof typeof paths;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} fill={name === "stop" ? "currentColor" : "none"} />
    </svg>
  );
}
