// Plays the recorded runs. When the page comes from the local server, it also talks to the agent.

import { answer, make, proposals, question, timeCard } from "./render.js";

const LIVE = { name: "live", title: "Ask it yourself", about: "This one is live: it uses your key, on your machine." };
const SPEED = 4;
const LONGEST_WAIT = 1200;

const $ = (id) => document.getElementById(id);

const state = { run: null, events: [], raw: false, playing: 0, session: null, busy: false, asking: null };

const sleep = (time) => new Promise((resolve) => setTimeout(resolve, time));

async function load(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

/** Draws everything that has happened so far. `isNew` animates what has just arrived. */
function draw({ isNew = false } = {}) {
  const decisions = new Map(state.events.filter((e) => e.type === "decision").map((e) => [e.proposal, e]));
  const last = state.events.at(-1);
  const fresh = new Set(isNew && last?.type === "decision" ? [last.proposal] : []);
  const wasOpen = new Map([...document.querySelectorAll("#events details")].map((d) => [d.dataset.key, d.open]));
  const items = [];
  let calls = [];
  let key = "";
  state.events.forEach((event, index) => {
    if (event.type === "question") {
      items.push(question(event, state.raw));
      calls = [];
      key = `${state.playing}-${index}`;
      if (index === state.events.length - 1) items.push(timeCard([], null, state.raw, key));
    } else if (event.type === "call") {
      calls.push(event);
      if (index === state.events.length - 1) items.push(timeCard(calls, null, state.raw, key));
    } else if (event.type === "answer") {
      items.push(timeCard(calls, event, state.raw, key), answer(event, state.raw));
      if (event.proposals.length) {
        const onDecide = state.run === LIVE.name && !state.busy ? decide : null;
        items.push(proposals(event.proposals, decisions, { onDecide, fresh }));
      }
    } else if (event.type === "error") {
      items.push(make("li", { class: "error", role: "alert" }, event.text));
    }
  });
  if (isNew && last?.type !== "decision") items.at(-1)?.classList.add("new");
  $("events").replaceChildren(...items);
  document.querySelectorAll("#events details").forEach((d) => { d.open = wasOpen.get(d.dataset.key) ?? d.open; });
  if (isNew && state.run === LIVE.name) $("ask").scrollIntoView({ block: "end" });
}

/** Plays a recorded run with its waits shortened, unless something else starts meanwhile. */
async function play(events, { atOnce = false } = {}) {
  const turn = ++state.playing;
  $("skip").hidden = atOnce;
  $("replay").hidden = !atOnce;
  state.events = atOnce ? events : [];
  draw();
  let before = 0;
  for (const event of atOnce ? [] : events) {
    const wait = event.type === "decision" ? 220 : event.type === "question" ? 900 : ((event.at - before) * 1000) / SPEED;
    await sleep(state.events.length ? Math.min(wait, LONGEST_WAIT) : 300);
    if (turn !== state.playing) return;
    state.events = [...state.events, event];
    before = event.type === "decision" ? 0 : event.at;
    draw({ isNew: true });
  }
  $("skip").hidden = true;
  $("replay").hidden = false;
}

/** Forgets the live conversation, and stops listening to an answer that is still coming. */
function leave() {
  state.asking?.abort();
  state.session = null;
  state.events = [];
}

async function choose(run) {
  state.playing += 1;
  leave();
  state.run = run.name;
  for (const button of document.querySelectorAll("#runs button")) {
    button.setAttribute("aria-current", String(button.dataset.run === run.name));
  }
  $("run-title").textContent = run.title;
  $("run-about").textContent = run.about;
  const isLive = run.name === LIVE.name;
  $("ask").hidden = !isLive;
  if (isLive) {
    draw();
    $("skip").hidden = $("replay").hidden = true;
    $("question").focus();
    return;
  }
  history.replaceState(null, "", `#${run.name}`);
  const { events } = await load(`runs/${run.name}.json`);
  if (state.run !== run.name) return;
  state.recorded = events;
  // The result comes first. Whoever wants to see how it got there can play it.
  await play(events, { atOnce: true });
}

async function post(path, body) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: state.asking.signal,
  });
}

async function checked(response) {
  if (!response.ok) {
    const { error } = await response.json().catch(() => ({}));
    throw new Error(error ?? `The server answered ${response.status}.`);
  }
  return response;
}

/** Runs something with the server, and shows what went wrong in the conversation. */
async function busy(work) {
  if (state.busy) return;
  state.busy = true;
  const asking = (state.asking = new AbortController());
  $("ask").querySelector("button").disabled = true;
  try {
    await work();
  } catch (error) {
    if (!asking.signal.aborted) state.events = [...state.events, { type: "error", text: error.message }];
  } finally {
    state.busy = false;
    $("ask").querySelector("button").disabled = false;
    if (!asking.signal.aborted) draw({ isNew: true });
  }
}

const askLive = (text) => busy(async () => {
  if (!state.session) {
    const started = await checked(await post("api/start", { manager: $("manager").value }));
    state.session = (await started.json()).session;
  }
  const response = await checked(await post("api/ask", { session: state.session, question: text }));
  $("question").value = "";
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (let part = await reader.read(); !part.done; part = await reader.read()) {
    const lines = (rest + part.value).split("\n");
    rest = lines.pop();
    for (const line of lines) {
      state.events = [...state.events, JSON.parse(line)];
      draw({ isNew: true });
    }
  }
});

const decide = (proposal, approved) => busy(async () => {
  const response = await checked(await post("api/decide", { session: state.session, proposal, approved }));
  state.events = [...state.events, await response.json()];
});

$("model-view").addEventListener("click", () => {
  state.raw = !state.raw;
  $("model-view").setAttribute("aria-checked", String(state.raw));
  $("model-note").hidden = !state.raw;
  draw();
});
$("replay").addEventListener("click", () => play(state.recorded));
$("skip").addEventListener("click", () => play(state.recorded, { atOnce: true }));
$("ask").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("question").value.trim();
  if (text) askLive(text);
});
$("manager").addEventListener("change", () => {
  leave();
  draw();
});

const runs = await load("runs/index.json");
const isLocal = ["127.0.0.1", "localhost"].includes(location.hostname);
if (isLocal && (await load("api/status").catch(() => null))) runs.push(LIVE);
$("runs").append(...runs.map((run) =>
  make("li", {}, make("button", { type: "button", "data-run": run.name, onclick: () => choose(run) }, run.title))));
await choose(runs.find((run) => `#${run.name}` === location.hash) ?? runs[0]);
