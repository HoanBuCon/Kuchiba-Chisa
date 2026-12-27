// Which Kumokiri GLB the stage loads (spec 6.9): the Norinde game mesh, or the old procedural build with ?kumo=procedural
// for comparison until the owner signs the swap off.
export const KUMOKIRI_SOURCES = Object.freeze({
  game: 'models/kumokiri/kumokiri_norinde.glb',
  procedural: 'models/kumokiri/kumokiri.glb',
});

export function kumokiriSrc(search = '') {
  return new URLSearchParams(search).get('kumo') === 'procedural' ? KUMOKIRI_SOURCES.procedural : KUMOKIRI_SOURCES.game;
}
