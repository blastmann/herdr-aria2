import { manage } from "./actions.js";
export function bytes(n) {
  let i = 0;
  while (n >= 1000 && i < 4) {
    n /= 1000;
    i++;
  }
  return (
    n.toFixed(i === 0 || n >= 100 ? 0 : n >= 10 ? 1 : 2) +
    " " +
    ["B", "KB", "MB", "GB", "TB"][i]
  );
}
export function eta(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "--:--";
  sec = Math.ceil(sec);
  return [Math.floor(sec / 3600), Math.floor(sec / 60) % 60, sec % 60]
    .slice(sec >= 3600 ? 0 : 1)
    .map((x) => String(x).padStart(2, "0"))
    .join(":");
}
export function task(t) {
  const total = +t.totalLength || 0,
    done = +t.completedLength || 0,
    speed = +t.downloadSpeed || 0;
  const name =
    t.bittorrent?.info?.name ||
    t.files?.[0]?.path?.split(/[\\/]/).pop() ||
    t.gid;
  return {
    gid: t.gid,
    name: name.replace(/[\x00-\x1f]/g, " "),
    status: t.status,
    code: t.errorCode,
    total,
    done,
    speed,
    pct: total
      ? Math.min(100, Math.floor((100 * done) / total))
      : t.status === "complete"
        ? 100
        : null,
    time: speed && total ? eta((total - done) / speed) : "--:--",
  };
}
export async function snapshot(cfg) {
  const { ms, writable, trash, rows } = await manage(cfg, "snapshot", null);
  Object.assign(cfg, { ms, writable, trash });
  const [stats, active, waiting, history, ver] = rows;
  return {
    down: +stats.downloadSpeed,
    up: +stats.uploadSpeed,
    version: ver.version,
    waiting: +stats.numWaiting,
    stopped: +stats.numStopped,
    groups: [
      active,
      waiting,
      history.filter((t) => t.status === "complete"),
      history.filter((t) => t.status === "error"),
    ].map((rows) => rows.map(task)),
  };
}
export function samples(history, now, count) {
  const bins = Array.from({ length: count }, () => [0, 0]);
  for (const [ts, d, u] of history) {
    const n = count - 1 - Math.floor(((now - ts) * count) / 300000);
    if (bins[n]) bins[n] = [Math.max(bins[n][0], d), Math.max(bins[n][1], u)];
  }
  return bins;
}
