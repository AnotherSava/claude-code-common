// Cases for `claude/workflows/review-auto.js`, the saved workflow automated review loops run through.
//
// What it exists to guarantee is decided in plain code, not by an agent: which verified findings get code, that a
// round finding nothing worth code ends the loop, and that the loop never passes its cap. So the real script runs
// here under Node with the Workflow runtime's globals stubbed — `agent` answers from a scripted table keyed on the
// call's phase and round — and every case asserts on what the script decided and on the prompts it sent.

import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
const SOURCE = readFileSync(join(ROOT, 'claude', 'workflows', 'review-auto.js'), 'utf8')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const failures = []

function check(label, got, want) {
  const a = JSON.stringify(got), b = JSON.stringify(want)
  if (a !== b) failures.push(`  FAIL ${label}: got ${a}, want ${b}`)
}

// The runtime's own semantics, reduced: pipeline runs each item through its stages with no barrier, drops an item whose
// stage throws to null, and runs no later stage for an item whose stage returned null (a tripit run on 2026-10-28 had
// two reviewers die and neither reach the stage that would have listed it silent); parallel resolves a throwing thunk
// to null and never rejects.
async function pipeline(items, ...stages) {
  return Promise.all(items.map(async (item, index) => {
    try {
      let value = item
      for (const stage of stages) {
        value = await stage(value, item, index)
        if (value == null) return null
      }
      return value
    } catch { return null }
  }))
}
async function parallel(thunks) {
  return Promise.all(thunks.map(async thunk => { try { return await thunk() } catch { return null } }))
}

function finding(id, overrides = {}) {
  return { file: `src/${id}.ts`, summary: `defect ${id}`, failure_scenario: `scenario ${id}`, reached_by: 'none found', frequency: 'rare', cost_unhandled: 'cosmetic', ...overrides }
}
function verdict(real, reached, frequency, cost, overrides = {}) {
  return { real, reached, reached_by: reached ? 'call site' : 'none found', frequency, cost_unhandled: cost, duplicates_logic: false, reasoning: 'scripted', ...overrides }
}

// The ids a fix prompt lists, in the `- [r1-2] file: summary` shape the script writes them.
function promptIds(prompt) {
  return [...prompt.matchAll(/^- \[(r\d+-\d+)\]/gm)].map(m => m[1])
}

// `reviews[round]` is the findings list every lens returns that round, and `reviews.polish` what the polish review finds;
// `verdicts[summary]` is the skeptic's answer, and a summary missing from it gets null, as a skipped or dead verifier
// does. The fixer applies every id it is given unless `fixer` says otherwise. `reviewer(lens, round)` and
// `verifier(summary, round)` override an answer when they return anything but undefined: return null, or throw, as the
// runtime can. `polish` scripts the polish phase; by default it changes nothing.
const BEFORE = 'b'.repeat(40), AFTER = 'a'.repeat(40)
async function run(args, reviews, verdicts, { fixer, reviewer, verifier, polish = {} } = {}) {
  const calls = []
  // The last tree a fix round's snapshot returned: the polish starts from it unless `polish.before` scripts another
  // writer's change since, as it does in a run where nothing else writes.
  let latest = BEFORE
  async function agent(prompt, opts) {
    calls.push({ prompt, ...opts })
    opts = { ...opts, label: opts.label.replace(/:retry$/, '') }
    const round = opts.label.endsWith(':polish') ? 'polish' : Number((opts.label.match(/:r(\d+)$/) || [])[1])
    if (opts.phase === 'Polish') {
      const step = opts.label.slice('polish:'.length)
      const tree = t => ({ exit_status: 0, output: `${t}\n` })
      const before = polish.before ?? latest
      if (step === 'snapshot') return tree(before)
      if (step === 'after') return tree(polish.after ?? before)
      if (step === 'reverted') return tree(polish.reverted ?? before)
      if (step === 'revert') return 'revert' in polish ? polish.revert : { exit_status: 0, output: 'reverted' }
      if (step === 'leftover') return { exit_status: 0, output: 'notes/peer.md\n' }
      if (step === 'gate') return 'gate' in polish ? polish.gate : { exit_status: 0, output: 'ok' }
      if (step in (polish.passes || {})) return polish.passes[step]
      return { changes: [], notes: '' }
    }
    if (opts.phase === 'Review' || (opts.phase === 'Polish review' && opts.label.startsWith('review:'))) {
      const lens = opts.label.split(':')[1]
      if (reviewer) { const answer = reviewer(lens, round); if (answer !== undefined) return answer }
      return { findings: reviews[round] || [] }
    }
    if ((opts.phase === 'Verify' || opts.phase === 'Polish review') && opts.label.startsWith('verify-batch:')) {
      const answers = [...prompt.matchAll(/^\[(\d+)\] Finding: (.*)$/gm)].map(([, id, summary]) => {
        const answer = verifier ? verifier(summary, round, opts.label) : undefined
        const v = answer !== undefined ? answer : verdicts[summary] || null
        return v && { id: Number(id), ...v }
      })
      return { verdicts: answers.filter(Boolean) }
    }
    if (opts.phase === 'Verify' || opts.phase === 'Polish review') {
      const summary = (prompt.match(/Finding: (.*)/) || [])[1]
      if (verifier) { const answer = verifier(summary, round, opts.label); if (answer !== undefined) return answer }
      return verdicts[summary] || null
    }
    // After each fixer the workflow snapshots the tree; the next round's diff runs from the tree before to this one.
    if (opts.phase === 'Snapshot') {
      const done = 'snapshot' in polish ? polish.snapshot(opts.label) : { exit_status: 0, output: `${'d'.repeat(40)}\n` }
      if (opts.label.startsWith('snapshot:') && done?.exit_status === 0) latest = done.output.trim()
      return done
    }
    if (opts.phase === 'Fix') return fixer ? fixer(prompt, round) : { applied: promptIds(prompt).map(id => ({ id, change: 'done' })), skipped: [], gate_exit: 0, gate_tail: 'ok' }
    if (opts.phase === 'Bookmark') return { exit_status: 0, output: 'recorded: scripted' }
    throw new Error(`unexpected phase ${opts.phase}`)
  }
  const logs = []
  const body = SOURCE.replace(/^export const meta/m, 'const meta')
  const script = new AsyncFunction('agent', 'pipeline', 'parallel', 'phase', 'log', 'args', body)
  const result = await script(agent, pipeline, parallel, () => {}, line => logs.push(line), args)
  return { result, calls, logs }
}

const LENSES = [{ key: 'bugs', prompt: 'find bugs' }]
const ARGS = { scope: 'the diff', lenses: LENSES, context: 'Repo: scratch.', gate: 'bash .claude/commit-checks.sh' }

async function triageAndStop() {
  const reviews = {
    1: [
      finding('common', { frequency: 'common', cost_unhandled: 'recoverable' }),
      finding('rare'),
      finding('unreached-severe', { cost_unhandled: 'data_loss' }),
      finding('false'),
      finding('theoretical-severe', { frequency: 'theoretical', cost_unhandled: 'crash' }),
      finding('theoretical-cosmetic', { frequency: 'theoretical' }),
      finding('rare-duplication'),
      finding('unreached-duplication'),
    ],
    2: [finding('common'), finding('round-two-rare')],
  }
  const verdicts = {
    'defect common': verdict(true, true, 'common', 'recoverable'),
    'defect rare': verdict(true, true, 'rare', 'cosmetic'),
    'defect unreached-severe': verdict(true, false, 'rare', 'data_loss'),
    'defect false': verdict(false, true, 'common', 'crash'),
    'defect theoretical-severe': verdict(true, true, 'theoretical', 'crash'),
    'defect theoretical-cosmetic': verdict(true, true, 'theoretical', 'cosmetic'),
    'defect rare-duplication': verdict(true, true, 'rare', 'cosmetic', { duplicates_logic: true }),
    // reached_by is overridden because the helper derives 'none found' from reached=false, and a fix-class item
    // carrying that string would make the 'verifier's evidence, not the reviewer's' check below pass vacuously.
    // It is also what a verifier marking a duplication would actually write: the copies are there to point at.
    'defect unreached-duplication': verdict(true, false, 'rare', 'cosmetic', { duplicates_logic: true, reached_by: 'both copies are in the source' }),
    'defect round-two-rare': verdict(true, true, 'rare', 'recoverable'),
  }
  const { result, calls } = await run(ARGS, reviews, verdicts)
  const disposition = Object.fromEntries(result.triage.map(r => [r.finding, r.disposition]))
  check('common and reached is fixed', disposition['defect common'], 'fix')
  check('rare and cosmetic gets a warning or doc line', disposition['defect rare'], 'note')
  check('no evidence anyone reaches it is dropped, however severe', disposition['defect unreached-severe'], 'drop')
  check('untrue is refuted', disposition['defect false'], 'refuted')
  check('reached with a severe cost is fixed even when theoretical', disposition['defect theoretical-severe'], 'fix')
  check('theoretical and cosmetic is dropped', disposition['defect theoretical-cosmetic'], 'drop')
  // Same ratings as 'defect rare' above, which warns: the flag is the only difference, so this pins the flag.
  check('a duplication is fixed on the same ratings that warn without it', disposition['defect rare-duplication'], 'fix')
  // Same ratings as 'defect unreached-severe' above, which drops. The copies are in the source whether or not their
  // divergence has fired yet, so the flag has to sit above the reached test and not merely above frequency.
  check('a duplication is fixed even where nothing reaches the divergence', disposition['defect unreached-duplication'], 'fix')
  check('a finding seen in round one is not verified again', result.triage.filter(r => r.finding === 'defect common').length, 1)
  check('round two with nothing fix-class stops the loop', result.stop_reason, 'round 2 found nothing that earns code')

  const fixes = calls.filter(c => c.phase === 'Fix')
  check('one fix call per round', fixes.length, 2)
  const first = fixes[0].prompt
  check('round one fix names the fix-class items', ['defect common', 'defect theoretical-severe'].every(s => first.includes(s)), true)
  check('round one fix carries no dropped or refuted item', ['defect unreached-severe', 'defect false', 'defect theoretical-cosmetic'].some(s => first.includes(s)), false)
  check('a warn item reaches the fixer as a log line or doc sentence only', first.includes('add only a log line or a sentence in the docs') && first.includes('defect rare'), true)
  check('round two fix is warn-only', fixes[1].prompt.includes('defect round-two-rare') && !fixes[1].prompt.includes('Fix these confirmed defects'), true)
  check('the fixer gets the verifier\'s evidence, not the reviewer\'s', first.includes('reached by: call site') && first.includes("verifier's reasoning: scripted") && !first.includes('reached by: none found'), true)
  check('the gate runs by exit status', first.includes('bash .claude/commit-checks.sh') && first.includes('exit status'), true)
  const roundTwoReviews = calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2'))
  check('round two reviewers are told what round one fixed', roundTwoReviews.every(c => c.prompt.includes('- [fix, applied] src/common.ts: defect common')), true)
  check('and what it warned on, dropped and refuted, so a rewording is not re-verified', roundTwoReviews.every(c => ['- [note, applied] src/rare.ts', '- [drop] src/unreached-severe.ts', '- [refuted] src/false.ts', '- [drop] src/theoretical-cosmetic.ts'].every(s => c.prompt.includes(s))), true)
  check('every fix- and note-class row records that the fixer applied it', result.triage.filter(r => r.disposition === 'fix' || r.disposition === 'note').every(r => r.outcome === 'applied'), true)
  check('every agent prompt forbids launching an app', calls.every(c => c.prompt.includes('Never deploy, start, restart or stop any app')), true)
  check('every review and verify prompt is read-only', calls.filter(c => c.phase !== 'Fix').every(c => c.prompt.includes('You are read-only')), true)
}

async function stopsAfterQuietRound() {
  const { result, calls } = await run(ARGS, { 1: [finding('only-rare')] }, { 'defect only-rare': verdict(true, true, 'rare', 'cosmetic') })
  check('a first round with nothing fix-class stops there', result.stop_reason, 'round 1 found nothing that earns code')
  check('so the reviewers run once', calls.filter(c => c.phase === 'Review').length, LENSES.length)
}

async function nothingFoundCallsNoFixer() {
  const { result, calls } = await run(ARGS, { 1: [] }, {})
  check('no findings means no fix call', calls.filter(c => c.phase === 'Fix').length, 0)
  check('and an empty triage table', result.triage, [])
}

async function capsAtDefaultRounds() {
  const rounds = Array.from({ length: 11 }, (_, i) => i + 1)
  const always = n => [finding(`fix-${n}`, { frequency: 'common', cost_unhandled: 'crash' })]
  const verdicts = Object.fromEntries(rounds.map(n => [`defect fix-${n}`, verdict(true, true, 'common', 'crash')]))
  const { result, calls } = await run({ ...ARGS, lenses: [LENSES[0], { key: 'perf', prompt: 'find slow code' }] }, Object.fromEntries([...rounds, 12].map(n => [n, always(n)])), verdicts)
  check('the loop stops at the default cap of 10 while fix-class findings keep coming', result.stop_reason, 'cap of 10 rounds reached; the verify-only round found 1 fix-class finding(s), left unapplied')
  check('the cap is followed by one verify round of reviewers', calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r11')).length, 2)
  check('which fixes nothing', calls.some(c => c.phase === 'Fix' && c.label.endsWith(':r11')), false)
  check('and is not followed by another round', calls.some(c => c.label.endsWith(':r12')), false)
  check('its finding stays in the table, unapplied', result.triage.find(r => r.finding === 'defect fix-11')?.outcome ?? null, null)
}

async function laterRoundsReviewTheFixDiff() {
  const fixed = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT)
  const second = fixed.calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2'))
  check('round two reviews only the diff round one\'s fixes made', second.length > 0 && second.every(c => c.prompt.includes(`diff ${BEFORE} ${'d'.repeat(40)}`)), true)
  check('round one still reviews the whole scope', fixed.calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r1')).every(c => c.prompt.includes('Scope: the diff\n')), true)
  const widened = await run({ ...ARGS, scope: 'the diff\n\nAlso in scope: commit 1234', review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT)
  const reviewsOf = round => widened.calls.filter(c => c.phase === 'Review' && c.label.endsWith(`:r${round}`))
  check('round two quotes the scope as called, without the commits the hook appended', [reviewsOf(1).every(c => c.prompt.includes('Also in scope')), reviewsOf(2).length > 0 && reviewsOf(2).every(c => !c.prompt.includes('Also in scope'))], [true, true])

  const blind = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT, { polish: { snapshot: () => ({ exit_status: 1, output: 'failed' }) } })
  check('a failed snapshot falls back to the whole scope', blind.calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2')).every(c => c.prompt.includes('Scope: the diff\n')), true)

  const unbooked = await run(ARGS, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT)
  check('without a bookmark no snapshot is taken and round two reviews the whole scope', [unbooked.calls.some(c => c.phase === 'Snapshot'), unbooked.calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2')).every(c => c.prompt.includes('Scope: the diff\n'))], [false, true])
}

// A snapshot is the whole working tree, so a write another session makes between two rounds is in the next fixer's
// snapshot; only a diff starting where the last one ended puts it in front of a round.
async function writesBetweenRoundsAreReviewed() {
  const trees = { 'snapshot:after:r1': '1'.repeat(40), 'snapshot:after:r2': '2'.repeat(40) }
  const snapshot = label => ({ exit_status: 0, output: `${trees[label] ?? 'f'.repeat(40)}\n` })
  const verdicts = { 'defect fix-1': verdict(true, true, 'common', 'crash'), 'defect fix-2': verdict(true, true, 'common', 'crash') }
  const { result, calls } = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [finding('fix-1', { frequency: 'common' })], 2: [finding('fix-2', { frequency: 'common' })], 3: [] }, verdicts, { polish: { snapshot } })
  const scopeOf = round => calls.filter(c => c.phase === 'Review' && c.label.endsWith(`:r${round}`)).map(c => c.prompt.includes(`diff ${round === 2 ? BEFORE : trees['snapshot:after:r1']} ${trees[`snapshot:after:r${round - 1}`]}`))
  check('each later round reads from the tree the round before it read', [scopeOf(2), scopeOf(3)], [[true], [true]])
  check('and the bookmark records the last fixer\'s snapshot', bookmarkCalls(calls)[0]?.prompt.includes(`--tree ${trees['snapshot:after:r2']}`), true)
  check('no snapshot is taken before a fixer', calls.some(c => c.label.startsWith('snapshot:before:')), false)
  check('the run is recorded', result.bookmark.recorded, true)

  const noted = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [finding('only-rare')] }, { 'defect only-rare': verdict(true, true, 'rare', 'cosmetic') }, { polish: { before: 'e'.repeat(40) } })
  const polishReview = noted.calls.filter(c => c.phase === 'Polish review' && c.label.startsWith('review:'))
  check('a note, or another writer\'s change, since the reviewed tree is read by the polish review even with nothing polished', [polishReview.length, polishReview.every(c => c.prompt.includes(`diff ${BEFORE} ${'e'.repeat(40)}`))], [LENSES.length, true])
  check('which then records the tree it read', markPrompt(noted.calls).includes(`--tree ${'e'.repeat(40)} --polished`), true)
  const refused = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [], polish: [finding('behaviour', { frequency: 'common' })] }, { 'defect behaviour': verdict(true, true, 'common', 'recoverable') }, { polish: { before: 'e'.repeat(40) } })
  check('a defect found there leaves the bookmark at the tree the rounds read', [markPrompt(refused.calls).includes(`--tree ${BEFORE}`), markPrompt(refused.calls).includes('--polished')], [true, false])
}

async function noGate() {
  const { calls } = await run({ ...ARGS, gate: undefined }, { 1: [finding('g', { frequency: 'common' })] }, { 'defect g': verdict(true, true, 'common', 'recoverable') })
  check('without a gate the fixer is told to report it as not run', calls.find(c => c.phase === 'Fix').prompt.includes('No gate command was given'), true)
}

async function refusesBadArgs() {
  for (const [label, args] of [['no args', undefined], ['no scope', { lenses: LENSES }], ['no lenses', { scope: 'x', lenses: [] }], ['a lens without a prompt', { scope: 'x', lenses: [{ key: 'k' }] }]]) {
    let threw = false
    try { await run(args, {}, {}) } catch { threw = true }
    check(`refuses ${label}`, threw, true)
  }
}

const FIXABLE = finding('fixable', { frequency: 'common', cost_unhandled: 'crash' })
const FIXABLE_VERDICT = { 'defect fixable': verdict(true, true, 'common', 'crash') }

async function unverifiedIsNotRefuted() {
  const reviews = { 1: [FIXABLE, finding('dead-verifier', { cost_unhandled: 'data_loss' })], 2: [finding('dead-verifier', { cost_unhandled: 'data_loss' })] }
  const verifier = (summary, round) => summary === 'defect dead-verifier' ? (round === 1 ? null : verdict(true, true, 'rare', 'data_loss')) : undefined
  const { result, calls } = await run(ARGS, reviews, FIXABLE_VERDICT, { verifier })
  const rows = result.triage.filter(r => r.finding === 'defect dead-verifier')
  check('a finding whose verifier returned nothing is unverified, not refuted', rows[0].disposition, 'unverified')
  check('and its row says it was neither confirmed nor refuted', rows[0].why.includes('neither confirmed nor refuted'), true)
  check('and it does not reach the fixer', calls.find(c => c.phase === 'Fix').prompt.includes('defect dead-verifier'), false)
  check('round two reviewers are asked to report it again', calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2')).every(c => c.prompt.includes('never verified, so report them again if they still hold:\n- src/dead-verifier.ts: defect dead-verifier')), true)
  check('so a later round verifies it', rows.map(r => r.disposition), ['unverified', 'fix'])
}

async function verifierThatThrows() {
  const verifier = summary => { if (summary === 'defect thrown') throw new Error('budget spent') }
  const { result } = await run(ARGS, { 1: [finding('thrown', { frequency: 'common' })] }, {}, { verifier })
  check('a verifier that throws leaves the finding in the table as unverified', result.triage.map(r => r.disposition), ['unverified'])
  check('and the round says it went unverified rather than clean', result.stop_reason, 'round 1 found nothing that earns code among what ran; 1 finding(s) went unverified')
}

async function deadFixerStopsTheLoop() {
  for (const [label, fixer] of [['returns nothing', () => null], ['throws', () => { throw new Error('budget spent') }]]) {
    const { result, calls } = await run(ARGS, { 1: [FIXABLE], 2: [finding('later', { frequency: 'common' })] }, FIXABLE_VERDICT, { fixer })
    check(`a fixer that ${label} ends the loop`, result.stop_reason, `round 1's fixer returned nothing, so none of its fixes were applied`)
    check(`so no round two reviewer is told a fix was applied (fixer ${label})`, calls.some(c => c.label.endsWith(':r2')), false)
    check(`and the row says the fix was not applied (fixer ${label})`, result.triage[0].outcome, 'not applied: the fixer returned nothing')
  }
}

async function skippedFixIsNotReportedAsFixed() {
  const reviews = { 1: [FIXABLE, finding('declined', { frequency: 'common' })], 2: [] }
  const verdicts = { ...FIXABLE_VERDICT, 'defect declined': verdict(true, true, 'common', 'recoverable') }
  const fixer = () => ({ applied: [{ id: 'r1-1', change: 'done' }], skipped: [{ id: 'r1-2', why: 'already handled' }], gate_exit: 0, gate_tail: 'ok' })
  const { result, calls } = await run(ARGS, reviews, verdicts, { fixer })
  const review = calls.find(c => c.phase === 'Review' && c.label.endsWith(':r2')).prompt
  check('round two is told the applied fix was applied', review.includes('- [fix, applied] src/fixable.ts'), true)
  check('and the skipped one was skipped, with the reason', review.includes('- [fix, skipped: already handled] src/declined.ts'), true)
  check('the skipped row carries the outcome', result.triage.find(r => r.finding === 'defect declined').outcome, 'skipped: already handled')

  const none = await run(ARGS, reviews, verdicts, { fixer: () => ({ applied: [], skipped: [{ id: 'r1-1', why: 'x' }], gate_exit: 0, gate_tail: 'ok' }) })
  check('a fixer that applies nothing ends the loop', none.result.stop_reason, `round 1's fixer applied none of its fixes`)
  check('and an item it neither applied nor skipped says so', none.result.triage.find(r => r.finding === 'defect declined').outcome, 'not applied: the fixer did not report it')
}

async function silentLensIsReported() {
  const lenses = [{ key: 'a', prompt: 'x' }, { key: 'b', prompt: 'y' }]
  for (const [label, answer] of [['returns nothing', () => null], ['throws', () => { throw new Error('budget spent') }]]) {
    const reviewer = lens => lens === 'b' ? answer() : undefined
    const { result, logs } = await run({ ...ARGS, lenses }, { 1: [finding('only-rare')] }, { 'defect only-rare': verdict(true, true, 'rare', 'cosmetic') }, { reviewer })
    check(`a lens whose reviewer ${label} is listed`, result.silent_lenses, [{ round: 1, lens: 'b' }])
    check(`and the round does not call itself clean (reviewer ${label})`, result.stop_reason, 'round 1 found nothing that earns code among what ran; the b lens returned nothing')
    check(`and the log names it (reviewer ${label})`, logs.some(l => l.includes('the b reviewer returned nothing')), true)
  }

  const BOOKMARKED = { ...ARGS, lenses, review_bookmark: BOOKMARK }
  const dead = await run(BOOKMARKED, { 1: [] }, {}, { reviewer: lens => lens === 'b' ? null : undefined })
  check('a dead reviewer in a round that found nothing still makes it a gap', dead.result.stop_reason, 'round 1 found nothing that earns code among what ran; the b lens returned nothing')
  check('so the bookmark is not recorded', dead.result.bookmark.detail, 'not recorded: a lens returned nothing')
  check('and the polish does not run', dead.calls.some(c => c.phase === 'Polish'), false)

  let drops = 0
  const once = await run(BOOKMARKED, { 1: [] }, {}, { reviewer: lens => lens === 'b' && !drops++ ? null : undefined })
  check('a reviewer that dies once is retried', once.calls.filter(c => c.label === 'review:b:r1:retry').length, 1)
  check('and a retry that answers leaves no silent lens', once.result.silent_lenses, [])
}

// What the review-scope hook passes. The workflow only ever reads it, so any strings do.
// The launch snapshot is the tree the polish starts from by default, as it is when nothing else wrote during the run.
const BOOKMARK = { repo: '/scratch/repo', base: 'b45e', tree: BEFORE, called: 'the diff' }
const bookmarkCalls = calls => calls.filter(c => c.phase === 'Bookmark')

async function readOnly() {
  const reviews = { 1: [FIXABLE, finding('rare')], 2: [finding('never-reviewed')] }
  const verdicts = { ...FIXABLE_VERDICT, 'defect rare': verdict(true, true, 'rare', 'cosmetic') }
  const { result, calls } = await run({ ...ARGS, fix: false, review_bookmark: BOOKMARK }, reviews, verdicts)
  check('read-only sends nothing to a fixer, not even a warn line', calls.filter(c => c.phase === 'Fix').length, 0)
  check('read-only runs one round', calls.some(c => c.label.endsWith(':r2')), false)
  check('and says so', result.stop_reason, 'read-only: one round reviewed, nothing changed')
  check('a fix-class finding is still triaged as one', result.triage.find(r => r.finding === 'defect fixable').disposition, 'fix')
  check('a complete read-only review is recorded', result.bookmark.recorded, true)
  const mark = bookmarkCalls(calls)[0]?.prompt || ''
  check('against the tree at launch, since nothing it ran changed the tree', mark.includes(`mark --repo "/scratch/repo" --base b45e --tree ${BEFORE}`), true)
}

async function readOnlyGapIsNotRecorded() {
  const verifier = () => null
  const { result, calls } = await run({ ...ARGS, fix: false, review_bookmark: BOOKMARK }, { 1: [FIXABLE] }, {}, { verifier })
  check('an unverified finding keeps the bookmark where it was', result.bookmark.recorded, false)
  check('without asking an agent to record anything', bookmarkCalls(calls).length, 0)
  check('and the reason is given', result.bookmark.detail, 'not recorded: a finding went unverified')
}

async function noBookmarkPassed() {
  const { result, calls } = await run(ARGS, { 1: [] }, {})
  check('with no bookmark from the hook nothing is recorded', [result.bookmark.recorded, bookmarkCalls(calls).length], [false, 0])
}

async function fixModeRecording() {
  const clean = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {})
  check('a fix-mode run whose first round is quiet records the launch tree', bookmarkCalls(clean.calls)[0]?.prompt.includes(`--tree ${BEFORE}`), true)

  const fixed = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT)
  check('after fixes a quiet round records', fixed.result.bookmark.recorded, true)
  check('the tree the last fixer\'s snapshot saw, not the live one', bookmarkCalls(fixed.calls)[0]?.prompt.includes(`--tree ${'d'.repeat(40)}`), true)
  const blind = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT, { polish: { snapshot: () => ({ exit_status: 1, output: 'failed' }) } })
  check('a failed fix snapshot falls back to the live tree', bookmarkCalls(blind.calls)[0]?.prompt.includes('--tree'), false)

  const always = n => [finding(`fix-${n}`, { frequency: 'common', cost_unhandled: 'crash' })]
  const verdicts = Object.fromEntries([1, 2].map(n => [`defect fix-${n}`, verdict(true, true, 'common', 'crash')]))
  const capped = await run({ ...ARGS, review_bookmark: BOOKMARK, rounds: 2 }, { 1: always(1), 2: always(2), 3: always(3) }, { ...verdicts, 'defect fix-3': verdict(true, true, 'common', 'crash') })
  check('a loop whose verify round still finds fix-class work is not recorded', [capped.result.bookmark.recorded, bookmarkCalls(capped.calls).length], [false, 0])

  const settled = await run({ ...ARGS, review_bookmark: BOOKMARK, rounds: 2 }, { 1: always(1), 2: always(2), 3: [] }, verdicts)
  check('a loop whose verify round is quiet after the cap records the review', settled.result.bookmark.recorded, true)
  check('and says the cap was reached and verified', settled.result.stop_reason, 'cap of 2 rounds reached; the verify-only round found nothing that earns code in the last fixes')

  const fixer = prompt => ({ applied: promptIds(prompt).map(id => ({ id, change: 'done' })), skipped: [], gate_exit: 1, gate_tail: 'FAILED' })
  const red = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT, { fixer })
  check('a failed gate is not recorded', red.result.bookmark.detail, "not recorded: a fix round's gate did not pass")
}

const polishCalls = (calls, step) => calls.filter(c => c.label === `polish:${step}`)
const markPrompt = calls => bookmarkCalls(calls)[0]?.prompt || ''
const CHANGED = { 'clean-code': { changes: [{ files: ['src/app.ts'], change: 'removed a dead helper' }], notes: '' }, 'docs-relevance': { changes: [{ files: ['README.md'], change: 'renamed the flag' }], notes: 'a page per command would help' } }

async function polishKept() {
  const { result, calls } = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, passes: CHANGED } })
  check('a converged review is polished, clean-code before docs', calls.filter(c => c.phase === 'Polish' && /clean-code|docs-relevance/.test(c.label)).map(c => c.label), ['polish:clean-code', 'polish:docs-relevance'])
  check('each pass is told to apply without asking and to follow its skill', ['clean-code', 'docs-relevance'].every(k => polishCalls(calls, k)[0].prompt.includes(`~/.claude/skills/${k}/SKILL.md`) && polishCalls(calls, k)[0].prompt.includes('instead of asking')), true)
  check('each pass works over the whole pending change set, not the review scope', ['clean-code', 'docs-relevance'].every(k => polishCalls(calls, k)[0].prompt.includes('the working tree and the unpushed commits') && !polishCalls(calls, k)[0].prompt.includes('\nScope: ')), true)
  check('the gate runs once over the polish', polishCalls(calls, 'gate').length, 1)
  const reviews = calls.filter(c => c.phase === 'Polish review' && c.label.startsWith('review:'))
  check('every lens reviews the diff from the tree the review read, here the polish alone', reviews.length === LENSES.length && reviews.every(c => c.prompt.includes(`diff ${BEFORE} ${AFTER}`)), true)
  check('and is read-only', reviews.every(c => c.prompt.includes('You are read-only')), true)
  check('nothing is reverted', polishCalls(calls, 'revert').length, 0)
  check('the polish rows are in the table as applied', result.triage.filter(r => r.disposition === 'polish').map(r => [r.lens, r.file, r.outcome]), [['clean-code', 'src/app.ts', 'applied'], ['docs', 'README.md', 'applied']])
  check('with what a pass would have asked about', result.polish.notes, [{ skill: 'docs-relevance', notes: 'a page per command would help' }])
  check('the bookmark records the polished snapshot', markPrompt(calls).endsWith(`--tree ${AFTER} --polished`), true)
  check('and says it was kept', result.polish.detail, 'kept: 2 change(s), reviewed')
}

async function polishNothingToDo() {
  const { result, calls } = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {})
  check('a polish that changed nothing skips the gate and the review', [polishCalls(calls, 'gate').length, calls.filter(c => c.phase === 'Polish review').length], [0, 0])
  check('and still counts as polished, against the launch tree', markPrompt(calls).includes(`--tree ${BEFORE} --polished`), true)
  check('and says so', result.polish.detail, 'nothing to polish')
}

async function polishTakenBack() {
  const cases = [
    ['a failed gate', { gate: { exit_status: 1, output: 'FAILED' } }, {}, {}],
    ['a gate agent that returned nothing', { gate: null }, {}, {}],
    ['a confirmed defect', {}, { polish: [finding('behaviour', { frequency: 'common' })] }, { 'defect behaviour': verdict(true, true, 'common', 'recoverable') }],
    ['a confirmed defect rated rare', {}, { polish: [finding('behaviour', { frequency: 'rare' })] }, { 'defect behaviour': verdict(true, true, 'rare', 'recoverable') }],
    ['a confirmed defect nobody reaches', {}, { polish: [finding('behaviour', { frequency: 'theoretical' })] }, { 'defect behaviour': verdict(true, false, 'theoretical', 'recoverable') }],
    ['an unverified finding', {}, { polish: [finding('unsure')] }, {}],
  ]
  for (const [label, polish, reviews, verdicts] of cases) {
    const { result, calls } = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [], ...reviews }, verdicts, { polish: { after: AFTER, passes: CHANGED, ...polish } })
    const revert = polishCalls(calls, 'revert')[0]?.prompt || ''
    check(`${label} reverts every file the polish changed, and only those`, revert.endsWith(`revert --repo "/scratch/repo" --tree ${BEFORE} "src/app.ts" "README.md"`), true)
    check(`${label} marks every polish row reverted`, result.triage.filter(r => r.disposition === 'polish').every(r => r.outcome.startsWith('reverted: ')), true)
    check(`${label} marks no finding row reverted`, result.triage.filter(r => r.round === 'polish' && r.disposition !== 'polish').some(r => String(r.outcome).startsWith('reverted: ')), false)
    check(`${label} records the reviewed tree, unpolished`, [result.bookmark.recorded, markPrompt(calls).includes(`--tree ${BEFORE}`), markPrompt(calls).includes('--polished')], [true, true, false])
  }
  const silent = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, passes: CHANGED }, reviewer: (lens, round) => round === 'polish' ? null : undefined })
  check('a lens silent over the polish reverts it too', silent.result.polish.detail, 'reverted: the bugs lens returned nothing over the polish')
  const wide = { 'clean-code': { changes: [{ files: ['src/a.ts', 'src/b.ts'], change: 'renamed a helper' }], notes: '' }, 'docs-relevance': { changes: [], notes: '' } }
  const spread = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, passes: wide, gate: { exit_status: 1, output: 'FAILED' } } })
  check('one polish edit spanning two files reverts each of them by its own path', (polishCalls(spread.calls, 'revert')[0]?.prompt || '').endsWith(`--tree ${BEFORE} "src/a.ts" "src/b.ts"`), true)
  check('and its row names both', spread.result.triage.find(r => r.disposition === 'polish')?.file, 'src/a.ts, src/b.ts')
  const confirmed = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [], polish: [finding('behaviour', { frequency: 'common' })] }, { 'defect behaviour': verdict(true, true, 'common', 'recoverable') }, { polish: { after: AFTER, passes: CHANGED } })
  check('the confirmed defect is in the table beside the polish it took back', confirmed.result.triage.find(r => r.finding === 'defect behaviour')?.round, 'polish')
  check('the polish edits and the polish review findings carry distinct ids', new Set(confirmed.result.triage.map(r => r.id)).size, confirmed.result.triage.length)
  check('and no fixer is sent after it', confirmed.calls.filter(c => c.phase === 'Fix').length, 0)
}

async function polishRevertIncomplete() {
  const failed = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, revert: { exit_status: 1, output: 'restore failed' }, passes: CHANGED, gate: { exit_status: 1, output: 'FAILED' } } })
  check('a revert that fails is not recorded', [failed.result.bookmark.detail, bookmarkCalls(failed.calls).length], ['not recorded: the polish revert did not restore the reviewed tree', 0])
  const peer = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, reverted: 'c'.repeat(40), passes: CHANGED, gate: { exit_status: 1, output: 'FAILED' } } })
  check('a revert that leaves another writer\'s change still records the reviewed tree, unpolished', [peer.result.bookmark.recorded, markPrompt(peer.calls).includes(`--tree ${BEFORE}`), markPrompt(peer.calls).includes('--polished')], [true, true, false])
  check('and names what it left for the next review', peer.result.polish.detail.endsWith('left for the next review: notes/peer.md'), true)
}

async function deadPolishPass() {
  const { result, calls } = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, passes: { ...CHANGED, 'clean-code': null } } })
  check('a pass that returned nothing is not reverted, since what it edited is unknown', polishCalls(calls, 'revert').length, 0)
  check('and the run is not recorded', result.bookmark.detail, 'not recorded: a polish pass returned nothing')
  check('and the polish says the edits are unreviewed', result.polish.detail.includes('unreviewed'), true)
}

async function polishOnlyAfterCleanReview() {
  const readOnly = await run({ ...ARGS, fix: false, review_bookmark: BOOKMARK }, { 1: [] }, {})
  check('read-only never polishes', readOnly.calls.filter(c => c.phase === 'Polish').length, 0)
  const gap = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [finding('thrown', { frequency: 'common' })] }, {})
  check('a review with a gap is not polished', [gap.calls.filter(c => c.phase === 'Polish').length, gap.result.polish.detail], [0, 'not run: a finding went unverified'])
  const noGate = await run({ ...ARGS, gate: undefined, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: { after: AFTER, passes: CHANGED } })
  check('without a gate the polish goes straight to its review', [polishCalls(noGate.calls, 'gate').length, noGate.result.polish.detail], [0, 'kept: 2 change(s), reviewed'])
}

async function fixerChecksItsOwnDiff() {
  const lenses = [{ key: 'bugs', prompt: 'find bugs' }, { key: 'docs', prompt: 'find stale docs' }]
  const { calls } = await run({ ...ARGS, lenses }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT)
  const fix = calls.find(c => c.phase === 'Fix').prompt
  check('the fixer re-reads its diff through every lens before reporting', fix.includes('read your own diff through each') && fix.includes('- bugs: find bugs') && fix.includes('- docs: find stale docs'), true)
}

// The pack is a path ending .diff; anything else the pack agent prints, or a failure, leaves the round without one.
const packed = changed => ({ snapshot: label => label.startsWith('pack:') ? { exit_status: 0, output: `/g/review-pack/${label.slice(5)}.diff\nchanged-lines: ${changed}\n` } : { exit_status: 0, output: `${'d'.repeat(40)}\n` } })
const PACKED = packed(40)

async function reviewerCountFollowsDiffSize() {
  const lenses = [{ key: 'bugs', prompt: 'find bugs' }, { key: 'docs', prompt: 'find stale docs' }]
  const tagged = { ...finding('second-round'), lens: 'docs' }
  const { result, calls } = await run({ ...ARGS, lenses, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [tagged] }, { ...FIXABLE_VERDICT, 'defect second-round': verdict(true, false, 'rare', 'cosmetic') })
  const r1 = calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r1')).map(c => c.label).sort()
  const r2 = calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2'))
  check('round one runs one reviewer per lens', r1, ['review:bugs:r1', 'review:docs:r1'])
  check('a fix-diff round runs one reviewer carrying every lens', [r2.map(c => c.label), r2.every(c => c.prompt.includes('- bugs: find bugs') && c.prompt.includes('- docs: find stale docs'))], [['review:all:r2'], true])
  check('and its finding is verified and filed under the lens it names', [calls.some(c => c.phase === 'Verify' && c.label === 'verify:docs:r2'), result.triage.find(r => r.finding === 'defect second-round')?.lens], [true, 'docs'])

  const stray = await run({ ...ARGS, lenses, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [{ ...finding('stray'), lens: 'perf' }] }, { ...FIXABLE_VERDICT, 'defect stray': verdict(true, true, 'common', 'crash') })
  const strayRow = stray.result.triage.find(r => r.finding === 'defect stray')
  check('a finding naming a lens the run lacks is left unverified, not filed under another lens', [strayRow?.disposition, strayRow?.lens, stray.result.bookmark.recorded], ['unverified', 'perf', false])

  const dead = await run({ ...ARGS, lenses, review_bookmark: BOOKMARK }, { 1: [FIXABLE] }, FIXABLE_VERDICT, { reviewer: (lens, round) => round === 2 ? null : undefined })
  check('a combined reviewer that returns nothing leaves every lens unreviewed', dead.result.silent_lenses, [{ round: 2, lens: 'bugs' }, { round: 2, lens: 'docs' }])

  const unbooked = await run({ ...ARGS, lenses }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT)
  check('a round that falls back to the whole scope keeps one reviewer per lens', unbooked.calls.filter(c => c.phase === 'Review' && c.label.endsWith(':r2')).length, 2)

  const reviewers = (calls, round) => calls.filter(c => c.phase === 'Review' && c.label.endsWith(`:r${round}`)).map(c => c.label).sort()
  const small = await run({ ...ARGS, lenses, review_bookmark: BOOKMARK }, { 1: [] }, {}, { polish: packed(12) })
  check('a small first round runs one reviewer carrying every lens', reviewers(small.calls, 1), ['review:all:r1'])
  const large = await run({ ...ARGS, lenses, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT, { polish: packed(5000) })
  check('a large fix diff gets one reviewer per lens again', reviewers(large.calls, 2), ['review:bugs:r2', 'review:docs:r2'])
}

async function roundsReadOnePreparedDiff() {
  const { calls } = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT, { polish: PACKED })
  const packCommands = calls.filter(c => c.label.startsWith('pack:')).map(c => c.prompt.split('\n').pop())
  check('round one packs from the review base, a later round from the tree before the fix to its snapshot', [packCommands[0].endsWith('pack --repo "/scratch/repo" --base b45e'), packCommands[1]?.endsWith(`--base ${BEFORE} --tree ${'d'.repeat(40)}`)], [true, true])
  const at = round => calls.filter(c => (c.phase === 'Review' || c.phase === 'Verify') && c.label.endsWith(`:r${round}`))
  check('every reviewer and verifier of a round is pointed at its pack', [at(1).every(c => c.prompt.includes('/g/review-pack/r1.diff')), at(2).every(c => c.prompt.includes('/g/review-pack/r2.diff'))], [true, true])
  const failed = await run({ ...ARGS, review_bookmark: BOOKMARK }, { 1: [FIXABLE], 2: [] }, FIXABLE_VERDICT, { polish: { snapshot: label => label.startsWith('pack:') ? { exit_status: 1, output: 'boom' } : PACKED.snapshot(label) } })
  check('a failed pack leaves the round to find the diff itself', failed.calls.filter(c => c.phase === 'Review').some(c => c.prompt.includes('A prepared diff')), false)
}

async function lowPriorFindingsShareAVerifier() {
  const low = id => finding(id, { frequency: 'theoretical' })
  const reviews = { 1: [low('t-crash'), low('t-skipped'), low('t-cosmetic'), finding('t-shown', { frequency: 'theoretical', reached_by: 'the cron job calls it' }), finding('rare-one')] }
  const verdicts = {
    'defect t-crash': verdict(true, true, 'theoretical', 'crash'),
    'defect t-cosmetic': verdict(true, false, 'theoretical', 'cosmetic'),
    'defect t-shown': verdict(true, true, 'rare', 'cosmetic'),
    'defect rare-one': verdict(true, true, 'rare', 'cosmetic'),
  }
  const { result, calls } = await run(ARGS, reviews, verdicts)
  const verifiers = calls.filter(c => c.phase === 'Verify' && c.label.endsWith(':r1'))
  const batch = verifiers.filter(c => c.label.startsWith('verify-batch:'))
  check('theoretical findings nobody was shown reaching share one verifier', [batch.length, ['t-crash', 't-cosmetic', 't-skipped'].every(id => batch[0]?.prompt.includes(`Finding: defect ${id}`))], [1, true])
  check('which is told to judge each one separately', batch[0]?.prompt.includes('let no verdict decide another'), true)
  check('a theoretical finding with a reacher, and a rare one, keep a verifier each', ['t-shown', 'rare-one'].map(id => verifiers.filter(c => c.label.startsWith('verify:') && c.prompt.includes(`Finding: defect ${id}`)).length), [1, 1])
  const disposition = Object.fromEntries(result.triage.filter(r => r.round === 1).map(r => [r.finding, r.disposition]))
  check('each batched finding is triaged on its own verdict', [disposition['defect t-crash'], disposition['defect t-cosmetic']], ['fix', 'drop'])
  check('a finding neither the batch nor its own verifier judges goes unverified', disposition['defect t-skipped'], 'unverified')

  // Each case scripts the batch's answer only, so the verdict a finding ends with can only come from its own verifier.
  const pair = { 1: [low('t-first'), low('t-second')] }
  const pairVerdicts = { 'defect t-first': verdict(true, false, 'theoretical', 'cosmetic'), 'defect t-second': verdict(true, true, 'theoretical', 'crash') }
  const outcome = ({ result, calls }) => [
    ['t-first', 't-second'].map(id => result.triage.find(r => r.round === 1 && r.finding === `defect ${id}`)?.disposition),
    calls.filter(c => c.phase === 'Verify' && c.label === 'verify:bugs:r1').map(c => c.prompt.match(/Finding: defect (.*)/)[1]).sort(),
  ]
  const batchAnswers = answer => (summary, _round, label) => label.startsWith('verify-batch:') && summary === 'defect t-second' ? answer : undefined
  const skipped = await run({ ...ARGS, fix: false }, pair, pairVerdicts, { verifier: batchAnswers(null) })
  check('a finding the batch answer skips gets its own verifier, and only that one', outcome(skipped), [['drop', 'fix'], ['t-second']])
  const twice = await run({ ...ARGS, fix: false }, pair, pairVerdicts, { verifier: batchAnswers({ ...pairVerdicts['defect t-second'], id: 1 }) })
  check('findings the batch answer numbers ambiguously each get their own verifier', outcome(twice), [['drop', 'fix'], ['t-first', 't-second']])

  const one = await run(ARGS, { 1: [low('alone')] }, { 'defect alone': verdict(true, false, 'theoretical', 'cosmetic') })
  check('a lone low-prior finding gets an ordinary verifier', one.calls.filter(c => c.phase === 'Verify').map(c => c.label.split(':')[0]), ['verify'])
}

async function refusesNonBooleanFix() {
  let threw = false
  try { await run({ ...ARGS, fix: 'no' }, {}, {}) } catch { threw = true }
  check('refuses a fix that is not a boolean', threw, true)
}

// The Workflow tool refuses a script holding a carriage return, and it reads the working copy through
// ~/.claude/workflows, so a CRLF file breaks every run while git, normalizing to LF, shows nothing changed.
check('the workflow file carries no carriage return', SOURCE.includes('\r'), false)

for (const test of [triageAndStop, stopsAfterQuietRound, nothingFoundCallsNoFixer, capsAtDefaultRounds, laterRoundsReviewTheFixDiff, writesBetweenRoundsAreReviewed, noGate, refusesBadArgs, unverifiedIsNotRefuted, verifierThatThrows, deadFixerStopsTheLoop, skippedFixIsNotReportedAsFixed, silentLensIsReported, readOnly, readOnlyGapIsNotRecorded, noBookmarkPassed, fixModeRecording, polishKept, polishNothingToDo, polishTakenBack, polishRevertIncomplete, deadPolishPass, polishOnlyAfterCleanReview, refusesNonBooleanFix, fixerChecksItsOwnDiff, reviewerCountFollowsDiffSize, roundsReadOnePreparedDiff, lowPriorFindingsShareAVerifier]) {
  try { await test() } catch (error) { failures.push(`  FAIL ${test.name} threw: ${error.stack}`) }
}
for (const line of failures) console.log(line)
console.log(`review-auto tests: ${failures.length ? `${failures.length} failure(s)` : 'all cases behave'}`)
process.exit(failures.length ? 1 : 0)
