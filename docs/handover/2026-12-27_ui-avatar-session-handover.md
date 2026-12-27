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
- Round 10 (owner feedback): paper About background (option A default, `?bg=b` alternative), borderless
  separation via tokens `--surface-raised`, `--elev-1/2` (dark mode uses tone steps), one continuous red rail
  (`ScrollState.railProgress`), shared zoom module `bindZoomGestures` for both stages, shared `stepper.js`,
  centred chat column (760 px), metal Kumokiri snip interaction (`snip.js`).
- Round 11: the web plays one whole clip per state (`pose-select.js`: idle < 0.25 ≤ `_low` < 0.5 ≤ full,
  hysteresis 0.05, crossfade 0.5 s, reduced motion 0.15 s); `trans__*` clips kept in the GLB but not played.
- Pose survey: `chisa_game_assets/_work/pose_survey/pose_survey.md` (96 clips; why poses read odd; clipping
  causes; researched plan). Owner chose approach A: clearance and contacts first, emotion-pose redesign later.
- QA gate in `_scripts/chisa_qa.py` (hand/forearm vs clothes, 0.5 cm, exit 0/1/2, `--report-only`).
- Clearance solver (`_scripts/chisa_clearance.py`, `arm_contact.py`): all 18 loop clips clean on all outfits
  (worst 0.04 cm, was 6–8 cm); hanging arm about 27° from vertical; contacts on chest/chin/hip/other hand.
  GLBs rebuilt and copied to this worktree (gitignored).

## Open for next session

1. Owner review on the live prototype: v7 blink, knee fix, wider arm pose (27°), joy/shyness hands raised
   2–6 cm, round 10 UI (background A vs `?bg=b`, borderless, chat, snip).
2. Curiosity: the chin contact puts the hand over the mouth; move the contact target below the lower lip.
3. Owner decision pending: keep the 14 `trans__*` clips, give the 5 failing ones a cleared arc stage and let
   the web play `trans__to_<emotion>` when leaving idle (fixes the idle→curiosity/joy crossfade clipping), or
   delete them. The QA gate exits 1 until this is settled.
4. Coordinator-approved, not done yet: push the jacket flap 2–3 mm outward in `chisa_prepare.py` (breathing
   lifts it into the skirt in 9 clips). Batch it with item 2/3 into one rebuild.
5. Swimsuit arms differ by a few cm from default/torn (no jacket); proposal: keep, the outfit dissolve hides it.
6. Later (approach A step 5): emotion-pose redesign with weight shift, asymmetry, distinct poses, finger curl;
   pose sheet to the owner before baking.
7. Blink weak points: coral band upper edge still sharp; lashes cannot be darker without editing the lash
   texture; thin white sliver at the outer corner around w≈0.85; torn/swimsuit blink not visually checked.
8. Untested: real touch device (pinch, snip), `?bg=b` dark and 375, snip timing at real frame rate.
9. Docs PR on HBC: update `docs/design/avatar-resona-contract.md` (blink v6 morphs/timing, E_JoyRelax, mouth
   layer, shared zoom, layouts, Norinde Kumokiri, knee rule, whole-clip playback replacing the 0.15–0.35 blend).
10. Then: review and squash-merge #227, start Phase 2 (`feat/ui-redesign`, WP-UI-0…13).
11. Deferred by owner: swimsuit wet effect. Ask about physics on by default.
