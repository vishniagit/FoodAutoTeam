# Frontend quality scope

`pnpm lint` (or `pnpm --dir apps/web lint`) checks the entire web project,
including components, configuration, proxy and regression tests. It fails on
errors or warnings. `lint:audit` is an alias with the same whole-project scope.
The initial 42 errors and 8 warnings were corrected without disabling rules.

`pnpm test:web` runs Vitest/jsdom component regressions and the document CSP
boundary checks. It does not replace browser acceptance or test asynchronous
Server Components. Private resource changes, user changes, CRM history races,
session revoke races, async PNG readiness and stale protocol output are covered.

The flat configuration follows the official [Next.js ESLint guide](https://nextjs.org/docs/app/api-reference/config/eslint)
and uses core-web-vitals and TypeScript rule sets without disabling legacy rules.
Client test setup follows the [Next.js Vitest guide](https://nextjs.org/docs/app/guides/testing/vitest)
and [Testing Library setup](https://testing-library.com/docs/react-testing-library/setup/).

Application TypeScript remains 7.0.2. The isolated lint workspace uses TypeScript
6.0.3 because Next's typescript-eslint dependency currently supports versions below
6.1; parser support for future TS7-only syntax is not claimed. ESLint 9.39.5 is
marked deprecated by npm, but the current React lint plugin's peer range stops at
ESLint 9. No peer requirement is forced or ignored. Revisit these pins when the
official configurations support the application compiler/current ESLint together.

The unrs-resolver postinstall fallback is explicitly disabled in pnpm-workspace.yaml.
The platform-specific native binding is supplied as an npm optional dependency;
lint runs successfully with that installed binding. No fallback npm installation
or arbitrary dependency build scripts are approved by this change. Tested runtime:
Node 24.19.0; dependencies and lockfile are exact-pinned and peer check passes.

`run.mjs` also runs the theme guard (`colors.mjs`): fixed hex colours and `!important`
per web file may not exceed `colors-baseline.json`. Colours come from the tokens in
`ui/foundation.css`, which carry light and dark values. After removing some, shrink the
baseline with `node tools/lint/colors.mjs --update`; never raise it to admit new ones.
