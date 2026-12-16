// Draws events. Everything goes through text nodes: what employees and models write is never read as HTML.

const ACTIONS = {
  ask_clock_out: "Ask when they left",
  ask_missing_day: "Ask about a day without a clock-in",
  ask_long_day: "Ask about a very long day",
  talk_about_hours: "Talk about their hours",
  review_note: "Review their note",
  approve_absence: "Approve the request",
  reject_absence: "Reject the request",
};

const TOOLS = {
  get_team_overview: () => "Checked who is in right now",
  find_incomplete_days: (a) => `Looked for days without a clock-in or a clock-out${about(a)}`,
  get_hours_summary: (a) => `Added up the hours${about(a)}`,
  get_person_days: (a) => `Went through the days of ${a.person}`,
  list_absences: (a) => `Looked up absences and requests${about(a)}`,
  propose_action: (a) => `Proposed: ${(ACTIONS[a.action] ?? a.action).toLowerCase()}, ${a.person}`,
};
const GROUPS = {
  get_person_days: (n) => `Went through the days of ${n} people, one by one`,
  propose_action: (n) => `Recorded ${n} proposals, each checked against the data`,
};

const STAMPS = { done: "Approved", turned_down: "Turned down", failed: "Not done" };
const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });

function about({ person, workplace }) {
  if (person) return ` of ${person}`;
  return workplace ? ` at ${workplace}` : "";
}

/** Creates an element with attributes and children. Strings become text. */
export function make(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (value === true) element.setAttribute(name, "");
    else if (value !== false && value != null) element.setAttribute(name, value);
  }
  element.append(...children.flat().filter((child) => child != null && child !== false));
  return element;
}

/** Splits a text so that the codes of people stand out. Only used when showing what the model sees. */
function withCodes(text, raw) {
  if (!raw) return [text];
  return text.split(/\b([EN]\d+)\b/).map((part, index) => (index % 2 ? make("code", { class: "who" }, part) : part));
}

/** Writes **bold** and the codes of people. */
function inline(text, raw) {
  return text.split(/\*\*(.+?)\*\*/).flatMap((part, index) =>
    index % 2 ? make("strong", {}, withCodes(part, raw)) : withCodes(part, raw),
  );
}

/** Writes the little Markdown that the model uses: paragraphs, lists and bold. */
export function prose(text, raw = false) {
  const blocks = [];
  for (const indented of text.split("\n").filter((each) => each.trim())) {
    const line = indented.trim();
    const isNested = /^\s{2,}/.test(indented);
    const item = line.match(/^(?:([-*•])|\d+[.)])\s+(.*)$/);
    const heading = line.match(/^#+\s+(.*)$/);
    if (!item) {
      blocks.push(make("p", {}, heading ? make("strong", {}, inline(heading[1], raw)) : inline(line, raw)));
      continue;
    }
    const tag = item[1] ? "ul" : "ol";
    const parent = isNested && blocks.at(-1)?.matches("ul, ol") ? blocks.at(-1).lastElementChild : null;
    if (parent) {
      if (parent.lastElementChild?.localName !== tag) parent.append(make(tag));
      parent.lastElementChild.append(make("li", {}, inline(item[2], raw)));
      continue;
    }
    if (blocks.at(-1)?.localName !== tag) blocks.push(make(tag));
    blocks.at(-1).append(make("li", {}, inline(item[2], raw)));
  }
  return blocks;
}

const words = (name) => name.replaceAll("_", " ");
const plain = (value) => (Array.isArray(value) ? value.join(", ") : value === true ? "yes" : String(value ?? ""));

/** Draws what a tool returned: tables for lists of rows, and pairs for everything else. */
function result(event, raw) {
  const text = raw ? event.sent : event.text;
  let data;
  try {
    data = JSON.parse(text);
  } catch {
    return [make("p", {}, withCodes(text, raw))];
  }
  if (data.rows) data = { result: data };
  const pairs = [];
  const tables = [];
  for (const [name, value] of Object.entries(data)) {
    const rows = Array.isArray(value) ? value : value?.rows;
    if (rows) tables.push(table(words(name), rows, value.total ?? rows.length, raw));
    else if (value && typeof value === "object") {
      pairs.push([words(name), Object.entries(value).map(([key, each]) => `${words(key)} ${each}`).join(", ")]);
    } else pairs.push([words(name), plain(value)]);
  }
  const list = make("dl", {}, pairs.flatMap(([name, value]) => [make("dt", {}, name), make("dd", {}, withCodes(value, raw))]));
  return [pairs.length ? list : null, ...tables];
}

function table(name, rows, total, raw) {
  if (!rows.length) return make("p", {}, `${name}: none`);
  const objects = rows.map((row) => (row && typeof row === "object" ? row : { [name]: row }));
  const columns = [...new Set(objects.flatMap(Object.keys))];
  const shown = total > rows.length ? `${name}: the first ${rows.length} of ${total}` : `${name}: ${total}`;
  return make("div", { class: "scroll", tabindex: 0, role: "region", "aria-label": name },
    make("table", {},
      make("caption", {}, shown),
      make("thead", {}, make("tr", {}, columns.map((column) => make("th", { scope: "col" }, words(column))))),
      make("tbody", {}, objects.map((row) =>
        make("tr", {}, columns.map((column) => make("td", {}, withCodes(plain(row[column]), raw)))))),
    ));
}

/** Groups calls made at the same time with the same tool, such as the days of 16 people. */
function grouped(calls) {
  const groups = [];
  for (const call of calls) {
    const last = groups.at(-1);
    const together = last && last[0].tool === call.tool && GROUPS[call.tool] && !call.failed && !last[0].failed;
    if (together && call.at - last[0].at < 0.5) last.push(call);
    else groups.push([call]);
  }
  return groups;
}

const seconds = (value) => `${value.toFixed(1)} s`;

function step(calls, key, raw) {
  const [first] = calls;
  const name = (call) => (TOOLS[call.tool] ?? (() => call.tool))(raw ? call.arguments : call.shown_arguments);
  const what = calls.length > 1 ? GROUPS[first.tool](calls.length) : name(first);
  const detail = calls.map((call) =>
    make("div", {}, calls.length > 1 ? make("h4", {}, withCodes(name(call), raw)) : null, result(call, raw)));
  return make("li", { class: first.failed ? "failed" : null },
    make("details", { "data-key": key },
      make("summary", {}, make("time", {}, seconds(first.at)), make("span", { class: "what" }, withCodes(what, raw))),
      make("div", { class: "detail" }, detail)));
}

/** Draws the agent's time card: what it did for one question, and what it cost. Once it has answered, it can be closed. */
export function timeCard(calls, answer, raw, key) {
  const total = answer
    ? `${seconds(answer.at)}, ${answer.requests} ${answer.requests === 1 ? "request" : "requests"}, $${answer.cost_usd.toFixed(4)}`
    : "working";
  const rows = grouped(calls).map((group, index) => step(group, `${key}-${index}`, raw));
  if (!answer) {
    rows.push(make("li", { class: "waiting" },
      make("p", { class: "plain" }, make("time"), make("span", { class: "what" }, calls.length ? "Thinking" : "Reading the question"))));
  }
  if (!rows.length) return make("li", { class: "card" }, make("h3", {}, "Answered without looking anything up", make("span", {}, total)));
  return make("li", { class: "card" },
    make("details", { "data-key": key, open: !answer },
      make("summary", { class: "head" }, make("h3", {}, "What the agent did", make("span", {}, total))),
      make("ol", {}, rows)));
}

export function question(event, raw) {
  return make("li", { class: "question" }, withCodes(raw ? event.sent : event.text, raw));
}

export function answer(event, raw) {
  return make("li", { class: "answer" },
    event.discarded_because
      ? make("p", { class: "discarded" }, "The program threw away a first draft of this answer and asked for another.")
      : null,
    prose(raw ? event.sent : event.text, raw));
}

function when({ first_day: first, last_day: last }) {
  if (!first) return "their hours in general";
  const [from, to] = [first, last].map((day) => DAY.format(new Date(`${day}T00:00:00Z`)));
  return from === to ? from : `${from} to ${to}`;
}

/** Draws the proposals of an answer, with their buttons or the stamp of what was decided. */
export function proposals(list, decisions, { onDecide, fresh }) {
  return make("li", {}, make("ul", { class: "proposals", "aria-label": "Proposals" }, list.map((proposal) => {
    const decision = decisions.get(proposal.id);
    const buttons = [
      make("button", { type: "button", class: "yes", disabled: !onDecide, "aria-label": `Approve ${proposal.id}`,
        onclick: () => onDecide(proposal.id, true) }, "Approve"),
      make("button", { type: "button", disabled: !onDecide, "aria-label": `Turn down ${proposal.id}`,
        onclick: () => onDecide(proposal.id, false) }, "Turn down"),
    ];
    const stamp = decision && [
      make("strong", { class: `stamp ${decision.result}` }, STAMPS[decision.result]), make("span", {}, decision.detail),
    ];
    return make("li", { class: `proposal${decision && fresh.has(proposal.id) ? " new" : ""}` },
      make("h3", {}, ACTIONS[proposal.action] ?? proposal.action),
      make("p", {}, make("strong", {}, proposal.person), make("span", { class: "when" }, `, ${when(proposal)}`)),
      make("p", {}, proposal.reason),
      proposal.message ? make("blockquote", {}, proposal.message) : null,
      make("footer", {}, stamp ?? buttons));
  })));
}
