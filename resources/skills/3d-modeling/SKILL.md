---
name: 3d-modeling
description: Use for all 3D modeling and modelling work. Build, edit, sculpt, rig, optimize or review 3D assets and scenes in Blender, procedural code, CAD or real-time engines. Measure references, build in stages and verify the result with matched renders.
---

# 3D modeling

Apply [Semichenko's workflow](https://x.com/semichenkko/status/2125607927939551327) across tools. Follow the user's design, target format and project conventions. For edits, focus on the affected parts and preserve the rest of the asset.

## Plan from evidence

- Inspect existing scenes read-only first. In Blender, check relevant objects, dimensions and a viewport image. Protect originals with a working copy or checkpoint before substantial edits. After an import timeout, look for the imported objects before retrying.
- Define the intended silhouette, scale, visible details, finish and performance limits. Record a short checklist specific to this reference. Blender defaults are metres, a base-centred origin and forward along -Y. Choose triangle and texture budgets for the viewing distance, target device and number of visible copies. A limited palette can still use smooth shading. Preserve deliberate faceting when the brief calls for it.
- Prefer separate, uncropped orthographic views at a common scale. For props, save front, side and top silhouettes on white without shadows. Use separate shaded views to judge the finish. Calibrate to a known dimension. With only a perspective image, match the camera, compare ratios and mark inferred depths as estimates.
- For assemblies, write `parts.json` before geometry. Record the unit, axis, start and end positions, width, height, colour and parent attachment of each piece. Check the total dimensions and intended contacts. Show the plan for approval before building and a matched still before final production rendering, unless the user has already authorized those stages.

## Build in stages

For live Blender exploration or focused scene edits, use the available MCP connection. For repeatable builds, save each stage as a rerunnable script and run Blender headlessly. Keep parameters and the editable source. In other tools, preserve equivalent reproducible steps.

**Measurable shapes.** Block out the space and silhouette. Build one part at a time from dimensions and traced profiles. Extrude to measured depth, form openings, bevel hard edges at the right scale and check joins. Resolve geometry before spending time on materials, wear and lighting.

**Organic shapes.** Prefer a sculpted or generated mesh as the starting point. Refine the anatomy and silhouette in 3D. Avoid leaving characters as collections of primitives. Use available, authorized tools and keep private references local unless sharing is authorized.

**Characters and rigs.** For multi-view generation, put each orthographic A-pose view in the correct front, side or back slot. Keep hands empty and props separate. Ground the feet, orient the model, weld unintended duplicates, repair normals and separate fused clothing or limbs. Retopologize or reduce a copy to budget and bake appearance from the source. When rigging, record joint positions from grid views in `joints.json`. Follow the target skeleton's naming. Constrain weights by body region, test garment and joint deformation, and keep one rest pose across clips. Measure planted-foot drift and loop discontinuities.

## Surface quality

- Establish one approved example at the final viewing distance before scaling a style across a set. Keep the camera, lighting and scale fixed for comparisons. Record which features define its quality. Treat reference colors as optional when the user specifies mood alone.
- Diagnose angularity in isolation. Check the contour in silhouette, the highlight on a neutral material under grazing light, then texture seams with unlit color. A sharp contour needs a better profile or more curve segments. Broken highlights call for checking winding, seams and normals. Painted bands that survive smooth shading need continuous UVs or a new bake.
- For flowing forms, join tapered curves into coherent surfaces. Allocate segments where curvature changes quickly. Round exposed hard edges with controlled bevels. Interpolate normals over intended curves, including across UV splits, while retaining meaningful creases and level panels. Keep moving parts separate. Avoid using stacked primitives as the final surface of an organic shape.
- Carry gradients across the entire form. Avoid restarting a swatch or highlight on every polygon. Separate reflectivity and roughness from painted color. Where supported, bake high-detail surfaces to a lighter mesh with padded UV islands and appropriate color, normal, roughness and metalness maps. Verify the target's color space and normal convention. Use restrained illumination and atmospheric depth to separate silhouettes. Check with glow disabled too.
- Reimport the actual export. Confirm that curved surfaces still have varying corner normals and that texture assignments and material channels survive packing and runtime overrides. Inspect at close range, thumbnail size and in the intended lighting. Compare repeated and distant models in motion, preserving origins and silhouette across detail switches. Distinguish geometry counts from measured frame time. A successful load alone cannot establish visual quality.

## Check the result

1. After each build or material change, render and open a preview. Compare it side by side with the reference using the same view, framing and scale. Check the silhouette at thumbnail size and details up close.
2. Review the pair in a separate pass before consulting the build rationale. Check each moving child against its parent over the motion range. Prioritize up to five discrepancies with numerical corrections. Compare landmark ratios and dimensions. Where visible dark mechanisms define detail, crop both subjects to their bounds and compare the fraction of pixels with luma below 80/255. Flag a render below 80% of the reference fraction. Use this test only under comparable lighting and contrast.
3. Fix the geometry or materials, rerender and remeasure for up to three correction rounds. Show any remaining mismatches. Save reusable user corrections in project modeling notes.
4. Verify the assembled asset from front, side and three-quarter views. Check bounds, triangle and material counts, unintended intersections and attachment gaps in millimetres. Aim for zero gap at intended contacts and preserve designed clearances. Apply appropriate modifiers on an export copy, preserve the rig, and verify the exported asset in the target format. Report any checks that could not be run.
