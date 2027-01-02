---
name: 3d-modeling
description: Use for all 3D modeling and modelling work. Build, edit, sculpt, rig, optimize or review 3D assets and scenes in Blender, procedural code, CAD or real-time engines. Measure references, build in stages and verify the result with matched renders.
---

# 3D modeling

Apply [Semichenko's workflow](https://x.com/semichenkko/status/2125607927939551327) across tools. Follow the user's design, target format and project conventions. For edits, focus on the affected parts and preserve the rest of the asset.

## The owner's standard

These are the owner's rulings for game models. They outrank the general advice below. A newer ruling in the game's `owner-notes.md` outranks them, and a brief that asks for another style keeps that style.

### Every project

- **Start from the real thing.** Find a reference photo or the supplied reference before building, and take proportions, joints and spacing from it. Where nothing can be looked up, work from how the real object is made and say that the proportions are estimates.
- **Every detail has a job.** It holds something, opens something or is how the real object is built. Pillars that carry nothing, a second sign on one building, holes in paper for no reason and machinery nobody uses are slop. Leave a detail out rather than fake it. A pot has a handle on either side, like a real pot.
- **Place things on purpose.** Even spacing where the real place has it. Nothing collides, floats, blocks a path or stairs, or leaves a gap into the void. Doors fit the player and lead somewhere. Repeated things vary in shape and not only in order.
- **Do the real version the first time.** Model it in Blender from reusable pieces. Use a placeholder only when the owner asks for one. Use supplied models and art as they are and never generate a substitute for them.
- **Ask the reviewer the owner's question.** Show screenshots of every side beside the reference and ask: "Does this look weird, off, redundant, or otherwise poorly designed?" Fix what comes back and ask again.

### Cartoon games, which means every Roblox game

- **Smooth and elegant, never play dough.** The bar is the physical models of Collect the Fallen Stars and the approved glue stick in `resources/game-loop/genre/examples/approved.png`. A model is one smooth moulded piece with soft but held edges, printed colours and labels, and its own soft shade. Play dough means lumpy volumes, edges that melt away, pushed-in seams and highlights that wobble. Blocks, balls and tubes stuck together are the other failure. Redo either one.
- **Smooth comes from the cage.** Use all-quad Catmull-Clark cages with support loops and intentional creases. Use no bevels, booleans, weighted normals or custom split normals for these models. Triangulate only the export copy.
- **Red car paint after every shape change.** View the model in Blender's `metal_carpaint.exr` matcap from several grazing angles. The highlights must run on without bands, dents, pinches or facets. Fix the cage, never the picture.
- **Simple beats detailed.** The shape carries the idea and the joke. Leave out small details that do not read at game distance. When in doubt, take something away.
- **Every item has its own outline.** Within a set no two share a base shape with other parts on it. Line the set up as plain silhouettes. Each one must be told apart without colour.
- **Faces only where they belong.** Not everything needs googly eyes. An object stays an object. Where the face is the joke, as on a head, use a few big simple shapes: two eyes, a mouth, some big teeth and a few drawn creases. The model for that is a cartoon face stuck in a silly expression, not a realistic one. Leave out added props, brows, ears and freckles.
- **What moves in real life moves in the game.** A fly flaps, a tail swings, a flame flickers. Plan the moving pieces before building, keep them separate, and record the pivot, axis and range of each. A static version is unfinished.
- **Ordinary things, not big things.** A glue stick or a battery is funny. An impossible or giant object is only big.
- **Good from behind.** The player's camera often sees the back, so it gets the same care as the front.
- **Good at menu size.** Show an owned thing as a sharp rendered picture of its real model. Draw it as a 2D icon when it is not a model in the game.
- **One category at a time, one model at a time.** Finish a category before the next one. Give every single model its own pass and its own review by a fresh reviewer, Astra 6.3 on High or above where it is available. A review of the whole set at once does not count. A model that fails is reworked and reviewed again before the category is called done.

### Realistic worlds

The smooth moulded look is wrong here. The owner turned down "very smooth and toyish" assets and flat colours that "look like plastic". Model the details the real object has and give it real materials with grain, wear and depth. Give each building its own shape and windows, with depth in the facade. Keep rooms open, with one clear purpose and few walls.

## Plan from evidence

- Inspect existing scenes read-only first. In Blender, check relevant objects, dimensions and a viewport image. Protect originals with a working copy or checkpoint before substantial edits. After an import timeout, look for the imported objects before retrying.
- Define the intended silhouette, scale, visible details, finish and performance limits. Record a short checklist specific to this reference. Blender defaults are metres, a base-centred origin and forward along -Y. Choose triangle and texture budgets for the viewing distance, target device and number of visible copies. A limited palette can still use smooth shading. Preserve deliberate faceting when the brief calls for it.
- Prefer separate, uncropped orthographic views at a common scale. For props, save front, side and top silhouettes on white without shadows. Use separate shaded views to judge the finish. Calibrate to a known dimension. With only a perspective image, match the camera, compare ratios and mark inferred depths as estimates.
- For assemblies, write `parts.json` before geometry. Record the unit, axis, start and end positions, width, height, colour and parent attachment of each piece. Check the total dimensions and intended contacts. Show the plan for approval before building and a matched still before final production rendering, unless the user has already authorized those stages.

## Build in stages

For live Blender exploration or focused scene edits, use the available MCP connection. For repeatable builds, save each stage as a rerunnable script and run Blender headlessly. Keep parameters and the editable source. In other tools, preserve equivalent reproducible steps.

**Measurable shapes.** Block out the space and silhouette. Build one part at a time from dimensions and traced profiles. Extrude to measured depth, form openings, hold hard edges with support loops (or with bevels where the owner's standard does not apply) and check joins. Resolve geometry before spending time on materials, wear and lighting.

**Organic shapes.** Prefer a sculpted or generated mesh as the starting point. Refine the anatomy and silhouette in 3D. Avoid leaving characters as collections of primitives. Use available, authorized tools and keep private references local unless sharing is authorized.

**Characters and rigs.** For multi-view generation, put each orthographic A-pose view in the correct front, side or back slot. Keep hands empty and props separate. Ground the feet, orient the model, weld unintended duplicates, repair normals and separate fused clothing or limbs. Retopologize or reduce a copy to budget and bake appearance from the source. When rigging, record joint positions from grid views in `joints.json`. Follow the target skeleton's naming. Constrain weights by body region, test garment and joint deformation, and keep one rest pose across clips. Measure planted-foot drift and loop discontinuities.

## Surface quality

- Establish one approved example at the final viewing distance before scaling a style across a set. Keep the camera, lighting and scale fixed for comparisons. Record which features define its quality. Treat reference colors as optional when the user specifies mood alone.
- Diagnose angularity in isolation. Check the contour in silhouette, the highlight on a neutral material under grazing light, then texture seams with unlit color. A sharp contour needs a better profile or more curve segments. Broken highlights call for checking winding, seams and normals. Painted bands that survive smooth shading need continuous UVs or a new bake.
- For flowing forms, join tapered curves into coherent surfaces. Allocate segments where curvature changes quickly. Round exposed hard edges with support loops, or with controlled bevels where the owner's standard does not apply. Interpolate normals over intended curves, including across UV splits, while retaining meaningful creases and level panels. Keep moving parts separate. Avoid using stacked primitives as the final surface of an organic shape.
- Carry gradients across the entire form. Avoid restarting a swatch or highlight on every polygon. Separate reflectivity and roughness from painted color. Where supported, bake high-detail surfaces to a lighter mesh with padded UV islands and appropriate color, normal, roughness and metalness maps. Verify the target's color space and normal convention. Use restrained illumination and atmospheric depth to separate silhouettes. Check with glow disabled too.
- Reimport the actual export. Confirm that curved surfaces still have varying corner normals and that texture assignments and material channels survive packing and runtime overrides. Inspect at close range, thumbnail size and in the intended lighting. Compare repeated and distant models in motion, preserving origins and silhouette across detail switches. Distinguish geometry counts from measured frame time. A successful load alone cannot establish visual quality.

## Check the result

1. After each build or material change, render and open a preview. Compare it side by side with the reference using the same view, framing and scale. Check the silhouette at thumbnail size and details up close.
2. Review the pair in a separate pass before consulting the build rationale. Check each moving child against its parent over the motion range. Prioritize up to five discrepancies with numerical corrections. Compare landmark ratios and dimensions. Where visible dark mechanisms define detail, crop both subjects to their bounds and compare the fraction of pixels with luma below 80/255. Flag a render below 80% of the reference fraction. Use this test only under comparable lighting and contrast.
3. Fix the geometry or materials, rerender and remeasure for up to three correction rounds. Show any remaining mismatches. Save reusable user corrections in project modeling notes.
4. Verify the assembled asset from front, side and three-quarter views. Check bounds, triangle and material counts, unintended intersections and attachment gaps in millimetres. Aim for zero gap at intended contacts and preserve designed clearances. Apply appropriate modifiers on an export copy, preserve the rig, and verify the exported asset in the target format. Report any checks that could not be run.
