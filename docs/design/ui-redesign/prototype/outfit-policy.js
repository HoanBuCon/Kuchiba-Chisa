// Reference implementation of features/chisa-model/outfitPolicy.ts and clipResolver.ts (spec 10.10, tech 2.15).
// Pure functions over the eight RESONA dimensions that ChatResponse.emotions already carries; no new API fields.

// Thresholds reuse RESONA's own posture edges (app/domain/services/resona/posture.py) so the outfit agrees with
// the tone Chisa is speaking in: MODERATE_IRRITATION / PENSIVE_SADNESS = 0.40 enter, CALM_SADNESS = 0.30 exit.
// Attachment 0.90 is where the README blend weight h = clamp((v - 0.5) / 0.4) saturates at the full pose.
export const OUTFIT_POLICY = Object.freeze({
  negative: Object.freeze({ dims: Object.freeze(['sadness', 'irritation']), enter: 0.40, exit: 0.30, enterTurns: 1, exitTurns: 2 }),
  swimsuit: Object.freeze({ dim: 'attachment', enter: 0.90, exit: 0.85, enterTurns: 2, exitTurns: 1 }),
  // Q32: turn.completed carries mood_valence (SRS v2.8.6 8.2; baseline 0.1, negative < 0). It is the primary test when
  // present. Enter below 0, leave only at >= 0.05: valence drifts by small steps per turn, and without the band a mood
  // hovering at 0 would flip the outfit back and forth; 0.05 is half the way back to the 0.1 baseline.
  valence: Object.freeze({ enter: 0, exit: 0.05 }),
});

export const OUTFITS = Object.freeze(['torn', 'default', 'swimsuit']);

const peak = (state, dims) => Math.max(...dims.map((d) => Number(state[d] ?? 0)));

// Which outfit the state asks for on its own, given the outfit currently shown (hysteresis band).
function isNegative(state, current, policy) {
  const valence = state.mood_valence;
  if (typeof valence === 'number') return current === 'torn' ? valence < policy.valence.exit : valence < policy.valence.enter;
  const neg = peak(state, policy.negative.dims);
  return current === 'torn' ? neg >= policy.negative.exit : neg >= policy.negative.enter;
}

// options.followEmotion false is the Tài khoản -> Giao diện toggle (Q33): the swimsuit never shows, torn still does.
export function targetOutfit(state, current, policy = OUTFIT_POLICY, { followEmotion = true } = {}) {
  if (isNegative(state, current, policy)) return 'torn'; // hurt outranks closeness: a hurt Chisa never shows the celebratory outfit
  if (!followEmotion) return 'default';
  const att = Number(state[policy.swimsuit.dim] ?? 0);
  const close = current === 'swimsuit' ? att >= policy.swimsuit.exit : att >= policy.swimsuit.enter;
  return close ? 'swimsuit' : 'default';
}

// How many consecutive turns a change must hold before it is shown.
function turnsRequired(from, to, policy) {
  if (to === 'torn') return policy.negative.enterTurns;
  if (from === 'torn') return policy.negative.exitTurns;
  if (to === 'swimsuit') return policy.swimsuit.enterTurns;
  return policy.swimsuit.exitTurns;
}

// One step per completed chat turn: { shown, pending, held } -> next memo. Pure; the caller stores the memo.
export function selectOutfit(state, memo = { shown: 'default', pending: null, held: 0 }, policy = OUTFIT_POLICY, options = {}) {
  const target = targetOutfit(state, memo.shown, policy, options);
  if (target === memo.shown) return { shown: memo.shown, pending: null, held: 0 };
  const held = memo.pending === target ? memo.held + 1 : 1;
  if (held >= turnsRequired(memo.shown, target, policy)) return { shown: target, pending: null, held: 0 };
  return { shown: memo.shown, pending: target, held };
}

// Intensity uses the README blend: below 0.5 the _low clip, above it the full clip.
export const LOW_BAND_LIMIT = 0.5;

// clips: Set of clip names in the loaded GLB. Outfit-specific clips are exported as `<outfit>__<name>`.
export function resolveClip(outfit, label, intensity, clips) {
  const name = label ? (intensity < LOW_BAND_LIMIT ? `${label}_low` : label) : 'idle';
  for (const candidate of [`${outfit}__${name}`, name, label && `${outfit}__${label}`, label, 'idle']) {
    if (candidate && clips.has(candidate)) return candidate;
  }
  return null;
}

// Gesture clip played once between two emotion loops: the exact pair first, then the generic entry into the target.
// Returns null when neither exists, and the caller does a plain crossfade.
export function resolveTransition(outfit, fromLabel, toLabel, clips) {
  if (!toLabel || fromLabel === toLabel) return null;
  const names = [fromLabel && `trans__${fromLabel}__${toLabel}`, `trans__to_${toLabel}`].filter(Boolean);
  for (const name of names) {
    for (const candidate of [`${outfit}__${name}`, name]) if (clips.has(candidate)) return candidate;
  }
  return null;
}
