export const meta = {
  name: 'review-auto',
  description: 'Review a change through given lenses, verify each finding for truth and realism, triage in code, and fix only what earns code',
  whenToUse: 'Any automated review loop, fixing what it finds or, with fix: false, read-only. Before calling, read ~/.claude/skills/shared/review-auto-args.md and build args {scope, lenses, context, gate, fix, rounds} from the conversation, reading plain text such as "cap 6" as rounds. In fix mode a converged run also polishes with /clean-code and /docs-relevance. Returns the full triage table for the user, never just "all fixed".',
  phases: [
    { title: 'Review', detail: 'one reviewer per lens, or one carrying every lens over a small diff; every finding names who reaches it, how often, and what it costs' },
    { title: 'Verify', detail: 'one skeptic per finding, judging truth and realism; findings rated theoretical with nobody reaching them share one per lens' },
    { title: 'Fix', detail: 'one agent applies the fix-class findings, adds a log line or doc sentence for note-class, runs the gate' },
    { title: 'Polish', detail: 'once the review converged with no gap: /clean-code, then /docs-relevance over the polished code, then the gate' },
    { title: 'Polish review', detail: 'every lens over the polish diff and anything else written since the tree the review read, sized like any round; a confirmed defect or a gap reverts the whole polish' },
    { title: 'Bookmark', detail: 'one agent records which tree the review covered, when it covered all of it' },
  ],
}

// Why this exists: a review-and-fix loop that verifies and fixes on its own never shows its findings to anyone, so
// `feedback_realism_before_hardening` never fires. Measured in tauri-dashboard on 2026-10-02: 10 review rounds
// confirmed 125 findings, 85 of them rated low, and every one was coded. Here realism is a field every finding must
// carry, the skeptic judges it, plain code decides what gets code, and the loop stops when a round finds nothing
// worth fixing.

const SEVERE = ['data_loss', 'crash', 'wrong_output', 'identity_leak']
const FREQUENCIES = ['common', 'plausible', 'rare', 'theoretical']
const COSTS = [...SEVERE, 'recoverable', 'cosmetic']

// What duplicates_logic means, held once. The verdict schema's field description and the verifier's step 3 both
// define this flag for the same reader, so two wordings of it would tell that reader two different things — which is
// the class `triage` below routes to a fix rather than to a log line.
const DUPLICATION = 'one computation or step-sequence exists in more than one place, so what it costs is the next divergence between the copies rather than anything the rated scenario does'

// What wrong_output covers, held once for the reviewer prompt and both schemas, matching the boundary in
// claude/memory/feedback_realism_before_hardening.md: the label has no qualifier, and every SEVERE cost gets a fix.
const WRONG_OUTPUT = 'wrong_output means core output is lost, duplicated or corrupted, not any output that is off'

const HANDS_OFF = 'Never deploy, start, restart or stop any app, and never open a window. Run no command that launches one.'
const READ_ONLY = 'You are read-only: do not edit, create or delete any file in the repo. Scratch files go only in a fresh temp directory, which you remove afterwards.'

const FINDINGS = {
  type: 'object',
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          file: { type: 'string' },
          summary: { type: 'string', description: 'one sentence: what the code does wrong' },
          failure_scenario: { type: 'string', description: 'concrete inputs or state, and the wrong outcome they produce' },
          reached_by: { type: 'string', description: 'the concrete writer, caller or user action that puts the code in this state, with evidence: a call site, a log line, a stored record. "none found" when you have none.' },
          frequency: { type: 'string', enum: FREQUENCIES },
          cost_unhandled: { type: 'string', enum: COSTS, description: WRONG_OUTPUT },
        },
        required: ['file', 'summary', 'failure_scenario', 'reached_by', 'frequency', 'cost_unhandled'],
      },
    },
  },
  required: ['findings'],
}

// The combined reviewer of a small diff carries every lens, so each finding names the one it falls under: the
// verifier is briefed from that lens and the triage row is filed under it.
function findingsFor(keys) {
  const items = FINDINGS.properties.findings.items
  return { ...FINDINGS, properties: { findings: { ...FINDINGS.properties.findings, items: { ...items, properties: { ...items.properties, lens: { type: 'string', enum: keys } }, required: [...items.required, 'lens'] } } } }
}

const VERDICT = {
  type: 'object',
  properties: {
    real: { type: 'boolean', description: 'the code does mishandle the scenario as described' },
    reached: { type: 'boolean', description: 'you found evidence that something actually puts the code in this state' },
    reached_by: { type: 'string', description: 'that evidence, or why there is none' },
    frequency: { type: 'string', enum: FREQUENCIES },
    cost_unhandled: { type: 'string', enum: COSTS, description: WRONG_OUTPUT },
    duplicates_logic: { type: 'boolean', description: `the finding is that ${DUPLICATION}` },
    reasoning: { type: 'string' },
  },
  required: ['real', 'reached', 'reached_by', 'frequency', 'cost_unhandled', 'duplicates_logic', 'reasoning'],
}

const VERDICTS = {
  type: 'object',
  properties: { verdicts: { type: 'array', items: { ...VERDICT, properties: { id: { type: 'integer' }, ...VERDICT.properties }, required: ['id', ...VERDICT.required] } } },
  required: ['verdicts'],
}

const FIX_REPORT = {
  type: 'object',
  properties: {
    applied: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, change: { type: 'string' } }, required: ['id', 'change'] } },
    skipped: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, why: { type: 'string' } }, required: ['id', 'why'] } },
    gate_exit: { type: ['integer', 'null'], description: 'the gate command\'s exit status, or null when no gate was given' },
    gate_tail: { type: 'string', description: 'the last lines of the gate output' },
  },
  required: ['applied', 'skipped', 'gate_exit', 'gate_tail'],
}

const COMMAND_REPORT = {
  type: 'object',
  properties: { exit_status: { type: 'integer' }, output: { type: 'string' } },
  required: ['exit_status', 'output'],
}

const POLISH_REPORT = {
  type: 'object',
  properties: {
    // `files` is a list so an edit spanning several files names each one: a comma-joined `file` string once reached the
    // revert as one path that matched nothing, and left those files polished after the rest were taken back.
    changes: { type: 'array', items: { type: 'object', properties: { files: { type: 'array', items: { type: 'string' }, minItems: 1, description: 'each file this change edited, one repo-relative path per entry' }, change: { type: 'string' } }, required: ['files', 'change'] } },
    notes: { type: 'string', description: 'what the skill would have asked the user or suggested without doing, or empty' },
  },
  required: ['changes', 'notes'],
}

// The skeptic's ratings decide, not the reviewer's: the reviewer found the case and is the one inclined to rate it up.
// No verdict at all is its own outcome: a finding nobody verified is neither confirmed nor disproved.
function triage(verdict) {
  if (!verdict) return 'unverified'
  if (!verdict.real) return 'refuted'
  // Above the `reached` test, and above frequency, because both describe the scenario while a duplication's cost sits
  // outside it: the next divergence between the copies, on whatever schedule they are edited. The copies are readable
  // in the source, so `reached` has nothing to add — and asking a verifier for evidence that the divergence already
  // fires invites the exact judgement ~/.claude/memory/feedback_realism_before_hardening.md records on 2026-10-09,
  // where a divergence measured unreachable on every project here was used to argue for parking the consolidation.
  // `real` still gates it: a finding claimed as a duplication that is not one must not reach the fixer.
  if (verdict.duplicates_logic) return 'fix'
  if (!verdict.reached) return 'drop'
  if (SEVERE.includes(verdict.cost_unhandled)) return 'fix'
  if (verdict.frequency === 'common' || verdict.frequency === 'plausible') return 'fix'
  if (verdict.frequency === 'rare') return 'note'
  return 'drop'
}

function requireArgs() {
  if (!args || typeof args !== 'object') throw new Error('review-auto needs args: {scope, lenses: [{key, prompt}], context, gate, fix, rounds}')
  if (typeof args.scope !== 'string' || !args.scope.trim()) throw new Error('review-auto: args.scope must name what to review, e.g. "the uncommitted diff in <repo>"')
  if (!Array.isArray(args.lenses) || !args.lenses.length || args.lenses.some(l => !l || typeof l.key !== 'string' || typeof l.prompt !== 'string')) throw new Error('review-auto: args.lenses must be a non-empty array of {key, prompt}')
  if ('fix' in args && typeof args.fix !== 'boolean') throw new Error('review-auto: args.fix must be true or false')
  if ('rounds' in args && !(Number.isInteger(args.rounds) && args.rounds >= 1)) throw new Error('review-auto: args.rounds must be a whole number of at least 1')
}

requireArgs()
const CONTEXT = typeof args.context === 'string' ? args.context : ''
const GATE = typeof args.gate === 'string' && args.gate.trim() ? args.gate.trim() : null
// Read-only collects one round of findings and changes nothing (~/.claude/memory/feedback_read_only_review_loop.md). One
// round, because a later round exists to review the code an earlier round's fixes added, and here there is none.
const FIX = args.fix !== false
// A runaway guard rather than a target: the loop stops when a round finds nothing worth fixing, and rounds after the
// first read only what the previous fixes changed, so a run reaching this many is a fixer and a reviewer undoing each
// other. Read-only runs one round whatever this says, for the reason given above `FIX`.
const MAX_ROUNDS = args.rounds ?? 10
// Set by the review-scope hook (claude/hooks/review-scope.py), never by the caller: the repo, the commit the scope runs
// from, the tree at launch, and `called`, the scope before the hook appended the unreviewed commits to it. Absent when
// the hook could not trust a base, and then nothing is recorded. A bookmark the hook wrote before it added `called` is
// also treated as absent: a run launched then and resumed by scriptPath reviews the whole scope every round, records
// nothing and blames the hook. Resuming it by name lets the hook rewrite the bookmark.
const BOOKMARK = args.review_bookmark && typeof args.review_bookmark === 'object' && ['repo', 'base', 'tree', 'called'].every(k => typeof args.review_bookmark[k] === 'string') ? args.review_bookmark : null

// agent() returns null when the user skips a call or the subagent dies after its retries, and throws once a budget is
// spent. Both become null here, with a log line naming the call, so a throw cannot reject the run and lose the table.
async function call(prompt, opts) {
  try {
    return await agent(prompt, opts)
  } catch (error) {
    log(`${opts.label} threw: ${error?.message || error}`)
    return null
  }
}

// Reviewers and verifiers only, since both are read-only: a second fixer or polish pass over edits its dead first try
// may already have made would apply them twice. One retry covers the transient drops (a lost connection, a machine
// asleep), and it also re-runs a call the user skipped, which agent() reports with the same null.
async function readOnlyCall(prompt, opts) {
  const first = await call(prompt, opts)
  if (first) return first
  log(`${opts.label} returned nothing; retrying it once`)
  return call(prompt, { ...opts, label: `${opts.label}:retry` })
}

// The diff each round reads, written once by `review_scope.py pack` so no reviewer or verifier spends its first dozen
// turns re-running the same diff commands. Null when no snapshot bounds the scope; the agents then find it themselves.
// Above SMALL_DIFF every agent reading the whole pack would pay for files outside its lens or finding, and one pack
// past the read limit would not fit at all, so a large pack is searched and read by file section instead.
function packLine(pack) {
  if (!pack) return ''
  const read = pack.changed <= SMALL_DIFF
    ? 'Read it whole before anything else, in as few calls as its size allows'
    : `It is ${pack.changed} changed lines, too large to read whole: list its files by searching it for \`^diff --git\`, then read only the sections your lens or finding needs`
  return `\n\nA prepared diff of the change is at ${pack.path}. ${read}, and use it in place of running the diff yourself; the Scope line above still decides what you review. Batch the commands you do run rather than one per turn.`
}

// The fixer's self-check reads its diff through the same lens text the combined reviewer gets, so both format it here.
function lensList(lenses) {
  return lenses.map(l => `- ${l.key}: ${l.prompt}`).join('\n')
}

// Later rounds see every earlier finding with its outcome, not only the fixes: a reviewer told only what was fixed
// re-finds the dropped and rare cases in new words, and a fresh skeptic can rate them up into code.
// `lenses` is one lens, or every lens when `reviewRound` gives a small diff a single reviewer.
function reviewPrompt(lenses, round, earlier, scope, pack) {
  const line = r => `- [${r.outcome ? `${r.disposition}, ${r.outcome}` : r.disposition}] ${r.file}: ${r.summary}`
  const settled = earlier.filter(r => r.disposition !== 'unverified')
  const unverified = earlier.filter(r => r.disposition === 'unverified')
  const later = round > 1
    ? `\n\nRound ${round}. Earlier rounds already triaged the findings below, and the scope now also includes the code their applied fixes added. Do not re-report any of them in any wording, including the dropped and refuted ones; a finding is new only if it lies in code a fix added or is absent from this list:\n${settled.map(line).join('\n')}${unverified.length ? `\nThese were never verified, so report them again if they still hold:\n${unverified.map(r => `- ${r.file}: ${r.summary}`).join('\n')}` : ''}`
    : ''
  const lensText = lenses.length === 1
    ? `Lens (${lenses[0].key}): ${lenses[0].prompt}`
    : `Review through every one of these lenses, and give each finding the key of the lens it falls under:\n${lensList(lenses)}`
  return `${CONTEXT}\n\nScope: ${scope}${packLine(pack)}\n\n${lensText}${later}\n\n${READ_ONLY} ${HANDS_OFF}\n\nReport only concrete defects. For each one say who reaches it: the writer, caller or user action that puts the code in that state, with evidence (a call site, a log line, a stored record). A case you can construct but cannot show anyone reaching gets reached_by "none found" and frequency "theoretical" — report it that way rather than leaving it out, so the triage can see it. Rate frequency (common, plausible, rare, theoretical) and the cost of leaving it unhandled (data_loss, crash, wrong_output, identity_leak, recoverable, cosmetic); ${WRONG_OUTPUT}. No style nits.`
}

// What a verifier judges, held once for the single verifier and the batched one, so the two cannot drift apart.
const VERIFY_STEPS = `Judge two things separately.\n1. Truth: does the code mishandle the scenario as described? Reproduce it in scratch space or show why it cannot happen, is already handled, or is a deliberate documented limit. real=false if you cannot demonstrate it.\n2. Realism: find the evidence that something actually puts the code in this state — a call site that passes that input, a log line, a stored record, a user report. A reviewer confirming the code mishandles a case is not evidence that anyone is in it. reached=false when you find none. Then give your own frequency and cost ratings; do not copy the reviewer's.\n3. Duplication: set duplicates_logic true when the defect is that ${DUPLICATION}. Your frequency and cost ratings then describe the wrong thing, so give them as you see them and let the flag carry the rest.`

function findingBlock(finding) {
  return `Finding: ${finding.summary}\nFile: ${finding.file}\nScenario: ${finding.failure_scenario}\nReviewer's reached_by: ${finding.reached_by}\nReviewer's ratings: ${finding.frequency}, ${finding.cost_unhandled}`
}

function verifyPrompt(finding, lens, scope, pack) {
  return `${CONTEXT}\n\nScope: ${scope}${packLine(pack)}\n\n${READ_ONLY} ${HANDS_OFF}\n\nAdversarially verify this finding from the ${lens.key} lens. ${VERIFY_STEPS}\n\n${findingBlock(finding)}`
}

// Findings the reviewer itself rated theoretical with nobody shown reaching them: one verifier judges all of a
// reviewer's batch, where one each would pay a preamble apiece for findings that mostly end dropped. Each still gets
// its own verdict, since a finding the batch shows reached can earn a fix like any other.
function verifyBatchPrompt(findings, lens, scope, pack) {
  return `${CONTEXT}\n\nScope: ${scope}${packLine(pack)}\n\n${READ_ONLY} ${HANDS_OFF}\n\nAdversarially verify each of these ${findings.length} findings from the ${lens.key} lens, separately: judge each as if it were the only one, and let no verdict decide another. For each, ${VERIFY_STEPS.charAt(0).toLowerCase()}${VERIFY_STEPS.slice(1)}\n\nReturn one verdict per finding, with its number as id.\n\n${findings.map((f, i) => `[${i + 1}] ${findingBlock(f)}`).join('\n\n')}`
}

// The next round's reviewers read the fixer's diff through these same lenses, so a fix that repeats a rule in four files
// or adds its own unhandled case comes back as a new finding, round after round; checked here, it costs one re-read.
const SELF_CHECK = `Before reporting, read your own diff through each of the review's lenses and correct what any of them would flag:\n${lensList(args.lenses)}\n`

// Each item carries the skeptic's evidence rather than the reviewer's: the reviewer may have had none for a case the
// skeptic showed reached, and the skeptic's reasoning names the case it confirmed, which can be narrower. A round with
// only note-class items sends no fix instruction at all, so the rare cases cannot be read as defects to code.
function fixPrompt(fixes, noted) {
  const list = items => items.map(r => `- [${r.id}] ${r.file}: ${r.summary}\n  scenario: ${r.failure_scenario}\n  reached by: ${r.verdict.reached_by}\n  verifier's reasoning: ${r.verdict.reasoning}`).join('\n')
  const sections = [
    ...(fixes.length ? [`Fix these confirmed defects. Each was verified true and shown to be reached; where the verifier's reasoning confirms a narrower case than the scenario, fix the case it confirmed. An item the verifier marked duplicates_logic is fixed by making one definition every site calls, never by patching the copies in place, since patching each one ships the duplication intact:\n${list(fixes)}`] : []),
    ...(noted.length ? [`For each of these rare cases, add only a log line or a sentence in the docs that names the case. Add no logic, no branch, no guard and no test for them:\n${list(noted)}`] : []),
  ]
  const gate = GATE
    ? `When done, run the project's gate from the repo root and report its exit status as gate_exit. ${gateRun()} Do not trim or filter what you read to decide pass or fail.`
    : 'No gate command was given: report gate_exit null and say so in gate_tail.'
  return `${CONTEXT}\n\nScope: ${args.scope}\n\n${HANDS_OFF}\n\n${sections.join('\n\n')}\n\nTouch nothing beyond what these items need. If an item turns out not to need a change, skip it and say why. ${SELF_CHECK} ${gate}`
}

// Each fix- and note-class row records what the fixer did with it, read from its report rather than assumed.
async function fixRound(round, fixes, noted) {
  const report = await call(fixPrompt(fixes, noted), { label: `fix:r${round}`, phase: 'Fix', schema: FIX_REPORT })
  fixReports.push({ round, report })
  const applied = new Set((report?.applied || []).map(a => a.id))
  const skipped = new Map((report?.skipped || []).map(s => [s.id, s.why]))
  for (const r of [...fixes, ...noted]) {
    r.outcome = !report ? 'not applied: the fixer returned nothing'
      : applied.has(r.id) ? 'applied'
      : skipped.has(r.id) ? `skipped: ${skipped.get(r.id)}`
      : 'not applied: the fixer did not report it'
  }
  return report
}

// Above the loop, which snapshots between rounds: a `const` read before its line runs is a ReferenceError.
const SCOPE_SCRIPT = 'python3 ~/.claude/scripts/review_scope.py'
const TREE_ID = /^[0-9a-f]{40}([0-9a-f]{24})?$/

const table = []
const fixReports = []
const silentLenses = []
const seen = new Set()
let stopReason = `hard cap of ${MAX_ROUNDS} rounds reached`
// What the next round reviews. The first round reads the whole scope; each later one reads only the diff from the tree
// the rounds before it read to the last fixer's snapshot, since everything else was already read — re-reading it is
// what kept every round finding new items in old code. Without a snapshot to bound that diff (no bookmark, or a
// snapshot that failed) a round falls back to the whole scope, which is slower but misses nothing.
let scope = args.scope
let pack = null
// Set where the loop bounds `scope` to one round's fix diff, so `reviewRound` reads the decision instead of re-deriving it.
let narrow = false
// The newest tree whose whole content a round has read or is about to read: the launch snapshot, then each fixer's
// snapshot, which the next round reads as the diff from the one before. What the bookmark records unless a polish is
// kept, and where the polish review starts reading. Each diff starts at the previous snapshot, never at one taken just
// before the fixer: a snapshot is the whole working tree, so a write another session made between two rounds sits in
// the next fixer's snapshot, and a diff starting after that write would record it as reviewed without any round
// reading it. A note round leaves it alone, since no round reads a note. Null once a fixer's snapshot failed, which
// gives the next round the whole scope and, should the run end there, the bookmark the live tree.
let reviewedTree = BOOKMARK ? BOOKMARK.tree : null
let quiet = false
let capped = false

// A diff this small is read in full by one reviewer carrying every lens, where one per lens would each pay the same
// preamble and re-read the same few lines. Above it, a single reviewer's attention per lens thins, so each lens gets
// its own. A first estimate, to be tuned against runs: lines added plus removed, as `review_scope.py pack` counts them.
const SMALL_DIFF = 200

// One reviewer per lens, or one carrying every lens over a small diff, and one skeptic per new finding. Without a pack
// the size is unknown, and a `narrow` scope (a later round's diff or the polish diff, each from the reviewed tree) is
// taken as small. That diff is mostly one round's fixes or one clean-up pass, but it also holds any note and any
// other writer's change since the reviewed tree, of whatever size, so a large peer write with a failed pack is read
// by one reviewer carrying every lens. `tag` names the round in labels and ids; the polish review passes
// its own `seen`, so a finding worded like an earlier round's is still verified against the polish diff.
async function reviewRound({ round, tag, scope, pack, narrow, earlier, seen, reviewPhase, verifyPhase }) {
  const silent = []
  const small = pack ? pack.changed <= SMALL_DIFF : narrow
  const combined = small && args.lenses.length > 1
  const groups = combined ? [{ key: 'all', lenses: args.lenses }] : args.lenses.map(l => ({ key: l.key, lenses: [l] }))
  const byKey = new Map(args.lenses.map(l => [l.key, l]))
  const rows = (await pipeline(
    groups,
    // The silent lens is recorded here rather than in the next stage: the runtime does not run a later stage for an item
    // whose stage returned null, so a check there never sees a dead reviewer and the round reads as clean.
    async group => {
      const schema = combined ? findingsFor(args.lenses.map(l => l.key)) : FINDINGS
      const review = await readOnlyCall(reviewPrompt(group.lenses, round, earlier, scope, pack), { label: `review:${group.key}:${tag}`, phase: reviewPhase, schema })
      if (review) return review
      silent.push(...group.lenses.map(l => l.key))
      log(`${tag}: the ${group.key} reviewer returned nothing, so ${combined ? 'no lens was' : 'that lens went'} reviewed`)
      return { findings: [] }
    },
    async (review, group) => {
      const found = (review.findings || [])
        .map(f => ({ f, lens: combined ? byKey.get(f.lens) : group.lenses[0], key: `${f.file}::${f.summary}` }))
        .filter(({ key }) => { if (seen.has(key)) return false; seen.add(key); return true })
      const row = ({ f, lens, key }, v) => {
        if (!v) seen.delete(key)
        return { ...f, lens: lens ? lens.key : f.lens, round: tag, verdict: v, disposition: triage(v) }
      }
      // The schema's enum should make a lens the run does not have impossible. Should one arrive anyway, the finding has
      // no lens to brief a verifier from, so it is left unverified, which keeps the bookmark from moving.
      const stray = found.filter(item => !item.lens)
      stray.forEach(item => log(`${tag}: a finding named the unknown lens "${item.f.lens}", so it went unverified`))
      const fresh = found.filter(item => item.lens)
      const lowPrior = ({ f }) => f.frequency === 'theoretical' && /^none found/i.test(f.reached_by.trim())
      const single = item => () => readOnlyCall(verifyPrompt(item.f, item.lens, scope, pack), { label: `verify:${item.lens.key}:${tag}`, phase: verifyPhase, schema: VERDICT }).then(v => row(item, v))
      // Batched per lens, so each verifier is briefed from the one lens all its findings fall under.
      const byLens = new Map()
      for (const item of fresh.filter(lowPrior)) byLens.set(item.lens.key, [...(byLens.get(item.lens.key) || []), item])
      const batches = [...byLens.values()]
      const batch = items => async () => {
        const answer = await readOnlyCall(verifyBatchPrompt(items.map(i => i.f), items[0].lens, scope, pack), { label: `verify-batch:${items[0].lens.key}:${tag}`, phase: verifyPhase, schema: VERDICTS })
        if (!answer) return items.map(item => row(item, null))
        // A finding the answer skips, or numbers twice, has no verdict of its own, so it gets its own verifier here:
        // the batch call succeeded, so a resume would replay the same incomplete answer from cache.
        const own = items.map((_, i) => {
          const matches = answer.verdicts.filter(v => v.id === i + 1)
          return matches.length === 1 ? matches[0] : null
        })
        const missing = own.filter(v => !v).length
        if (missing) log(`verify-batch:${items[0].lens.key}:${tag} gave no single verdict for ${missing} of ${items.length} findings; verifying each on its own`)
        return parallel(items.map((item, i) => own[i] ? async () => row(item, own[i]) : single(item)))
      }
      const thunks = [...fresh.filter(item => !lowPrior(item)).map(single), ...batches.map(items => items.length === 1 ? single(items[0]) : batch(items))]
      return [...stray.map(item => row(item, null)), ...(await parallel(thunks)).flat()]
    },
  )).flat().filter(Boolean)
  rows.forEach((r, i) => { r.id = `${tag}-${i + 1}` })
  return { rows, silent }
}

if (BOOKMARK) pack = await makePack(BOOKMARK.base, null, 'pack:r1')
for (let round = 1; round <= MAX_ROUNDS; round++) {
  const { rows, silent } = await reviewRound({ round, tag: `r${round}`, scope, pack, narrow, earlier: table, seen, reviewPhase: 'Review', verifyPhase: 'Verify' })
  rows.forEach(r => { r.round = round })
  silentLenses.push(...silent.map(lens => ({ round, lens })))
  table.push(...rows)
  const fixes = rows.filter(r => r.disposition === 'fix')
  const noted = rows.filter(r => r.disposition === 'note')
  const unverified = rows.filter(r => r.disposition === 'unverified')
  log(`round ${round}: ${rows.length} found, ${fixes.length} fix, ${noted.length} note, ${rows.filter(r => r.disposition === 'drop').length} drop, ${rows.filter(r => r.disposition === 'refuted').length} refuted, ${unverified.length} unverified`)

  if (!FIX) {
    stopReason = `read-only: one round reviewed, nothing changed${silent.length ? `; the ${silent.join(', ')} lens returned nothing` : ''}`
    break
  }
  if (!fixes.length) {
    quiet = true
    if (noted.length) await fixRound(round, [], noted)
    const gaps = [
      ...(silent.length ? [`the ${silent.join(', ')} lens returned nothing`] : []),
      ...(unverified.length ? [`${unverified.length} finding(s) went unverified`] : []),
    ]
    stopReason = `round ${round} found nothing that earns code${gaps.length ? ` among what ran; ${gaps.join(' and ')}` : ''}`
    break
  }
  const report = await fixRound(round, fixes, noted)
  const after = BOOKMARK ? await snapshot(`snapshot:after:r${round}`, 'Snapshot') : null
  narrow = Boolean(reviewedTree && after)
  pack = narrow ? await makePack(reviewedTree, after, `pack:r${round + 1}`) : null
  scope = narrow ? `Only the changes made to ${BOOKMARK.repo} since the tree the last round read, and nothing else: \`git -C "${BOOKMARK.repo}" diff ${reviewedTree} ${after}\`. They are round ${round}'s fixes, and any change another writer made meanwhile, which no round has read; everything outside that diff was already reviewed. The original scope, for context: ${BOOKMARK.called}` : args.scope
  reviewedTree = after
  if (!report) {
    stopReason = `round ${round}'s fixer returned nothing, so none of its fixes were applied`
    break
  }
  if (!fixes.some(r => r.outcome === 'applied')) {
    stopReason = `round ${round}'s fixer applied none of its fixes`
    break
  }
  if (round === MAX_ROUNDS) capped = true
}

// A run that reaches its cap ends with fixes no round reviewed, so on its own it can never record a review. One more
// round reviews them and fixes nothing: when it finds nothing that earns code, the tree it read is the tree that
// exists, and the run counts as converged; what it does find stays in the table for the user, unapplied.
if (capped) {
  const round = MAX_ROUNDS + 1
  const { rows, silent } = await reviewRound({ round, tag: `r${round}`, scope, pack, narrow, earlier: table, seen, reviewPhase: 'Review', verifyPhase: 'Verify' })
  rows.forEach(r => { r.round = round })
  silentLenses.push(...silent.map(lens => ({ round, lens })))
  table.push(...rows)
  const fixes = rows.filter(r => r.disposition === 'fix')
  log(`verify round ${round}: ${rows.length} found, ${fixes.length} fix-class, none applied`)
  quiet = !fixes.length
  stopReason = quiet
    ? `cap of ${MAX_ROUNDS} rounds reached; the verify-only round found nothing that earns code in the last fixes`
    : `cap of ${MAX_ROUNDS} rounds reached; the verify-only round found ${fixes.length} fix-class finding(s), left unapplied`
}

// The bookmark advances past a range only when every part of the run that covers it came back: a silent lens or an
// unverified finding is a gap, and in fix mode so is a loop that stopped with fixes no later round reviewed, or a gate
// that did not pass. Nothing moves on a gap, so the next review covers the same range again.
function bookmarkGap() {
  if (!BOOKMARK) return 'the review-scope hook passed no bookmark, so there is no base to record from'
  if (silentLenses.length) return 'a lens returned nothing'
  if (table.some(r => r.disposition === 'unverified')) return 'a finding went unverified'
  if (!FIX) return null
  if (!quiet) return capped ? `the cap of ${MAX_ROUNDS} rounds was reached and the verify-only round still found fix-class work, so the fixer and the reviewers did not settle` : 'the loop stopped before a round found nothing to fix, so its last fixes were never reviewed'
  if (fixReports.some(({ report }) => !report || report.gate_exit !== (GATE ? 0 : null))) return 'a fix round\'s gate did not pass'
  return null
}

// Runs one command through an agent, since the script itself cannot; the bookmark, the polish snapshots and the revert go through it.
function runCommand(command, label, phase) {
  return call(`${HANDS_OFF} Run this one command and nothing else (on Windows the interpreter is \`python\`, not \`python3\`), then report its exit status and its output verbatim:\n\n${command}`, { label, phase, schema: COMMAND_REPORT })
}


// The path and line count `review_scope.py pack` printed, or null when it failed or either is missing: a round without
// a pack still reviews, only slower.
async function makePack(base, tree, label) {
  const done = await runCommand(`${SCOPE_SCRIPT} pack --repo "${BOOKMARK.repo}" --base ${base}${tree ? ` --tree ${tree}` : ''}`, label, 'Snapshot')
  const lines = done?.exit_status === 0 ? done.output.split('\n').map(l => l.trim()) : []
  const paths = lines.filter(l => l.endsWith('.diff'))
  const counts = lines.map(l => l.match(/^changed-lines: (\d+)$/)).filter(Boolean)
  return paths.length === 1 && counts.length === 1 ? { path: paths[0], changed: Number(counts[0][1]) } : null
}

async function snapshot(label, phase = 'Polish') {
  const done = await runCommand(`${SCOPE_SCRIPT} snapshot --repo "${BOOKMARK.repo}"`, label, phase)
  // A reporting agent may wrap the command's output in its own prose, so the id is the one line that is a tree id.
  const ids = done?.exit_status === 0 ? done.output.split('\n').map(l => l.trim()).filter(l => TREE_ID.test(l)) : []
  return ids.length === 1 ? ids[0] : null
}

// The passes work over the skill's own scope, the whole working tree and unpushed commits, never over args.scope: a
// kept polish is recorded as `mark --polished` over the whole tree, and /wrap-up's change_scope.py then skips both skills
// for every file in it, so a polish narrowed to the review's scope would mark files outside it polished unread.
function polishPrompt(skill, steps) {
  return `${CONTEXT}\n\nReviewed scope: ${args.scope}\n\n${HANDS_OFF}\n\nThe review of that scope has converged. Polish the repo's whole pending change set: read ~/.claude/skills/${skill}/SKILL.md in full and follow its Process over the scope that skill defines — the working tree and the unpushed commits — even where it is wider than the reviewed scope, since the workflow then records the whole tree as polished. Follow it with these differences, which the workflow sets because nobody is there to answer:\n- Run the commands in its Context section yourself; nothing has run them for you.\n- Apply every change the skill would propose instead of asking. Each one is shown to the user afterwards, and a later step reviews them all and reverts the whole polish if any one changed behaviour.\n${steps}\n\nReport every file you changed, one entry per change with one line on what changed and why, and nothing you did not change. Put what the skill would have asked the user, or suggested without doing, in notes.`
}

const CLEAN_STEPS = '- Skip its gate step: the workflow runs the gate once both polish passes are done.'
const DOCS_STEPS = '- Work in its sandbox as it says, then apply the patch it hands back to the repo with `git apply` and confirm with `git status --short` that the files it names changed. A patch that does not apply is reported in notes and left unapplied.\n- The code is already cleaned up; the docs describe it as it now stands.'

function gatePrompt() {
  return `${HANDS_OFF} Run the project's gate from the repo at ${BOOKMARK.repo}, and nothing else. ${gateRun()} Report its exit status, and the last 40 lines of review-gate.log as output.`
}

// A gate can outlast the Bash tool's 10-minute foreground limit, and a workflow agent is made to report the moment its
// turn ends, so one that backgrounded the gate and waited on a Monitor reported while it still ran and the review went
// unrecorded. The wait therefore stays inside the turn. The exit file is written by the command itself, so the status
// read back is the gate's own: no pipe follows it.
function gateRun() {
  return `Start it with run_in_background as exactly \`G=$(git rev-parse --absolute-git-dir) && rm -f "$G/review-gate.exit" && { ${GATE}; } > "$G/review-gate.log" 2>&1; echo $? > "$G/review-gate.exit"\`, then wait for it inside your turn: make repeated foreground Bash calls, each passing a Bash timeout of 600000 so the tool's 120-second default does not move it to the background, and each a Python heredoc that checks every 5 seconds for review-gate.exit in that git dir and returns once it exists or 540 seconds have passed, until the file exists. Never end your turn or use Monitor while it is missing, since ending the turn makes you report before the gate has finished. The exit status is the number in review-gate.exit, and its output is review-gate.log beside it.`
}

// The polish runs only over a review that would otherwise be recorded, so what it adds is left unreviewed, beside any
// note or other writer's change made since `reviewedTree`. Everything it cannot keep — a failed gate, a confirmed
// defect, a lens or a verifier that returned nothing — takes the whole polish back to the tree it started from. A polish pass that returned nothing is the one outcome left
// unreverted, since what it edited is unknown; the run then records no bookmark, so /wrap-up polishes that tree again.
async function polish() {
  const result = { polished: false, kept: false, detail: '', rows: [], notes: [], gap: null }
  if (!FIX) return { ...result, detail: 'not run: read-only' }
  if (reviewGap) return { ...result, detail: `not run: ${reviewGap}` }
  const before = await snapshot('polish:snapshot')
  if (!before) return { ...result, detail: 'not run: the tree could not be snapshotted', gap: 'the polish snapshot failed' }

  // The third entry is the lens the pass's rows carry, matching the `docs` lens shared/review-auto-args.md has callers
  // name, so documentation rows read alike whichever pass found them.
  const passes = [['clean-code', CLEAN_STEPS, 'clean-code'], ['docs-relevance', DOCS_STEPS, 'docs']]
  const reports = []
  for (const [skill, steps, lens] of passes) reports.push([skill, lens, await call(polishPrompt(skill, steps), { label: `polish:${skill}`, phase: 'Polish', schema: POLISH_REPORT })])
  for (const [skill, lens, report] of reports) {
    for (const c of report?.changes || []) result.rows.push({ id: `polish-edit-${result.rows.length + 1}`, round: 'polish', lens, file: c.files.join(', '), files: c.files, summary: c.change, disposition: 'polish', outcome: 'applied', why: null })
    if (report?.notes) result.notes.push({ skill, notes: report.notes })
  }
  const dead = reports.filter(([, , report]) => !report).map(([skill]) => skill)
  // A pass that died may have edited files it never reported, so nothing here can say what to take back.
  if (dead.length) return { ...result, detail: `the ${dead.join(' and ')} polish returned nothing; its edits, if any, are unreviewed in the tree`, gap: 'a polish pass returned nothing' }

  const after = await snapshot('polish:after')
  if (!after) return { ...result, detail: 'the polished tree could not be snapshotted', gap: 'the polish snapshot failed' }
  // The polish review reads from the tree the rounds read, not from `before`: a note a fix round added, and a write
  // another session made since that tree, are in `before` and in no round's diff, so a kept polish would otherwise
  // record them as reviewed unread.
  const base = reviewedTree || before
  if (after === base) return { ...result, polished: true, detail: 'nothing to polish' }

  async function takeBack(reason) {
    // Only the passes' own edits: a polish review finding names a file it read, which the polish may never have touched.
    const edits = result.rows.filter(r => r.disposition === 'polish')
    const files = [...new Set(edits.flatMap(r => r.files))]
    const done = await runCommand(`${SCOPE_SCRIPT} revert --repo "${BOOKMARK.repo}" --tree ${before} ${files.map(f => JSON.stringify(f)).join(' ')}`, 'polish:revert', 'Polish')
    const now = await snapshot('polish:reverted')
    edits.forEach(r => { r.outcome = `reverted: ${reason}` })
    if (done?.exit_status !== 0 || !now) return { ...result, detail: `${reason}; the revert did not complete, so the tree may still hold polish edits nothing reviewed (snapshot before the polish: ${before}): ${done ? done.output.trim() : 'the revert agent returned nothing'}`, gap: 'the polish revert did not restore the reviewed tree' }
    // A file the passes changed without reporting it survives the revert, and so does a peer's write made meanwhile.
    // Neither blocks the bookmark: recordBookmark marks `reviewedTree`, so review_scope.py layout puts that content in
    // follow-up commits, which the next review reads, as shared/commit-grouping.md routes a mid-run handoff.
    if (now !== before) {
      const left = await runCommand(`git -C "${BOOKMARK.repo}" diff --name-only ${before} ${now}`, 'polish:leftover', 'Polish')
      return { ...result, detail: `reverted: ${reason}; still differing from the tree before the polish, outside the reviewed tree and left for the next review: ${left?.exit_status === 0 ? left.output.trim() : `unlisted (git diff ${before} ${now})`}` }
    }
    return { ...result, detail: `reverted: ${reason}` }
  }

  if (GATE) {
    const gate = await call(gatePrompt(), { label: 'polish:gate', phase: 'Polish', schema: COMMAND_REPORT })
    if (gate?.exit_status !== 0) return takeBack(gate ? `the gate failed after the polish:\n${gate.output}` : 'the gate agent returned nothing')
  }

  const scope = `Only the changes made to ${BOOKMARK.repo} since the tree the review read, and nothing else: \`git -C "${BOOKMARK.repo}" diff ${base} ${after}\`. Most are a clean-up pass's edits, and a clean-up must not change behaviour, so any behaviour one changed is a defect, however small. Anything else in that diff — a note a fix round added, or a change another writer made meanwhile — no round has read: review it as an ordinary change.`
  const pack = await makePack(base, after, 'polish:pack')
  const { rows, silent } = await reviewRound({ round: 1, tag: 'polish', scope, pack, narrow: true, earlier: [], seen: new Set(), reviewPhase: 'Polish review', verifyPhase: 'Polish review' })
  result.rows.push(...rows)
  if (silent.length) return takeBack(`the ${silent.join(', ')} lens returned nothing over the polish`)
  if (rows.some(r => r.disposition === 'unverified')) return takeBack('a finding in the polish went unverified')
  // Any confirmed finding, whatever its realism: the triage's note and drop route a rare or unreached case away
  // from code, but nothing runs a fixer after the polish, and a clean-up that changed behaviour at all is not one to keep.
  // This also takes the polish back over a rare or theoretical finding in a note or a peer's write in that diff, which
  // the revert leaves in place: the clean-up is lost and /wrap-up reruns it by hand, and the recorded tree, `reviewedTree`,
  // excludes that content so the next review reads it.
  const defects = rows.filter(r => r.verdict?.real)
  if (defects.length) return takeBack(`the polish review confirmed ${defects.map(r => r.id).join(', ')}`)
  return { ...result, polished: true, kept: true, tree: after, detail: `kept: ${result.rows.filter(r => r.disposition === 'polish').length} change(s), reviewed` }
}

// Taken before the polish adds its own rows: a finding over a polish that was then reverted is no gap in the review.
const reviewGap = bookmarkGap()
const polished = await polish()
table.push(...polished.rows)

async function recordBookmark() {
  const gap = reviewGap || polished.gap
  if (gap) return { recorded: false, detail: `not recorded: ${gap}` }
  // A kept polish's snapshot, whose review read everything since `reviewedTree`, or else `reviewedTree` itself; either
  // holds another writer's change only where a round read it. A null `reviewedTree` falls back to the live tree.
  const reviewed = polished.kept ? polished.tree : reviewedTree
  const tree = reviewed ? ` --tree ${reviewed}` : ''
  const done = await runCommand(`${SCOPE_SCRIPT} mark --repo "${BOOKMARK.repo}" --base ${BOOKMARK.base}${tree}${polished.polished ? ' --polished' : ''}`, 'bookmark', 'Bookmark')
  if (!done) return { recorded: false, detail: 'not recorded: the bookmark agent returned nothing' }
  return { recorded: done.exit_status === 0, detail: done.output }
}

const bookmark = await recordBookmark()

return {
  stop_reason: stopReason,
  bookmark,
  polish: { detail: polished.detail, notes: polished.notes },
  note: 'Present the triage table to the user as a triage, not as "all fixed". Say whether the bookmark was recorded, and why not when it was not, unless the calling skill says where the bookmark is reported; then follow it. Rare and theoretical items are reported with their ratings; another round is not offered by default. An unverified finding is neither confirmed nor disproved, and a lens in silent_lenses was never reviewed: say so rather than counting either as clean. Rows with disposition polish are clean-up edits, kept or reverted as their outcome says; polish.notes holds what the clean-up passes would have asked about.',
  silent_lenses: silentLenses,
  triage: table.map(r => ({
    id: r.id,
    round: r.round,
    lens: r.lens,
    file: r.file,
    finding: r.summary,
    reached_by: r.verdict?.reached_by ?? r.reached_by,
    frequency: r.verdict?.frequency ?? r.frequency,
    cost: r.verdict?.cost_unhandled ?? r.cost_unhandled,
    disposition: r.disposition,
    outcome: r.outcome ?? null,
    why: r.disposition === 'polish' ? null : r.verdict?.reasoning ?? 'the verifier returned nothing, so this finding is neither confirmed nor refuted',
  })),
  fixes: fixReports,
}
