import { execFile } from 'node:child_process';
import { constants } from 'node:fs';
import { access, readFile, stat } from 'node:fs/promises';
import { isAbsolute } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const PAGE_SIZE = 100;
const DEADLINE_MS = 300_000;
const CALL_TIMEOUT_MS = 15_000;
const POLL_MS = 500;
const MAIL_PLUGIN_ID = 'mail';

const SUPPORTED_PROVIDERS = new Set(['claude-code', 'acp-antigravity']);

function fail(message) {
  throw new Error(message);
}

function describeFailure(args, error, stdout, stderr, timeout) {
  const command = `bb ${args.join(' ')}`;
  if (typeof error.code === 'number') {
    const output = (stderr || stdout).trim().slice(0, 300);
    return `${command} exited with code ${error.code}${output ? `: ${output}` : '.'}`;
  }
  if (error.killed && error.code == null) return `${command} timed out after ${Math.round(timeout / 1000)} s.`;
  return `${command} failed: ${error.message}`;
}

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function nonempty(value) {
  return typeof value === 'string' && value.length > 0;
}

function parseRun(rest) {
  const options = { resume: true };
  if (rest[0] !== '--launch-seq' || !/^[1-9][0-9]*$/.test(rest[1] ?? '') ||
      !Number.isSafeInteger(Number(rest[1])) || rest[2] !== '--turn-id' || !nonempty(rest[3])) return null;
  for (let i = 4; i < rest.length; i++) {
    if (rest[i] === '--no-resume' && options.resume) options.resume = false;
    else return null;
  }
  return { launchSeq: Number(rest[1]), turnId: rest[3], ...options };
}

const outcome = { compacted: false, phase: 'waiting-caller' };
const resume = { delivery: null, queuedId: null };

function isHeldByMail(row) {
  return row.waitingOn?.kind === 'plugin' && row.waitingOn.pluginId === MAIL_PLUGIN_ID;
}

async function queuedWorkExcludingMailInbox(read, threadId, thread) {
  if (thread.queuedMessageCount === 0) return 0;
  const rows = await read(['thread', 'queue', 'list', threadId]);
  if (!Array.isArray(rows) || rows.length !== thread.queuedMessageCount || !rows.every(isObject)) return null;
  return rows.filter(row => !isHeldByMail(row)).length;
}

function prepareCommandSeq(history, turnId) {
  const active = new Map();
  for (const { seq, type, scope, data: { item } } of history) {
    if (scope.turnId !== turnId || item?.type !== 'commandExecution' || !nonempty(item.id)) continue;
    if (type === 'item/completed') active.delete(item.id);
    if (type === 'item/started' && typeof item.command === 'string' &&
        /\bbb-compact\.mjs["']?\s+prepare\s/.test(item.command)) active.set(item.id, seq);
  }
  return active.size === 1 ? active.values().next().value : 0;
}

async function main() {
  const args = process.argv.slice(2);
  const threadId = process.env.BB_THREAD_ID;
  const [action, note] = args;
  const preparing = action === 'prepare' && args.length === 2;
  const options = action === 'run' ? parseRun(args.slice(2)) : null;
  if ((!preparing && !options) || !note || !isAbsolute(note) ||
      !/^thr_[A-Za-z0-9_-]+$/.test(threadId ?? '')) {
    fail('Usage: bb-compact.mjs prepare <absolute-note> or run <absolute-note> --launch-seq <seq> --turn-id <id> [--no-resume] inside a BB thread.');
  }
  if (!(await stat(note)).isFile()) fail('The handoff note must be a readable file.');
  await readFile(note, 'utf8');
  const cli = process.env.BB_CLI || 'bb';
  if (process.env.BB_CLI) {
    if (!isAbsolute(cli)) fail('BB_CLI must select an absolute executable path.');
    await access(cli, constants.X_OK);
    if (!(await stat(cli)).isFile()) fail('BB_CLI does not select an executable file.');
  }
  const deadline = Date.now() + DEADLINE_MS;

  async function call(args, input, timeout) {
    const stdout = await new Promise((resolve, reject) => {
      const child = execFile(cli, [...args, '--json'], {
        encoding: 'utf8', timeout, killSignal: 'SIGKILL', maxBuffer: 8 * 1024 * 1024,
      }, (error, output, stderr) => {
        if (!error) return resolve(output);
        const failure = new Error(describeFailure(args, error, output, stderr, timeout));
        failure.timedOut = error.killed === true && error.code == null;
        reject(failure);
      });
      child.stdin.on('error', () => {
        if (input !== undefined) reject(new Error('Could not write the resume message. Delivery is uncertain.'));
      });
      child.stdin.end(input);
    });
    let value;
    try { value = JSON.parse(stdout); } catch { fail('BB returned invalid JSON.'); }
    if (isObject(value) && value.ok === false) fail('BB returned an error response.');
    return value;
  }

  async function bb(args, input) {
    const remaining = deadline - Date.now();
    if (remaining <= 0) fail('Timed out waiting for BB compaction proof.');
    return call(args, input, Math.min(remaining, CALL_TIMEOUT_MS));
  }

  async function bbRead(args) {
    let lastTimeout = '';
    for (let tries = 0; ; tries++) {
      const remaining = deadline - Date.now();
      if (remaining <= 0) {
        fail(lastTimeout ? `Timed out waiting for BB compaction proof. Last attempt: ${lastTimeout}` : 'Timed out waiting for BB compaction proof.');
      }
      try {
        return await call(args, undefined, Math.min(remaining, CALL_TIMEOUT_MS * 2 ** tries));
      } catch (error) {
        if (!error.timedOut) throw error;
        lastTimeout = error.message;
      }
    }
  }

  async function threadState({ allowQueued = false } = {}) {
    const show = await bbRead(['thread', 'show', threadId]);
    const thread = show?.thread;
    if (!isObject(thread) || thread.id !== threadId || !SUPPORTED_PROVIDERS.has(thread.providerId) ||
        !['active', 'starting', 'idle'].includes(thread.status) ||
        !Number.isInteger(thread.queuedMessageCount) || (!allowQueued && await queuedWorkExcludingMailInbox(bbRead, threadId, thread) !== 0) ||
        thread.archivedAt !== null || thread.deletedAt !== null) {
      fail(`The thread must be an unarchived ${[...SUPPORTED_PROVIDERS].join(' or ')} thread with no queued work or error.`);
    }
    const interactions = await bbRead(['thread', 'interactions', 'list', threadId]);
    if (!Array.isArray(interactions) || interactions.some(item =>
      !isObject(item) || !nonempty(item.status) || ['pending', 'resolving'].includes(item.status))) {
      fail('The thread has pending, resolving, or invalid interactions.');
    }
    return thread.status;
  }

  let cursor = preparing ? 0 : options.launchSeq;
  async function events() {
    const result = [];
    let page;
    do {
      page = await bbRead(['thread', 'log', threadId, '--after-seq', String(cursor), '--limit', String(PAGE_SIZE)]);
      if (!Array.isArray(page) || page.length > PAGE_SIZE) fail('BB returned an invalid event page.');
      for (const event of page) {
        if (!isObject(event) || event.threadId !== threadId || !Number.isSafeInteger(event.seq) ||
            event.seq <= cursor || !nonempty(event.type) || !isObject(event.scope) ||
            !['thread', 'turn'].includes(event.scope.kind) || !isObject(event.data) ||
            (event.scope.kind === 'turn' && !nonempty(event.scope.turnId))) {
          fail('BB returned a malformed or out-of-order event.');
        }
        if (['turn/started', 'turn/input/accepted', 'turn/completed', 'thread/compacted',
          'thread/context/cleared'].includes(event.type) && event.scope.kind !== 'turn') {
          fail('BB returned an event with invalid turn scope.');
        }
        if (event.type === 'client/turn/requested' &&
            (event.scope.kind !== 'thread' || !nonempty(event.data.requestId))) {
          fail('BB returned a malformed client request.');
        }
        if (event.type === 'turn/input/accepted' && !nonempty(event.data.clientRequestId)) {
          fail('BB returned a malformed input acceptance.');
        }
        if (event.type === 'turn/completed' &&
            !['completed', 'failed', 'interrupted'].includes(event.data.status)) {
          fail('BB returned a malformed turn completion.');
        }
        cursor = event.seq;
        result.push(event);
      }
    } while (page.length === PAGE_SIZE);
    return result;
  }

  function checkFailure(event) {
    if (['client/turn/rejected', 'system/error', 'provider/error', 'system/thread/interrupted',
      'thread/context/cleared'].includes(event.type)) {
      fail(`BB recorded ${event.type} while compaction was pending.`);
    }
  }

  const initialStatus = await threadState();
  if (preparing && initialStatus !== 'active') fail('Prepare must run during the invoking turn.');
  const history = preparing ? await events() : [];
  const start = preparing ? history.findLastIndex(event => event.type === 'turn/started') : -1;
  if (preparing && start < 0) fail('Cannot identify the invoking turn.');
  const caller = { turnId: preparing ? history[start].scope.turnId : options.turnId, completed: false };

  function checkCaller(event) {
    checkFailure(event);
    if (['client/turn/requested', 'turn/started', 'thread/compacted'].includes(event.type) ||
        (event.type === 'turn/input/accepted' && event.scope.turnId !== caller.turnId)) {
      fail('New work or a different turn appeared before compaction.');
    }
    if (event.type === 'turn/completed') {
      if (event.scope.turnId !== caller.turnId || event.data.status !== 'completed' || caller.completed) {
        fail('The invoking turn did not finish successfully.');
      }
      caller.completed = true;
    }
  }

  if (preparing) {
    const callerHistory = history.slice(start + 1);
    const commandSeq = prepareCommandSeq(callerHistory, caller.turnId);
    const unaccepted = new Map();
    for (const event of callerHistory) {
      if (event.seq < commandSeq) {
        if (event.type === 'thread/compacted' && event.scope.turnId === caller.turnId) continue;
        if (event.type === 'client/turn/requested') {
          unaccepted.set(event.data.requestId, event);
          continue;
        }
        if (event.type === 'turn/input/accepted' && event.scope.turnId === caller.turnId) {
          unaccepted.delete(event.data.clientRequestId);
        }
      }
      checkCaller(event);
    }
    unaccepted.forEach(checkCaller);
    if (caller.completed || await threadState() !== 'active') fail('The invoking turn ended during preparation.');
    (await events()).forEach(checkCaller);
    if (caller.completed) fail('The invoking turn ended during preparation.');
    console.log(JSON.stringify({ launchSeq: cursor, turnId: caller.turnId }));
    return;
  }
  while (true) {
    (await events()).forEach(checkCaller);
    const status = await threadState();
    if (caller.completed && status === 'idle') {
      (await events()).forEach(checkCaller);
      break;
    }
    await delay(Math.min(POLL_MS, Math.max(1, deadline - Date.now())));
  }

  const boundarySeq = cursor;
  outcome.phase = 'compact-requested';
  const receipt = await bb(['thread', 'compact', threadId]);
  if (!isObject(receipt) || receipt.ok !== true || receipt.threadId !== threadId) {
    fail('BB did not confirm the compaction request.');
  }
  const proof = { boundarySeq, requestId: null, requestSeq: null, turnId: null,
    acceptedSeq: null, compactionSeq: null, completionSeq: null };
  let workStartedAfterProof = false;
  let firstRequestAfterProof = null;

  function checkCompaction(event) {
    if (proof.completionSeq) {
      workStartedAfterProof ||= ['client/turn/requested', 'turn/started'].includes(event.type);
      if (event.type === 'client/turn/requested') firstRequestAfterProof ??= event;
      return;
    }
    checkFailure(event);
    const { type, data, scope, seq } = event;
    if (type === 'client/turn/requested') {
      const input = data.input;
      const mention = input?.[0]?.mentions?.[0];
      const resource = mention?.resource;
      if (proof.requestId || !Array.isArray(input) || input.length !== 1 || input[0].type !== 'text' ||
          input[0].text !== '/compact' || !Array.isArray(input[0].mentions) || input[0].mentions.length !== 1 ||
          mention.start !== 0 || mention.end !== 8 || resource?.kind !== 'command' ||
          resource.trigger !== '/' || resource.name !== 'compact' || resource.origin !== 'builtin' ||
          resource.source !== 'command' || data.target?.kind !== 'new-turn' ||
          data.request?.method !== 'turn/start') {
        fail('Unexpected or duplicate request appeared after the compaction boundary.');
      }
      proof.requestId = data.requestId;
      proof.requestSeq = seq;
    } else if (type === 'turn/started') {
      if (!proof.requestId || proof.turnId) fail('Unexpected turn began during compaction.');
      proof.turnId = scope.turnId;
    } else if (type === 'turn/input/accepted') {
      if (!proof.turnId || scope.turnId !== proof.turnId || data.clientRequestId !== proof.requestId || proof.acceptedSeq) {
        fail('The compaction input was not accepted by the expected turn.');
      }
      proof.acceptedSeq = seq;
    } else if (type === 'thread/compacted') {
      if (!proof.acceptedSeq || scope.turnId !== proof.turnId || proof.compactionSeq || proof.completionSeq) {
        fail('The compaction boundary did not match the accepted turn.');
      }
      proof.compactionSeq = seq;
    } else if (type === 'turn/completed') {
      if (!proof.compactionSeq || scope.turnId !== proof.turnId || data.status !== 'completed' || proof.completionSeq) {
        fail('The compaction turn finished without matching successful proof.');
      }
      proof.completionSeq = seq;
    }
  }

  const message = `Resume after self-compaction: read ${JSON.stringify(note)} before anything else and continue from its next step. Delete the note when its task is finished.`;

  async function queueResume() {
    let delivery;
    try {
      delivery = await bb(['thread', 'tell', threadId, '--mode', 'queue', '--message-file', '-'], message);
    } catch (error) {
      fail(`Resume delivery is uncertain: ${error.message}`);
    }
    if (!isObject(delivery) || delivery.threadId !== threadId) fail('Resume delivery is uncertain.');
    if (delivery.delivery === 'sent') {
      resume.delivery = 'sent';
      return;
    }
    const id = delivery.queuedMessage?.id;
    if (delivery.delivery !== 'queued' || !nonempty(id)) fail('Resume delivery is uncertain.');
    resume.delivery = 'queued';
    resume.queuedId = id;
    const rows = await bbRead(['thread', 'queue', 'list', threadId]);
    if (!Array.isArray(rows) || !rows.every(isObject)) fail('BB returned an invalid queue listing.');
    const ahead = rows.slice(0, Math.max(0, rows.findIndex(row => row.id === id))).find(row => !isHeldByMail(row));
    if (ahead) await bb(['thread', 'queue', 'reorder', threadId, id, '--before', ahead.id]);
  }

  async function withdrawResume() {
    if (resume.queuedId === null) return;
    await bb(['thread', 'queue', 'delete', threadId, resume.queuedId]).catch(() => {});
  }

  try {
    while (true) {
      (await events()).forEach(checkCompaction);
      const status = await threadState({ allowQueued: true });
      if (options.resume && proof.acceptedSeq && resume.delivery === null) await queueResume();
      const started = resume.delivery === 'queued' ? firstRequestAfterProof !== null : status === 'idle' || workStartedAfterProof;
      if (proof.completionSeq && started) {
        (await events()).forEach(checkCompaction);
        break;
      }
      await delay(Math.min(POLL_MS, Math.max(1, deadline - Date.now())));
    }
  } catch (error) {
    await withdrawResume();
    throw error;
  }

  outcome.compacted = true;
  outcome.phase = 'proven';

  if (resume.delivery === 'queued' && !firstRequestAfterProof.data.input?.some(block => block.text?.includes(message))) {
    fail(`Resume was queued as ${resume.queuedId}, but another message started the first turn after compaction and the resume follows it. Read the handoff note now.`);
  }
  console.log(JSON.stringify({ compacted: true, resumeSent: resume.delivery !== null, evidence: proof }));
}

main().catch(error => {
  console.log(JSON.stringify({ compacted: outcome.compacted || (outcome.phase === 'waiting-caller' ? false : 'unknown'),
    phase: outcome.phase, error: error.message }));
  console.error(`${error.message} No send was repeated. Keep the handoff note.`);
  process.exitCode = 1;
});
