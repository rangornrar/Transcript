# Design QA — Transcript V12

- Source visual truth: `H:\Dev\Transcript\docs\design\v12-selected-queue-direction.png`
- Final implementation screenshot: `H:\Dev\Transcript\versions\12.0.1\ui-gpu-status.png`
- Final side-by-side comparison: `H:\Dev\Transcript\versions\12.0.0\design-qa-comparison-pass3.png`
- Viewport/state: native Windows desktop window, 1488 × 1058 logical pixels, light theme, active transcription at 63%, three queued files.
- Pixel dimensions: source 1487 × 1058; implementation 1488 × 1058. The source was normalized by one horizontal pixel to 1488 × 1058 for the comparison. Both halves use the same 1:1 target size and no device frame.

## Findings

No actionable P0, P1 or P2 mismatch remains in the final comparison.

- Fonts and typography: Segoe UI is used as the native Windows family. Pass 3 matches the source hierarchy and scanning density closely: 30 px brand, 28 px page/file titles, 20 px navigation and 18 px body text. Wrapping in the settings inspector is intentional and remains readable.
- Spacing and layout rhythm: the final 70/30 content-to-inspector grid matches the source composition. Card spacing, queue row rhythm, progress bars, footer, radii and borders preserve the selected direction. No clipping or overlap is visible at the target viewport.
- Colors and visual tokens: navy navigation, white surfaces, pale blue canvas, cyan progress, blue actions, green local-processing state and red cancellation state map to the source semantics with adequate contrast.
- Image and asset fidelity: this screen is product UI rather than image-led content. Icons come from Qt's native platform icon library; no placeholder imagery, CSS drawings or handcrafted SVG assets are used. The file icon now sits on the same muted rounded surface as the source.
- Copy and content: French labels are standalone, consistent, and aligned with the requested local transcription workflow. FR/EN selection is explicit in settings; no automatic-language copy is present.
- Interaction and accessibility: primary controls use native buttons with accessible names/tooltips, keyboard shortcuts and visible enabled/disabled states. Queue actions, settings, result editing, microphone start/stop and navigation are connected.

## Focused comparison evidence

The top navigation, active-file card and top of the inspector were inspected in `design-qa-focused-top.png` after the initial pass. A separate final crop was not needed because all important labels and icons are legible in the full-size pass-3 screenshot and the final side-by-side image.

## Comparison history

1. Pass 1 — `design-qa-comparison.png`
   - P2: typography and controls were visibly too compact relative to the source.
   - P2: the settings inspector was too narrow, weakening the intended three-region composition.
   - P2: the active file icon lacked the muted rounded container visible in the source.
2. Fixes applied
   - Increased the Windows typography scale and strengthened title/navigation hierarchy.
   - Changed the main grid from 3:1 to 7:3.
   - Added a 76 × 76 muted, rounded native file-icon container.
3. Pass 2 — `design-qa-comparison-pass2.png`
   - Layout proportions and file treatment passed; body and navigation typography still read moderately small.
4. Pass 3 — `design-qa-comparison-pass3.png`
   - Increased body, brand, navigation and heading sizes. No clipping or overlap was introduced. Earlier P2 findings are resolved.

## Open questions / acceptable deviations

- The native build exposes Microphone and Réglages in the top navigation, while the visual concept showed four items. This is an intentional product requirement, not visual drift.
- A visible “Démarrer la transcription” action was added to make the queue executable. It uses the existing blue action token and does not disrupt the hierarchy.
- Qt supplies platform-native icons, so individual glyph shapes differ slightly from the concept while remaining coherent and accessible.

## Follow-up polish

- P3: a custom packaged brand icon could replace the platform volume glyph when a final visual identity exists.
- P3: verify the same hierarchy at Windows display scales of 100%, 125% and 150% on the target machine.

## Implementation checklist

- [x] Match target viewport and active state.
- [x] Resolve typography/density drift.
- [x] Match content/inspector proportions.
- [x] Match active file treatment.
- [x] Verify no target-viewport clipping or overlap.
- [x] Re-run automated tests after presentation changes.

final result: passed

## 12.0.1 regression check

The native 1488 × 1058 screen was recaptured after replacing the static GPU placeholder. The footer now displays `GPU : CUDA disponible · NVIDIA GeForce RTX 3080` in the existing success token without clipping, overlap, or layout shift. No other visual region changed.
