# Handover 2026-12-27: UI prototype and avatar (PR #227)

Session closed at the owner's request. Nothing was cleaned up on purpose: worktree, branches, backups and
work folders stay so the next session can keep editing.

## Where things are

| Item | Location |
| --- | --- |
| Branch / PR | `docs/ui-redesign-spec`, PR #227 (not merged), head `3b46e5c` |
| Worktree | `.claude/worktrees/agent-af9ef015158549240` |
| Prototype | `docs/design/ui-redesign/prototype/` (`node --test`: 83/83) |
| Preview | main checkout `.claude/launch.json` config `ui-prototype` (port 8765, untracked, do not commit) |
| Asset pipeline (outside repo) | `D:/Hoc_Tap/Code/Du_An_Ca_Nhan/Chisa_bot/chisa_game_assets/` (README is current) |
| Web GLBs (gitignored) | worktree `frontend/public/game-assets/models/{chisa,kumokiri}/` |
| Backups | `chisa_game_assets/_backup/` (`web_2026-12-27`, `web_v7_2026-12-27`, `bases_*`, `scripts_2026-12-27`) |

## Done this session

- Dấu ấn: owner chose layout 2 (Tủ kính) as default. Kumokiri now uses the Norinde game mesh
  (`_scripts/build_kumokiri_norinde.py`, 19k tris, 769 KB); procedural fallback via `?kumo=procedural`.
  The Norinde `Body` mesh is a third-party nude body: never export it.
- First-view intros for every About section (spec §10.12, `prototype/intro.js`), once per page load.
- Blink: researched frame by frame from the game video (`H:/Downloads/Chisa_Frontend_Assets/chisa_blink_eyes.mp4`,
  research in `chisa_game_assets/_work/eclose_v4/blink_research.md`). Native E_Close data is faulty on the lash
  cards (not a format problem). v7 on the web: `_scripts/blink.py` + `blink_apply.py` (wire deformer),
  morphs `E_Close`, `E_CloseHide`, `E_CloseReopen`; frontend formulas and timing in `blink.js` and spec.
  `BLINK_ENABLED = true`.
- Knees: root cause was the game calf bone pivot at the floor with only rotation keyed; `chisa_build.py`
  now keys calf location (rule, not per clip). Free knee bend ≤ ~4°.
- `face_fix.py` cleaned of the rejected v2/v3 branches; prepare reproduces the production bases bit for bit.
- E_JoyRelax approved and live. E_Smile and swimsuit heart_eyes/wink stay silenced.

## Open for next session

1. Owner review of v7 blink and the knee fix on the live prototype (not yet approved).
2. Blink weak points: coral band upper edge still sharp on the outer half (texture paint is hard-edged);
   closed lashes cannot be darker without editing the lash texture (not allowed so far); thin white sliver at
   the outer corner around w≈0.85; torn/swimsuit blink not visually checked.
3. Marks: centre hotspot burns white at 375; Kumokiri rest framing sits slightly high.
4. Docs PR on HBC: update `docs/design/avatar-resona-contract.md` (blink morphs/timing, E_JoyRelax, mouth
   layer, cooperative zoom, layouts, Norinde Kumokiri, knee rule).
5. Ask the owner about physics on by default; remaining collision QA on default/torn clips.
6. Then: review and squash-merge #227, start Phase 2 (`feat/ui-redesign`, WP-UI-0…13).
7. Deferred by owner: swimsuit wet effect.
