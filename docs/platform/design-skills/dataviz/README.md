# Data visualization skill (charts, KPI tiles)

The method is the same for any design system: the design system supplies parameters (ramps, categorical order, diverging pair, status palette, surfaces), and the procedure uses them unchanged.

## Procedure (in order; color comes last)
1. **Form.** What is the data's job: magnitude, identity, polarity, a single headline, change over time? Sometimes the answer is a KPI tile, not a chart. See `references/choosing-a-form.md`.
2. **Color by job.** Categorical, sequential, diverging or status; categorical hues in fixed order. See `references/color-formula.md`.
3. **Validate the palette with the script, don't eyeball it:**
   `node scripts/validate_palette.js "<hex,...>" --mode light`, then again with `--mode dark`.
4. **Marks and spacing.** Thin marks, 4px rounded data ends, 2px lines, markers ≥ 8px, 2px gap between fills. See `references/marks-and-anatomy.md`.
5. **Hover layer by default.** Crosshair and tooltip on line/area charts, tooltip per mark on bars. Filters go in one row above the charts. See `references/interaction.md`.
6. **Accessibility.** Legend for 2+ series; label directly when there are ≤ 4; a table view; dark mode chosen separately; texture for CVD and print.
7. **Look at the result.** Screenshot it and check for collisions and overflow.

Then check against `references/anti-patterns.md`.

## Non-negotiables
- Categorical hues in fixed order, never cycled. Series 9+ go into "Other" or small multiples.
- One Y axis. Never two scales on one chart.
- Color follows the entity, not its rank.
- Sequential: one hue, light to dark. Diverging: two hues with a grey midpoint. No rainbows.
- Run the validator before shipping a palette.
- Thin marks; selective labels; recessive grid and axes.
- Text uses text tokens, never the series color.
- Status colors (good / warning / serious / critical) are reserved and always paired with an icon and a label.

The reference palette is in `references/palette.md`; replace its values with SlimTeam tokens.
