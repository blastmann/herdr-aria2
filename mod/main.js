import { manage } from "./actions.js";
import { View, div } from "gpui-kit";
import {
  v_flex,
  h_flex,
  Textarea,
  TextareaState,
  ScrollHandle,
} from "gpui-base";
import {
  appHome,
  pickFiles,
  checking,
  nextCommand,
  readTextFile,
  settings,
  window,
  run,
} from "herdr";
import { snapshot, samples, bytes } from "./rpc.js";
import { demo, demoBin } from "./demo.js";

const entries = (n) => n + (n === 1 ? " entry" : " entries");
const filesLabel = (n) => n + (n === 1 ? " file" : " files");
const ink = "#0c0c16",
  fg = "#f2efff",
  dim = "#abb2ca",
  violet = "#ce91ff",
  amber = "#ffc282",
  line = "#303042",
  red = "#ff877b";
const txt = (s, c = fg, n = 13) =>
  div().text_size(n).text_color(c).child(String(s));
const row = () => h_flex().items_center().justify_between();
const btn = (id, label, fn, c = violet) =>
  txt(label, c, 12)
    .id(id)
    .cursor_pointer()
    .py(4)
    .px(3)
    .hover((s) => s.bg("#302342"))
    .on_click((_, cx) => fn(cx));
const rate = (n) =>
  n > 0 && n < 1000
    ? n + " B/s"
    : n > 0 && n < 1e6
      ? (n / 1000).toFixed(1) + " KB/s"
      : (n / 1e6).toFixed(1) + " MB/s";
const logo = () =>
  v_flex()
    .gap(1)
    .children(
      [
        "11000011",
        "00111100",
        "00011000",
        "11000011",
        "00111100",
        "00011000",
      ].map((p) =>
        h_flex().children(
          [...p].map((b) =>
            div()
              .w(3)
              .h(2)
              .bg(b === "1" ? violet : ink),
          ),
        ),
      ),
    );
const tabs = ["Active", "Queued", "Done", "Failed"];

function graph(history, width, now) {
  const count = Math.min(150, Math.max(32, Math.floor((width - 92) / 5)));
  const bins = samples(history, now, count);
  const peak = Math.max(...bins.map(([d, u]) => d + u)),
    unit = peak >= 1e6 ? 1e6 : peak >= 1000 ? 1000 : 1;
  const top = 2 ** Math.ceil(Math.log2(Math.max(1, peak / unit)));
  const scale = 132 / (top * unit);
  const axis = v_flex()
    .w(74)
    .h(144)
    .justify_between()
    .children(
      [8, 7, 6, 5, 4, 3, 2, 1, 0].map((i) =>
        txt(
          i
            ? Number(((top * i) / 8).toFixed(2)) +
                (unit === 1e6 ? " MB/s" : unit === 1000 ? " KB/s" : " B/s")
            : "0",
          dim,
          10,
        ),
      ),
    );
  const grid = v_flex()
    .absolute()
    .top(0)
    .left(0)
    .w_full()
    .h(133)
    .justify_between()
    .children(Array.from({ length: 9 }, () => div().h(1).bg("#232335")));
  return h_flex()
    .child(axis)
    .child(
      v_flex()
        .flex_1()
        .min_w(0)
        .pt(6)
        .gap(6)
        .child(
          h_flex()
            .h(133)
            .relative()
            .items_end()
            .gap(1)
            .child(grid)
            .children(
              bins.map(([d, u]) =>
                v_flex()
                  .flex_1()
                  .min_w(0)
                  .child(
                    v_flex()
                      .h(d ? Math.max(1, d * scale) : 0)
                      .children(
                        d
                          ? [
                              "#daacff",
                              "#ca91fd",
                              "#bb80fa",
                              "#ac70f4",
                              "#9a5aec",
                              "#8c4be1",
                              "#7e3cd6",
                              "#7130cc",
                              "#6026ba",
                              "#502195",
                            ].map((color) => div().flex_1().bg(color))
                          : [],
                      ),
                  )
                  .child(
                    div()
                      .bg(amber)
                      .h(u ? Math.max(1, u * scale) : 0),
                  ),
              ),
            ),
        )
        .child(
          row().children(
            ["−5m", "−4m", "−3m", "−2m", "−1m", "now"].map((s) =>
              txt(s, dim, 10),
            ),
          ),
        ),
    );
}
export default class VioletPulse extends View {
  init(_, cx) {
    this.width = 520;
    this.tab = 0;
    this.index = 0;
    this.history = [];
    this.now = Date.now();
    this.handle = cx.focus_handle();
    this.scroll = ScrollHandle.new();
    this.files = [];
    this.input = TextareaState.new({
      rows: 3,
      placeholder: "Paste links here",
    });

    if (checking()) {
      this.preview();
      /* CHECK_VIEW */ return;
    }
    cx.spawn(async (c) => {
      for (;;) {
        const cmd = await nextCommand();
        if (cmd === "add" || cmd === "remove") this.open(cmd, c);
        if (cmd === "cancel") this.dismiss(c);
        if (cmd === "focus") this.handle.focus();
        if (cmd === "bin") this.binOpen(c);
        if (cmd === "refresh") this.refresh(c, true);
        const tab = tabs.findIndex((label) => label.toLowerCase() === cmd);
        if (tab >= 0) this.select(tab, 0, c);
      }
    });
    cx.timer.every(3600000, (c) => this.autoBin(c));
    cx.timer.every(2000, (c) => {
      if (window()?.visible && !this.demo) this.refresh(c);
    });
    this.refresh(cx);
  }
  preview() {
    Object.assign(this, demo(this.now));
    this.demo = true;
  }
  list() {
    return this.data?.groups[this.tab] || [];
  }
  refresh(cx, manual = false) {
    if (this.busy || this.demo) return;
    this.busy = true;
    cx.spawn(async (c) => {
      try {
        const raw = await readTextFile(appHome() + "/herdr-aria2.json");
        if (!raw) {
          this.preview();
          return;
        }
        const cfg = JSON.parse(raw);
        if (cfg.demo) {
          this.preview();
          return;
        }
        if (typeof cfg.machine !== "string" || !cfg.machine.trim())
          throw Error("Invalid RPC configuration");
        const data = await snapshot(cfg);
        const id = this.list()[this.index]?.gid;
        this.cfg = cfg;
        this.now = Date.now();
        this.ms = cfg.ms;
        this.data = data;
        this.error = "";
        if (manual) this.lastManual = this.now;
        const pos = this.list().findIndex((t) => t.gid === id);
        this.index =
          pos >= 0
            ? pos
            : Math.max(0, Math.min(this.index, this.list().length - 1));
        this.history = this.history.filter((h) => this.now - h[0] < 300000);
        this.history.push([this.now, data.down, data.up]);
      } catch (e) {
        this.error = /^(RPC |HTTP |Check RPC |Run install|Invalid RPC)/.test(
          e.message,
        )
          ? e.message
          : "Check connection or configuration";
      } finally {
        this.busy = false;
        c.notify();
      }
    });
  }
  ready() {
    return (
      !this.demo &&
      !this.error &&
      this.cfg?.readOnly === false &&
      this.cfg?.writable &&
      !this.sending
    );
  }
  open(mode, c) {
    if (this.mode) return;
    if (!this.ready()) {
      this.note = "Controls unavailable · check write access";
      c.notify();
      return;
    }
    const task = this.list()[this.index];
    if (mode !== "add" && !task) return;
    this.pending = task;
    this.target = this.cfg.machine;
    this.completed = mode === "clear" ? this.list().map((t) => t.gid) : [];
    this.mode = mode;
    this.note = "";
    if (mode === "add")
      c.timer.after(70, () => {
        if (this.mode === "add") this.input.focus();
      });
    c.notify();
  }
  dismiss(c) {
    if (this.sending) return;
    this.mode = "";
    this.note = "";
    this.input.blur();
    this.handle.focus();
    c.notify();
  }
  perform(c, fn) {
    if (!this.ready()) {
      this.note = "Controls unavailable · check write access";
      c.notify();
      return;
    }
    this.sending = true;
    this.note = "Working…";
    c.notify();
    c.spawn(async (ctx) => {
      try {
        const message = await fn();
        this.mode = "";
        this.input.blur();
        this.handle.focus();
        this.note = message;
      } catch (e) {
        this.note = e.message?.startsWith("Action: ")
          ? e.message.slice(8)
          : "Check queue before retrying";
      } finally {
        this.sending = false;
        this.refresh(ctx);
        ctx.notify();
      }
    });
  }
  submit(c, op) {
    const t = this.pending;
    if (!t || !this.mode || op !== this.mode) return;
    if (this.target !== this.cfg.machine) {
      this.dismiss(c);
      return;
    }
    const arg = op === "clear" ? this.completed : [t.gid, t.status];
    this.perform(c, () => manage(this.cfg, op, arg));
  }
  pick(c) {
    if (this.sending || this.picking) return;
    this.picking = true;
    c.spawn(async (ctx) => {
      try {
        const paths = await pickFiles({
          prompt: "Select .torrent files",
          multiple: true,
        });
        if (paths && this.mode === "add") {
          if (paths.some((p) => !p.toLowerCase().endsWith(".torrent")))
            this.note = "Choose .torrent files only";
          else {
            this.files = [...new Set([...this.files, ...paths])];
            this.note = "";
          }
        }
      } catch {
        this.note = "File picker unavailable";
      } finally {
        this.picking = false;
        ctx.notify();
      }
    });
  }
  add(c) {
    if (this.mode !== "add" || this.picking) return;
    if (this.target !== this.cfg.machine) {
      this.dismiss(c);
      return;
    }
    const links = [
      ...new Set(this.input.value().trim().split(/\s+/).filter(Boolean)),
    ];
    const jobs = [
      ...links.map((s) => ["link", s]),
      ...this.files.map((p) => ["torrent", p]),
    ];
    if (
      !jobs.length ||
      jobs.length > 50 ||
      links.some(
        (s) => s.length > 8192 || !/^(https?:\/\/[^/]+|magnet:\?)/i.test(s),
      )
    ) {
      this.note = "Use 1–50 HTTP(S), magnet links or torrents";
      c.notify();
      return;
    }
    this.perform(c, async () => {
      const failed = [];
      const cfg = this.cfg;
      for (const [op, arg] of jobs) {
        try {
          await manage(cfg, op, arg);
        } catch {
          failed.push([op, arg]);
        }
      }
      this.input.set_value(
        failed
          .filter((j) => j[0] === "link")
          .map((j) => j[1])
          .join("\n"),
      );
      this.files = failed.filter((j) => j[0] === "torrent").map((j) => j[1]);
      if (failed.length)
        throw Error(
          "Action: Added " +
            (jobs.length - failed.length) +
            "/" +
            jobs.length +
            " · check queue before retry",
        );
      return (
        "Added " + jobs.length + " download" + (jobs.length === 1 ? "" : "s")
      );
    });
  }
  select(tab, i, c) {
    if (this.mode || this.sending) return;
    this.tab = tab;
    this.index = Math.max(0, Math.min(i, this.list().length - 1));
    this.handle.focus();
    this.scroll.scroll_to_item(this.index);
    this.note = "";
    c.notify();
  }
  key(k, c) {
    if (this.mode === "bin") {
      if (k === "escape" || k === "b") this.binBack(c);
      if (k === "r" && !this.confirmBin) this.binRequest(c);
      c.stop_propagation();
      return;
    }
    if (!this.mode && k === "b") {
      this.binOpen(c);
      c.stop_propagation();
      return;
    }
    if (k === "escape") {
      if (this.mode || this.note) this.dismiss(c);
      else run("pane.go", { direction: "left" });
      c.stop_propagation();
      return;
    }
    if (this.mode || this.sending) return;
    const t = this.list()[this.index];
    if (["j", "down", "k", "up"].includes(k))
      this.select(
        this.tab,
        this.index + (["j", "down"].includes(k) ? 1 : -1),
        c,
      );
    else if (["h", "left", "l", "right"].includes(k))
      this.select((this.tab + (["h", "left"].includes(k) ? 3 : 1)) % 4, 0, c);
    else if (["?", "shift-/", "/"].includes(k)) this.mode = "help";
    else if (k === "r") this.refresh(c, true);
    else if (k === "a") this.open("add", c);
    else if (k === "d" && t) this.open("remove", c);
    else if (k === "c" && this.tab === 2 && t) this.open("clear", c);
    else if (k === "t" && this.tab === 3 && t) this.open("retry", c);
    else if (k === "p" && t && this.tab < 2)
      this.perform(c, async () => {
        await manage(
          this.cfg,
          t.status === "paused" ? "unpause" : "pause",
          t.gid,
        );
        return t.status === "paused" ? "Resumed" : "Paused";
      });
    else return;
    c.stop_propagation();
    c.notify();
  }
  binRequest(c, action = "bin-list", arg = null) {
    if (this.demo) {
      this.binData = demoBin();
      this.confirmBin = null;
      this.binNote = "DEMO · Sample files only";
      c.notify();
      return;
    }
    if (this.binBusy) return;
    if (!this.ready() || !this.cfg.trash || this.binTarget !== this.binKey()) {
      this.confirmBin = null;
      this.binData = null;
      this.binNote = "Connection changed · reopen the bin";
      c.notify();
      return;
    }
    const cfg = this.cfg;
    this.binBusy = true;
    this.binNote = "Working…";
    this.confirmBin = null;
    c.notify();
    c.spawn(async (ctx) => {
      try {
        const n =
          action === "bin-list"
            ? 0
            : await manage(cfg, action, { scope: cfg.trash, value: arg });
        this.binData = await manage(cfg, "bin-list", { scope: cfg.trash });
        this.binNote =
          action === "bin-list"
            ? ""
            : action === "bin-restore"
              ? "Files restored · task not restarted"
              : "Deleted " + entries(n);
      } catch (e) {
        this.binData = null;
        this.binNote = e.message?.startsWith("Action: ")
          ? e.message.slice(8)
          : "Check connection and refresh";
      } finally {
        this.binBusy = false;
        ctx.notify();
      }
    });
  }
  binKey() {
    return JSON.stringify(["trash-week", this.cfg?.machine, this.cfg?.trash]);
  }
  binOpen(c) {
    if (this.mode || this.binBusy) return;
    if (!this.demo && (!this.ready() || !this.cfg.trash)) {
      this.note = "Bin requires writes, allowTrash and downloadRoot";
      c.notify();
      return;
    }
    this.binTarget = this.binKey();
    this.mode = "bin";
    this.binData = null;
    this.confirmBin = null;
    this.handle.focus();
    this.binRequest(c);
  }
  binBack(c) {
    if (this.binBusy) return;
    if (this.confirmBin) this.confirmBin = null;
    else this.dismiss(c);
    c.notify();
  }
  askBin(c, op, item) {
    if (this.binBusy || this.confirmBin || !this.binData) return;
    this.confirmBin = { op, item };
    c.notify();
  }
  autoBin(c) {
    if (
      this.demo ||
      !this.ready() ||
      !this.cfg.trash ||
      this.mode ||
      this.binBusy ||
      localStorage.getItem(this.binKey()) !== "on"
    )
      return;
    this.binBusy = true;
    c.spawn(async (ctx) => {
      try {
        const count = await manage(this.cfg, "bin-expire", {
          scope: this.cfg.trash,
        });
        if (count) this.note = "Auto-cleaned " + entries(count);
      } catch {
        this.note = "Trash cleanup failed · check [b] Bin";
      } finally {
        this.binBusy = false;
        ctx.notify();
      }
    });
  }
  binView(root) {
    const data = this.binData,
      items = data?.items || [],
      total = items.reduce((sum, i) => sum + i.size, 0);
    const auto = localStorage.getItem(this.binKey()) === "on";
    const top = v_flex()
      .px(12)
      .py(12)
      .gap(9)
      .flex_shrink_0()
      .child(
        row()
          .child(txt("Recycle bin", violet, 19).font_semibold())
          .child(btn("back", "Esc · Back", (c) => this.binBack(c))),
      )
      .child(
        row()
          .child(
            txt(
              data ? entries(items.length) + "  /  " + bytes(total) : "—",
              fg,
              13,
            ),
          )
          .child(btn("reload", "[r] Refresh", (c) => this.binRequest(c))),
      );
    if (data?.skipped)
      top.child(txt(data.skipped + " unsafe entries excluded", amber, 12));
    if (this.binNote) top.child(txt(this.binNote, amber, 12));
    root.child(top);
    if (this.confirmBin) {
      const { op, item } = this.confirmBin;
      const labels = {
        "bin-delete": "Delete forever",
        "bin-restore": "Restore files",
        "bin-empty": "Empty bin",
        enable: "Enable 7-day cleanup",
      };
      const prompt =
        op === "enable"
          ? "Permanently delete entries older than 7 days, including existing ones?"
          : op === "bin-empty"
            ? "Permanently delete all " +
              items.length +
              " listed entries (" +
              bytes(total) +
              ")?"
            : op === "bin-restore"
              ? "Restore to the original paths? Existing files will not be overwritten."
              : "Permanently delete " +
                filesLabel(item.count) +
                " (" +
                bytes(item.size) +
                ")? This cannot be undone.";
      const panel = v_flex()
        .bg("#21192e")
        .px(12)
        .py(12)
        .gap(8)
        .child(txt(prompt, op === "bin-restore" ? fg : amber, 13))
        .child(
          row()
            .child(btn("cancel-bin", "Cancel", (c) => this.binBack(c), dim))
            .child(
              btn(
                "accept-bin",
                labels[op],
                (c) => {
                  if (this.demo) {
                    this.binBack(c);
                    return;
                  }
                  if (this.binTarget !== this.binKey() || !this.ready()) {
                    this.binBack(c);
                    return;
                  }
                  if (op === "enable") {
                    localStorage.setItem(this.binTarget, "on");
                    this.confirmBin = null;
                    this.binNote = "Enabled · checked hourly while running";
                    c.notify();
                  } else this.binRequest(c, op, item?.version || data.snapshot);
                },
                op === "bin-restore" ? violet : red,
              ),
            ),
        );
      root.child(panel);
      return root.child(
        v_flex()
          .id("review-files")
          .flex_1()
          .min_h(0)
          .overflow_y_scrollbar()
          .p(12)
          .gap(5)
          .children(
            (item?.files || items.map((i) => i.files[0] || i.key)).map((path) =>
              txt(path, dim, 12).flex_shrink_0(),
            ),
          ),
      );
    }
    root.child(
      v_flex()
        .id("bin-items")
        .flex_1()
        .min_h(0)
        .overflow_y_scrollbar()
        .gap(2)
        .children(
          items.map((item, i) =>
            v_flex()
              .bg("#191528")
              .px(12)
              .py(9)
              .gap(5)
              .flex_shrink_0()
              .child(txt(item.files[0] || "Empty folder", fg, 13).truncate())
              .child(
                row()
                  .child(txt(item.date, dim, 11))
                  .child(
                    txt(
                      filesLabel(item.count) + " · " + bytes(item.size),
                      dim,
                      11,
                    ),
                  ),
              )
              .child(
                row()
                  .child(
                    btn("undo" + i, "Restore…", (c) =>
                      this.askBin(c, "bin-restore", item),
                    ),
                  )
                  .child(
                    btn(
                      "purge" + i,
                      "Delete…",
                      (c) => this.askBin(c, "bin-delete", item),
                      red,
                    ),
                  ),
              ),
          ),
        ),
    );
    if (data && !items.length)
      root.child(txt("Recycle bin is empty", dim, 13).p(12));
    const footer = row()
      .px(10)
      .py(8)
      .bg("#161521")
      .child(
        btn(
          "auto-bin",
          "Auto · " + (auto ? "7 days" : "Off"),
          (c) => {
            if (this.binBusy) return;
            if (this.demo) return;
            if (auto) {
              localStorage.setItem(this.binTarget, "off");
              this.binNote = "Auto-cleanup disabled";
              c.notify();
            } else this.askBin(c, "enable");
          },
          auto ? amber : dim,
        ),
      );
    if (items.length)
      footer.child(
        btn("empty-bin", "Empty bin…", (c) => this.askBin(c, "bin-empty"), red),
      );
    return root.child(footer);
  }

  controls() {
    const box = v_flex().px(14).py(8).gap(7).bg("#191528").flex_shrink_0();
    const cancel = btn("cancel", "Esc · Cancel", (c) => this.dismiss(c), dim);
    if (this.mode === "add") {
      const names = this.files.map((p) => p.split(/[\\/]/).pop()).join(", ");
      box
        .child(
          row()
            .child(txt("HTTP(S) / Magnet · one per line", fg, 12))
            .child(cancel),
        )
        .child(
          Textarea.new(this.input)
            .h(76)
            .px(6)
            .text_size(13)
            .text_color(fg)
            .bg(ink),
        );
      if (names)
        box.child(
          row()
            .child(txt(names, dim, 11).flex_1().min_w(0).truncate())
            .child(
              btn("reset", "Clear files", (c) => {
                if (!this.sending) {
                  this.files = [];
                  c.notify();
                }
              }),
            ),
        );
      return box.child(
        row()
          .child(
            btn("torrent", "+ .torrent  (" + this.files.length + ")", (c) =>
              this.pick(c),
            ),
          )
          .child(
            btn("submit", this.sending ? "Adding…" : "Add downloads", (c) =>
              this.add(c),
            ),
          ),
      );
    }
    if (this.mode === "help")
      return box
        .child(txt("h/l tabs   j/k move   a add   p pause/resume", dim, 12))
        .child(
          txt("b bin · d remove · c clear Done · t retry · r refresh", dim, 12),
        )
        .child(cancel);
    const mode = this.mode;
    box.child(
      txt(
        mode === "clear"
          ? "Clear " + this.completed.length + " listed Done records?"
          : this.pending.name,
        fg,
        13,
      ).truncate(),
    );
    if (mode === "remove") {
      box.child(txt("Remove task or record · keep files by default", dim, 12));
      return box.child(
        row()
          .child(cancel)
          .child(
            btn("keep", "Keep files", (c) => this.submit(c, "remove"), amber),
          )
          .child(
            this.cfg?.trash || this.demo
              ? btn(
                  "files",
                  "Trash files…",
                  (c) => {
                    if (!this.sending) {
                      this.mode = "trash";
                      c.notify();
                    }
                  },
                  red,
                )
              : div(),
          ),
      );
    }
    const [message, label] =
      mode === "retry"
        ? ["Requeue from original source · keep failure record", "Retry"]
        : mode === "clear"
          ? ["Downloaded files will stay on disk", "Clear records"]
          : ["Remove task and move files into .herdr-trash-*", "Confirm trash"];
    return box.child(txt(message, mode === "trash" ? amber : dim, 12)).child(
      row()
        .child(cancel)
        .child(
          btn(
            "confirm",
            label,
            (c) => this.submit(c, mode),
            mode === "retry" ? violet : red,
          ),
        ),
    );
  }

  entry(t, i) {
    const selected = this.index === i,
      color = this.tab === 3 ? red : t.status === "paused" ? amber : violet;
    const segments = Math.max(
      16,
      Math.min(48, Math.floor((this.width - 64) / 10)),
    );
    const summary =
      t.status === "active"
        ? rate(t.speed)
        : t.status === "error"
          ? "error " + (t.code || "")
          : t.status;
    return h_flex()
      .id("task-" + t.gid)
      .flex_shrink_0()
      .bg(selected ? "#2b203f" : ink)
      .hover((s) => s.bg("#241e33"))
      .on_click((_, c) => this.select(this.tab, i, c))
      .child(
        div()
          .w(3)
          .h_full()
          .bg(selected ? color : ink),
      )
      .child(
        v_flex()
          .flex_1()
          .min_w(0)
          .px(11)
          .py(10)
          .gap(6)
          .child(
            row()
              .gap(8)
              .child(txt(selected ? "›" : " ", color))
              .child(txt(t.name, fg, 14).flex_1().min_w(0).truncate())
              .child(
                txt(t.pct == null ? "—" : t.pct + "%", fg, 15).font_semibold(),
              ),
          )
          .child(
            h_flex()
              .gap(2)
              .children(
                Array.from({ length: segments }, (_, n) =>
                  div()
                    .h(10)
                    .flex_1()
                    .bg(
                      n < Math.round((segments * t.pct) / 100)
                        ? color
                        : "#373648",
                    ),
                ),
              ),
          )
          .child(
            row()
              .child(txt(bytes(t.done) + " / " + bytes(t.total), dim, 11))
              .child(txt(summary, this.tab === 3 ? red : fg, 11))
              .child(txt(t.time, dim, 11)),
          ),
      );
  }
  render(cx) {
    const data = this.data,
      online = data && !this.error,
      small = this.width < 445;
    const speed = (n, c, arrow) =>
      h_flex()
        .items_center()
        .gap(4)
        .child(
          txt(
            arrow + " " + (online ? rate(n).split(" ")[0] : "—"),
            c,
            small ? 20 : 28,
          ).font_semibold(),
        )
        .child(
          txt(online ? rate(n).split(" ")[1] : "MB/s", c, small ? 11 : 15),
        );
    const root = v_flex()
      .id("pulse")
      .size_full()
      .min_w(0)
      .overflow_hidden()
      .bg(ink)
      .font_family(settings().font_family || "JetBrains Mono")
      .text_color(fg)
      .track_focus(this.handle)
      .on_key_down((e, c) => this.key(e.keystroke, c))
      .on_size_change((s, c) => {
        const w = Math.round(s.width);
        if (w > 0 && w !== this.width) {
          this.width = w;
          c.notify();
        }
      })
      .on_mouse_down("left", () => {
        if (this.mode !== "add") this.handle.focus();
      });
    if (this.mode === "bin") return this.binView(root);
    const head = v_flex()
      .px(14)
      .py(12)
      .gap(10)
      .flex_shrink_0()
      .child(
        row()
          .child(
            h_flex()
              .gap(9)
              .items_center()
              .child(logo())
              .child(txt("aria2", fg, 21).font_semibold()),
          )
          .child(
            btn("bin-top", small ? "Bin" : "[b] Bin", (c) => this.binOpen(c)),
          )
          .child(btn("add-top", "+ Add", (c) => this.key("a", c)))
          .child(
            txt(
              this.demo
                ? "●  DEMO"
                : online
                  ? this.cfg.readOnly === false && this.cfg.writable
                    ? "●  LIVE"
                    : "●  READ ONLY"
                  : this.error
                    ? "●  OFFLINE"
                    : "○  CONNECTING",
              this.error ? red : this.demo ? amber : violet,
              12,
            ),
          ),
      )
      .child(
        row()
          .child(speed(data?.down, violet, "↓"))
          .child(speed(data?.up, amber, "↑")),
      )
      .child(graph(this.history, this.width, this.now))
      .child(
        row().children(
          tabs.map((name, i) =>
            v_flex()
              .child(
                btn(
                  "tab" + i,
                  name +
                    " " +
                    (online
                      ? i === 1
                        ? data.waiting
                        : data.groups[i].length
                      : "–"),
                  (c) => this.select(i, 0, c),
                  this.tab === i
                    ? violet
                    : i === 3 && data?.groups[3].length
                      ? red
                      : dim,
                ),
              )
              .child(
                div()
                  .h(2)
                  .bg(this.tab === i ? violet : line),
              ),
          ),
        ),
      );
    root.child(head);
    if (this.error)
      root.child(txt(this.error + " · [r] Retry", red, 12).px(14));
    if (this.mode) root.child(this.controls());
    if (this.note) root.child(txt(this.note, amber, 12).px(12));
    if (
      data &&
      ((this.tab === 1 && data.waiting > 100) ||
        (this.tab > 1 && data.stopped > 100))
    )
      root.child(
        txt(
          this.tab === 1 ? "First 100 queued" : "Last 100 stopped tasks",
          dim,
          11,
        ).px(14),
      );
    root.child(
      v_flex()
        .id("tasks")
        .flex_1()
        .min_h(0)
        .overflow_y_scrollbar()
        .track_scroll(this.scroll)
        .children(
          online
            ? this.list().length
              ? this.list().map((t, i) => this.entry(t, i))
              : [txt("No tasks", dim).p(16)]
            : [],
        ),
    );
    const resume = this.list()[this.index]?.status === "paused";
    const keys = [
      ["j", "[j/k] Move"],
      ["r", "[r] Refresh"],
    ];
    if (this.list().length) {
      keys.push(
        this.tab < 2
          ? ["p", resume ? "[p] Resume" : "[p] Pause"]
          : this.tab === 2
            ? ["c", "[c] Clear Done"]
            : ["t", "[t] Retry"],
      );
      keys.push(["d", "[d] Remove"]);
    }
    keys.push(["?", "[?] Help"]);
    if (!this.mode)
      root.child(div().h(1).bg(line)).child(
        row()
          .px(10)
          .py(6)
          .children(
            keys.map(([key, label]) =>
              btn(
                "key" + key,
                small ? label.replace(/^\[.*?\] /, "") : label,
                (c) => this.key(key, c),
                key === "d" ? red : violet,
              ),
            ),
          ),
      );
    return root.child(
      row()
        .bg("#161521")
        .px(12)
        .py(6)
        .child(txt("aria2c " + (data?.version || "—"), dim, 11))
        .child(
          txt(
            this.demo
              ? "PREVIEW · SAMPLE DATA"
              : online
                ? (this.lastManual === this.now ? "Refreshed    " : "") +
                  "RPC  " +
                  this.ms +
                  " ms    ↻ 2s"
                : "RPC  —",
            dim,
            11,
          ),
        ),
    );
  }
}
