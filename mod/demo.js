import { task } from "./rpc.js";
export function demo(now) {
  const row = (name, total, pct, speed, status = "active") =>
    task({
      gid: name,
      status,
      totalLength: total * 1e6,
      completedLength: total * 1e4 * pct,
      downloadSpeed: speed * 1e6,
      files: [{ path: name }],
    });
  return {
    data: {
      down: 48600000,
      up: 2400000,
      version: "1.37.0",
      waiting: 2,
      stopped: 9,
      groups: [
        [
          row("ubuntu-24.04.iso", 6000, 78, 32),
          row("BigBuckBunny_4K.mkv", 4000, 45, 12.6),
          row("debian-13-netinst.iso", 800, 16, 4),
        ],
        ["Fedora.iso", "archive.zip"].map((n) => row(n, 800, 0, 0, "waiting")),
        Array.from({ length: 8 }, (_, i) =>
          row("part-0" + (i + 1) + ".zip", 500, 100, 0, "complete"),
        ),
        [row("images.tar", 100, 12, 0, "error")],
      ],
    },
    history: Array.from({ length: 150 }, (_, i) => [
      now - (149 - i) * 2000,
      (9 + i * 0.27 + 3 * Math.sin(i / 5) + 2 * Math.cos(i * 2.3)) * 1e6,
      (1.2 + i / 125) * 1e6,
    ]),
  };
}

export function demoBin() {
  return {
    items: [
      {
        files: ["Fedora-Workstation-Live.iso"],
        date: "2026-04-18  14:32",
        size: 2460000000,
        count: 1,
      },
      {
        files: ["maps/terrain.tif", "maps/preview.png", "maps/notes.txt"],
        date: "2026-04-17  09:15",
        size: 812000000,
        count: 3,
      },
      {
        files: ["debian-13-netinst.iso"],
        date: "2026-04-15  18:40",
        size: 800000000,
        count: 1,
      },
      {
        files: ["archive.zip"],
        date: "2026-04-13  12:08",
        size: 132000000,
        count: 1,
      },
    ],
  };
}
