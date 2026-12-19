import { exec, appHome, readTextFile } from "herdr";

export async function manage(cfg, op, arg) {
  if (
    !cfg?.machine ||
    cfg.demo ||
    (op !== "snapshot" && cfg.readOnly !== false)
  )
    throw Error("Action: Read-only connection");
  const dir = appHome() + "/mods/herdr-aria2/";
  let response;
  if (op === "torrent") {
    if (!cfg.sshAlias) throw Error("Action: Set sshAlias for torrent upload");
    response = await exec(
      cfg.localPython || "python3",
      [dir + "upload.py", cfg.sshAlias, arg],
      { timeout: 45000 },
    );
  } else {
    const script = await readTextFile(dir + "manage.py");
    response = await exec(
      "python3",
      ["-c", script, JSON.stringify([op, arg])],
      { on: cfg.machine, timeout: 20000 },
    );
  }
  if (response.code !== 0) throw Error("RPC unavailable");
  const reply = JSON.parse(response.stdout);
  if (reply.error) throw Error("Action: " + reply.error);
  return reply.result;
}
